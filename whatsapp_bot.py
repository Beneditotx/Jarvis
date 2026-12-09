"""Fale com o Jarvis pelo WhatsApp (API oficial da Meta, "WhatsApp Cloud API").

A Meta entrega as mensagens num endereço público (webhook). O Jarvis escuta só em 127.0.0.1:8787 e um túnel
(ngrok ou cloudflared, comando em "whatsapp_tunel" no config) leva o endereço público até ele.
Segurança: toda mensagem precisa vir assinada com o "app secret" (quem não tem o segredo é recusado) e só o
dono pareado é atendido; o pareamento é o mesmo do Telegram (código falado em voz alta no PC).
Credenciais em chave_whatsapp.txt (nunca vão para o GitHub), uma por linha:
    token=...         token permanente (usuário do sistema)
    numero_id=...     "Phone number ID" do número do Jarvis
    app_secret=...    "App secret" do app na Meta
    verificacao=...   uma senha qualquer, a mesma digitada no campo "Verify token" do webhook
"""
import hashlib, hmac, json, random, subprocess, threading, time, urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from telegram_bot import SSL, BotTelegram

GRAPH = "https://graph.facebook.com/v26.0"
PORTA = 8787


class BotWhatsApp(BotTelegram):
    NOME, ARQ, CAMPO_DONO, DICA = "WhatsApp", "chave_whatsapp.txt", "whatsapp_usuario", ""

    def __init__(self, pasta, cfg, cer, fer, ouvido=None, boca=None):
        super().__init__(pasta, cfg, cer, fer, ouvido, boca)
        linhas = (l.split("=", 1) for l in self.token.splitlines() if "=" in l)
        self.cred = {k.strip(): v.strip() for k, v in linhas}
        self.token = self.cred.get("token", "")
        self.vistas = deque(maxlen=200)  # a Meta reenvia a mesma mensagem se a resposta atrasar

    # ---------- API da Meta ----------
    def _graph(self, caminho, dados=None, tipo="application/json"):
        req = urllib.request.Request(f"{GRAPH}/{caminho}", data=dados,
                                     headers={"Authorization": f"Bearer {self.token}", "Content-Type": tipo})
        with urllib.request.urlopen(req, timeout=60, context=SSL) as r:
            return json.load(r)

    def _api(self, metodo, timeout=15, **dados):
        pass  # "digitando..." do Telegram: o WhatsApp não tem

    def _mandar(self, chat, corpo):
        corpo = {"messaging_product": "whatsapp", "to": chat, **corpo}
        self._graph(f"{self.cred['numero_id']}/messages", json.dumps(corpo).encode())

    def enviar(self, chat, texto):
        for i in range(0, len(texto), 4000):  # limite de 4096 caracteres por mensagem
            self._mandar(chat, {"type": "text", "text": {"body": texto[i:i + 4000]}})

    def enviar_voz(self, chat, ogg, legenda=""):
        borda = f"----jarvis{random.SystemRandom().randrange(10**12)}"
        campos = (f'--{borda}\r\nContent-Disposition: form-data; name="messaging_product"\r\n\r\nwhatsapp\r\n'
                  f'--{borda}\r\nContent-Disposition: form-data; name="type"\r\n\r\naudio/ogg\r\n'
                  f'--{borda}\r\nContent-Disposition: form-data; name="file"; filename="jarvis.ogg"\r\n'
                  f"Content-Type: audio/ogg\r\n\r\n").encode() + ogg + f"\r\n--{borda}--\r\n".encode()
        midia = self._graph(f"{self.cred['numero_id']}/media", campos, f"multipart/form-data; boundary={borda}")["id"]
        self._mandar(chat, {"type": "audio", "audio": {"id": midia}})
        if legenda:  # áudio no WhatsApp não tem legenda: o texto vai logo depois
            self.enviar(chat, legenda)

    def _baixar(self, midia_id):
        url = self._graph(midia_id)["url"]
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self.token}"})
        with urllib.request.urlopen(req, timeout=30, context=SSL) as r:
            return r.read()

    def avisar(self, texto, icone="⏰", forcar=False):
        pass  # fora da janela de 24 h a Meta só aceita modelos aprovados: os avisos seguem pelo Telegram

    # ---------- webhook ----------
    def iniciar(self):
        falta = [k for k in ("token", "numero_id", "app_secret", "verificacao") if not self.cred.get(k)]
        if falta:
            if (self.pasta / self.ARQ).exists():
                print(f"   WhatsApp: falta {', '.join(falta)} em {self.ARQ}; bot desligado.")
            return False
        bot = self

        class Webhook(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _fim(self, codigo, corpo=b""):
                self.send_response(codigo)
                self.end_headers()
                self.wfile.write(corpo)

            def do_GET(self):  # a Meta confere o endereço uma vez, ao cadastrar o webhook
                q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                ok = q.get("hub.mode") == "subscribe" and hmac.compare_digest(
                    q.get("hub.verify_token", "").encode(), bot.cred["verificacao"].encode())
                self._fim(200, q.get("hub.challenge", "").encode()) if ok else self._fim(403)

            def do_POST(self):
                tam = int(self.headers.get("Content-Length") or 0)
                if not 0 < tam <= 1_000_000:
                    return self._fim(413)
                corpo = self.rfile.read(tam)
                if not bot.assinatura_ok(corpo, self.headers.get("X-Hub-Signature-256", "")):
                    return self._fim(403)
                self._fim(200)  # responde logo: a Meta reenvia se demorar
                threading.Thread(target=bot.receber, args=(json.loads(corpo),), daemon=True).start()

        try:
            srv = ThreadingHTTPServer(("127.0.0.1", PORTA), Webhook)
        except OSError as e:
            print(f"   WhatsApp: porta {PORTA} ocupada ({e}); bot desligado.")
            return False
        threading.Thread(target=srv.serve_forever, daemon=True, name="whatsapp").start()
        tunel = self.cfg.get("whatsapp_tunel")
        if tunel:
            try:  # shortcut: o túnel continua aberto se o Jarvis cair; ao reabrir, o antigo segue servindo
                subprocess.Popen(tunel, creationflags=subprocess.CREATE_NO_WINDOW,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError as e:
                print(f"   WhatsApp: não consegui abrir o túnel ({e}).")
        print("   WhatsApp: bot ligado." + ("" if self.dono else " Mande uma mensagem para ele para parear."))
        return True

    def assinatura_ok(self, corpo, cabecalho):
        certo = "sha256=" + hmac.new(self.cred["app_secret"].encode(), corpo, hashlib.sha256).hexdigest()
        return hmac.compare_digest(cabecalho.encode(), certo.encode())

    def receber(self, dados):
        """Converte as mensagens da Meta para o formato que o _mensagem do Telegram já entende."""
        for entrada in dados.get("entry", []):
            for mudanca in entrada.get("changes", []):
                for m in mudanca.get("value", {}).get("messages", []):
                    if m.get("id") in self.vistas:
                        continue
                    self.vistas.append(m.get("id"))
                    if time.time() - int(m.get("timestamp", 0)) > 120:
                        continue  # chegou atrasada (Jarvis desligado): não executa pedido velho
                    quem = m.get("from")
                    msg = {"chat": {"id": quem, "type": "private"}, "from": {"id": quem}}
                    if m.get("type") == "text":
                        msg["text"] = m["text"]["body"]
                    elif m.get("type") == "audio":
                        msg["voice"] = {"file_id": m["audio"]["id"]}
                    self._mensagem(msg)
