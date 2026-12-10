"""Fale com o Jarvis pelo celular: bot do Telegram (texto e mensagens de voz).

Sem servidor e sem abrir portas: o próprio Jarvis pergunta ao Telegram se chegou mensagem (long polling).
Só a SUA conta é atendida. Pareamento: na primeira mensagem, o Jarvis fala em voz alta, no PC, um código de
6 dígitos; quem mandar esse código pelo Telegram vira o dono (só quem está perto do PC consegue ouvir).
O token do bot fica em chave_telegram.txt (crie o bot com o @BotFather) e nunca é mostrado.
"""
import json, random, re, tempfile, threading, time, urllib.parse, urllib.request
from pathlib import Path

import numpy as np

API = "https://api.telegram.org"
try:  # confia nos mesmos certificados que o Windows (o Kaspersky inspeciona o Telegram com o certificado dele)
    import ssl, truststore
    SSL = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
except Exception:
    SSL = None


class BotTelegram:
    NOME, ARQ, CAMPO_DONO = "Telegram", "chave_telegram.txt", "telegram_usuario"
    DICA = "; para mostrar a tela a ele, use enviar_print_telegram"

    def __init__(self, pasta, cfg, cer, fer, ouvido=None, boca=None):
        self.pasta, self.cfg, self.cer, self.fer = Path(pasta), cfg, cer, fer
        self.ouvido, self.boca = ouvido, boca
        arq = self.pasta / self.ARQ
        self.token = arq.read_text(encoding="utf-8-sig").strip() if arq.exists() else ""  # -sig: Bloco de Notas pode pôr BOM
        self.dono = cfg.get(self.CAMPO_DONO)  # id numérico da conta autorizada
        self.codigo, self.codigo_ate, self.erros = None, 0.0, 0
        self.trava = threading.Lock()  # uma mensagem por vez

    # ---------- API do Telegram ----------
    def _api(self, metodo, timeout=15, **dados):
        req = urllib.request.Request(f"{API}/bot{self.token}/{metodo}", data=urllib.parse.urlencode(dados).encode())
        with urllib.request.urlopen(req, timeout=timeout, context=SSL) as r:
            resp = json.load(r)
        if not resp.get("ok"):
            raise RuntimeError(resp.get("description", "erro do Telegram"))
        return resp["result"]

    def enviar(self, chat, texto):
        for i in range(0, len(texto), 4000):  # limite de 4096 caracteres por mensagem
            self._api("sendMessage", chat_id=chat, text=texto[i:i + 4000])

    def enviar_voz(self, chat, ogg, legenda=""):
        self._upload("sendVoice", "voice", "jarvis.ogg", "audio/ogg", ogg, chat, legenda)

    def enviar_foto(self, chat, jpeg, legenda=""):
        self._upload("sendPhoto", "photo", "tela.jpg", "image/jpeg", jpeg, chat, legenda)

    def _upload(self, metodo, campo, arquivo, tipo, dados, chat, legenda):
        """O Telegram exige upload multipart; feito à mão para não instalar nada."""
        borda = f"----jarvis{random.SystemRandom().randrange(10**12)}"
        fim = "\r\n"
        partes = []
        for nome, valor in (("chat_id", str(chat)), ("caption", legenda[:1000])):
            partes.append(f'--{borda}{fim}Content-Disposition: form-data; name="{nome}"{fim}{fim}{valor}{fim}'.encode())
        partes.append(f'--{borda}{fim}Content-Disposition: form-data; name="{campo}"; filename="{arquivo}"{fim}'
                      f"Content-Type: {tipo}{fim}{fim}".encode() + dados + f"{fim}--{borda}--{fim}".encode())
        req = urllib.request.Request(f"{API}/bot{self.token}/{metodo}", data=b"".join(partes),
                                     headers={"Content-Type": f"multipart/form-data; boundary={borda}"})
        with urllib.request.urlopen(req, timeout=60, context=SSL) as r:
            if not json.load(r).get("ok"):
                raise RuntimeError("o Telegram recusou o arquivo")

    def avisar(self, texto, icone="⏰", forcar=False):
        """Manda um aviso para o celular (lembretes vencidos, bateria, temperatura), sem travar quem chamou."""
        if self.token and self.dono and (forcar or self.cfg.get("telegram_lembretes", True)):
            threading.Thread(target=self._avisar, args=(texto, icone), daemon=True).start()

    def _avisar(self, texto, icone="⏰"):
        try:
            self.enviar(self.dono, f"{icone} {texto}")
        except Exception as e:
            print(f"   Telegram: não consegui mandar o aviso ({e}).")

    def _baixar(self, file_id):
        caminho = self._api("getFile", file_id=file_id)["file_path"]
        with urllib.request.urlopen(f"{API}/file/bot{self.token}/{caminho}", timeout=30, context=SSL) as r:
            return r.read()

    # ---------- laço ----------
    def iniciar(self):
        if not self.token:
            print("   Telegram: sem chave_telegram.txt; bot desligado.")
            return False
        threading.Thread(target=self._rodar, daemon=True, name="telegram").start()
        print("   Telegram: bot ligado." + ("" if self.dono else " Mande uma mensagem para ele para parear."))
        return True

    def _rodar(self):
        proximo, espera = 0, 5
        try:  # ignora o que chegou com o Jarvis desligado (não executa pedido velho)
            velhas = self._api("getUpdates", offset=-1, timeout=0)
            proximo = velhas[-1]["update_id"] + 1 if velhas else 0
        except Exception as e:
            print(f"   Telegram: {e}")
        while True:
            try:
                for u in self._api("getUpdates", timeout=60, offset=proximo, allowed_updates='["message"]'):
                    proximo = u["update_id"] + 1
                    if "message" in u:
                        threading.Thread(target=self._mensagem, args=(u["message"],), daemon=True).start()
                espera = 5
            except Exception as e:
                if "Unauthorized" in str(e) or "Not Found" in str(e):
                    print("   Telegram: token recusado; confira chave_telegram.txt. Bot parado.")
                    return
                time.sleep(espera)  # sem internet: tenta de novo, cada vez esperando mais (até 5 min)
                espera = min(espera * 2, 300)

    # ---------- mensagens ----------
    def _mensagem(self, m):
        chat, quem = m["chat"]["id"], m.get("from", {}).get("id")
        if m["chat"].get("type") != "private":
            return  # só conversa direta, nunca grupos
        if self.dono is None:
            return self._parear(chat, quem, (m.get("text") or "").strip())
        if quem != self.dono:
            return  # estranho: nem responde
        with self.trava:
            try:
                texto = (m.get("text") or "").strip()
                veio_audio = not texto and ("voice" in m or "audio" in m)
                if veio_audio:
                    texto = self._transcrever(m.get("voice") or m.get("audio"))
                    if not texto:
                        return self.enviar(chat, "Não entendi o áudio." + (" No modo jogo, mande por texto."
                                                                           if self.fer.estado() == "jogo" else ""))
                    self.enviar(chat, f"🎙️ {texto}")
                if not texto:
                    return self.enviar(chat, "Por enquanto entendo texto e mensagens de voz.")
                if texto == "/start":
                    return self.enviar(chat, f"Às suas ordens, {self.cfg.get('como_te_chamar', 'senhor')}. "
                                             "Peça o que quiser, por texto ou áudio.")
                self._api("sendChatAction", chat_id=chat, action="typing")
                partes = []
                self.cer.responder(f"(mensagem pelo {self.NOME}, o usuário está longe do PC{self.DICA}) " + texto,
                                   threading.Event(), partes.append)
                from voz import separar_emocao  # a etiqueta de emoção ([feliz]...) não vai no texto
                emo = separar_emocao(partes[0])[0] if partes else None
                resposta = " ".join(separar_emocao(p)[1] for p in partes).strip() or "Feito."
                if veio_audio and self.boca and self.cfg.get("telegram_responder_em_audio", True):
                    try:  # áudio pede áudio: responde na voz do Jarvis, com o texto na legenda
                        self._api("sendChatAction", chat_id=chat, action="record_voice")
                        dados, taxa = self.boca.gerar(f"[{emo}] {resposta}" if emo else resposta)
                        return self.enviar_voz(chat, _ogg(dados, taxa), resposta)
                    except Exception as e:
                        print(f"   {self.NOME}: resposta em áudio falhou ({e}); mandando texto.")
                self.enviar(chat, resposta)
            except Exception as e:
                print(f"   {self.NOME}: erro ao responder: {e}")
                try:
                    self.enviar(chat, "Tive um problema técnico com esse pedido.")
                except Exception:
                    pass

    def _parear(self, chat, quem, texto):
        agora = time.time()
        if self.codigo and agora < self.codigo_ate and re.sub(r"\D", "", texto) == self.codigo:
            self.dono, self.codigo = quem, None
            arq = self.pasta / "config.json"
            cfg = json.loads(arq.read_text(encoding="utf-8"))
            cfg[self.CAMPO_DONO] = quem
            arq.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"   {self.NOME}: pareado.")
            if self.boca:
                self.boca.falar(f"{self.NOME} pareado.", threading.Event())
            return self.enviar(chat, "Pareado. Agora só esta conta fala comigo. Peça o que quiser, por texto ou áudio.")
        if self.codigo and agora < self.codigo_ate:
            self.erros += 1
            if self.erros < 3:
                return self.enviar(chat, "Código errado. Mande o código que eu falei no computador.")
        if agora < self.codigo_ate + 60 and self.erros >= 3:
            return  # muitas tentativas: espera 1 min antes de um código novo
        self.codigo, self.codigo_ate, self.erros = f"{random.SystemRandom().randrange(10**6):06d}", agora + 300, 0
        print(f"   {self.NOME}: pedido de pareamento; código falado em voz alta.")
        if self.boca:
            digitos = " ".join(self.codigo)
            self.boca.falar(f"Pedido de pareamento do {self.NOME}. O código é: {digitos}. Repetindo: {digitos}.",
                            threading.Event())
        self.enviar(chat, "Para parear, mande o código de 6 dígitos que eu acabei de falar no computador. "
                          "Ele vale por 5 minutos.")

    def _transcrever(self, arq):
        if self.ouvido is None:
            return ""
        if self.fer.estado() == "jogo":  # carregar o reconhecimento agora gastaria a memória que o jogo usa
            return ""
        from faster_whisper import decode_audio
        with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as f:
            f.write(self._baixar(arq["file_id"]))
        try:
            onda = decode_audio(f.name, sampling_rate=16000)
        finally:
            Path(f.name).unlink(missing_ok=True)
        return self.ouvido.transcrever((onda * 32767).astype(np.int16), vad=False)


def _ogg(dados, taxa):
    """int16 mono -> OGG/Opus 48 kHz, o formato das mensagens de voz do Telegram."""
    import io, av
    buf = io.BytesIO()
    with av.open(buf, "w", format="ogg") as saida:
        st = saida.add_stream("libopus", rate=48000)
        st.layout = "mono"
        quadro = av.AudioFrame.from_ndarray(np.asarray(dados, np.int16).reshape(1, -1), format="s16", layout="mono")
        quadro.sample_rate = taxa
        conv = av.AudioResampler(format="s16", layout="mono", rate=48000)
        for q in conv.resample(quadro) + conv.resample(None):  # None: esvazia o resto do conversor
            for pacote in st.encode(q):
                saida.mux(pacote)
        for pacote in st.encode(None):
            saida.mux(pacote)
    return buf.getvalue()
