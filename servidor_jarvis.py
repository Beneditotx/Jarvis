"""Serviço do servidor (Linux com placa NVIDIA): o notebook manda o trabalho pesado para cá.

Fala -> texto (Whisper), texto -> voz clonada (Qwen3-TTS) e a IA local (repassa para o Ollama do servidor).
Toda chamada precisa do cabeçalho X-Chave igual ao conteúdo de chave_servidor.txt (o mesmo arquivo no notebook).
Rodar: python servidor_jarvis.py   (opções: --porta, --modelo-voz, --modelo-fala; veja biblioteca/servidor.md)
"""
import argparse, hmac, http.client, json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import numpy as np

PASTA = Path(__file__).resolve().parent
TAXA_FALA = 16000
LIMITE = 20 * 2**20  # 20 MB por pedido: ~10 min de áudio, folga para qualquer frase


class Motores:
    def __init__(self, modelo_fala, modelo_voz):
        self.fala = self.voz = None
        self.ref = self.ref_texto = None
        self.trava_fala, self.trava_voz = threading.Lock(), threading.Lock()
        try:
            from faster_whisper import WhisperModel
            try:
                self.fala = WhisperModel(modelo_fala, device="cuda", compute_type="float16")
            except Exception as e:  # sem placa (driver, outra tarefa ocupando): processador
                print(f"Whisper sem placa ({e}); usando o processador.")
                self.fala = WhisperModel(modelo_fala, device="cpu", compute_type="int8")
            print("Whisper pronto.")
        except Exception as e:
            print("Whisper indisponível:", e)
        ref, txt = PASTA / "voz_referencia.wav", PASTA / "voz_referencia.txt"
        if not (ref.exists() and txt.exists()):
            print("Sem voz_referencia.wav e voz_referencia.txt: a voz clonada fica desligada.")
            return
        try:
            from faster_qwen3_tts import FasterQwen3TTS
            self.voz = FasterQwen3TTS.from_pretrained(modelo_voz)
            self.ref, self.ref_texto = str(ref), txt.read_text(encoding="utf-8").strip()
            self.falar("Pronto.")  # aquece: a primeira frase de verdade já sai na velocidade normal
            print(f"Voz clonada pronta ({modelo_voz}).")
        except Exception as e:
            print("Voz clonada indisponível:", e)
            self.voz = None

    def transcrever(self, audio, vad, dicas):
        with self.trava_fala:
            seg, _ = self.fala.transcribe(audio.astype(np.float32) / 32768, language="pt", beam_size=5,
                                          vad_filter=vad, condition_on_previous_text=False, hotwords=dicas or None,
                                          temperature=(0.0, 0.2))  # igual ao voz.TEMPERATURAS
            # o notebook aplica o mesmo filtro de alucinação que usa no Whisper dele (voz.filtrar)
            return [{"text": s.text, "no_speech_prob": s.no_speech_prob, "avg_logprob": s.avg_logprob,
                     "compression_ratio": s.compression_ratio} for s in seg]

    def falar(self, texto):
        with self.trava_voz:
            r = self.voz.generate_voice_clone(text=texto, language="Portuguese", ref_audio=self.ref,
                                              ref_text=self.ref_texto)
        wavs, taxa = r if isinstance(r, tuple) else (r, 24000)
        a = np.asarray(wavs[0] if isinstance(wavs, (list, tuple)) else wavs, dtype=np.float32).reshape(-1)
        return (np.clip(a, -1, 1) * 32767).astype(np.int16), int(taxa)


class Pedido(BaseHTTPRequestHandler):
    motores = chave = None

    def log_message(self, *a):  # sem registro dos pedidos: a fala do usuário não vai para log nenhum
        pass

    def _responder(self, codigo, corpo=b"", tipo="application/json", extra=None):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corpo)

    def _autorizado(self):
        if hmac.compare_digest(self.headers.get("X-Chave", "").encode(), self.chave.encode()):
            return True
        time.sleep(1)  # freia quem tenta adivinhar a chave
        self._responder(401, b'{"erro": "chave"}')
        return False

    def _corpo(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > LIMITE:
            raise ValueError("pedido grande demais")
        return self.rfile.read(n)

    def do_GET(self):
        if not self._autorizado():
            return
        if self.path == "/saude":
            m = self.motores
            return self._responder(200, json.dumps({"fala": m.fala is not None, "voz": m.voz is not None,
                                                    "ia": self._ollama_vivo()}).encode())
        if self.path.startswith("/api/"):
            return self._ollama()
        self._responder(404)

    def do_POST(self):
        if not self._autorizado():
            return
        if self.path.startswith("/api/"):
            return self._ollama()
        try:
            corpo, m = self._corpo(), self.motores
            if self.path.startswith("/transcrever"):
                if m.fala is None:
                    return self._responder(503)
                audio = np.frombuffer(corpo, np.int16)
                vad = not self.path.endswith("vad=0")
                dicas = json.loads(self.headers.get("X-Dicas") or '""')
                return self._responder(200, json.dumps(m.transcrever(audio, vad, dicas)).encode())
            if self.path == "/falar":
                if m.voz is None:
                    return self._responder(503)
                audio, taxa = m.falar(str(json.loads(corpo)["texto"])[:1000])
                return self._responder(200, audio.tobytes(), "application/octet-stream", {"X-Taxa": str(taxa)})
            self._responder(404)
        except Exception as e:
            print("Erro no pedido:", type(e).__name__, e)
            self._responder(500, json.dumps({"erro": type(e).__name__}).encode())

    @staticmethod
    def _ollama_vivo():
        try:
            c = http.client.HTTPConnection("127.0.0.1", 11434, timeout=1)
            c.request("GET", "/api/version")
            return c.getresponse().status == 200
        except Exception:
            return False

    def _ollama(self):
        """Repassa para o Ollama, que só escuta em 127.0.0.1: ele não tem senha, então a chave fica aqui."""
        try:
            corpo = self._corpo() if self.command == "POST" else None
            c = http.client.HTTPConnection("127.0.0.1", 11434, timeout=600)
            c.request(self.command, self.path, body=corpo, headers={"Content-Type": "application/json"})
            r = c.getresponse()
        except Exception as e:
            return self._responder(502, json.dumps({"error": f"ollama: {type(e).__name__}"}).encode())
        self.send_response(r.status)
        self.send_header("Content-Type", r.getheader("Content-Type", "application/json"))
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        try:
            while pedaco := r.read1(65536):  # respostas em fluxo: cada pedaço segue na hora
                self.wfile.write(b"%x\r\n%s\r\n" % (len(pedaco), pedaco))
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
        except (BrokenPipeError, ConnectionResetError):  # o notebook cancelou a resposta
            pass
        finally:
            c.close()


def main():
    p = argparse.ArgumentParser(description="Serviço do Jarvis no servidor")
    p.add_argument("--porta", type=int, default=8765)
    p.add_argument("--modelo-voz", default="Qwen/Qwen3-TTS-12Hz-1.7B-Base")
    p.add_argument("--modelo-fala", default="large-v3-turbo")
    a = p.parse_args()
    arq = PASTA / "chave_servidor.txt"
    chave = arq.read_text(encoding="utf-8").strip() if arq.exists() else ""
    if len(chave) < 16:
        raise SystemExit("Crie chave_servidor.txt com uma chave longa (veja biblioteca/servidor.md).")
    Pedido.motores, Pedido.chave = Motores(a.modelo_fala, a.modelo_voz), chave
    print(f"Ouvindo na porta {a.porta}.")
    ThreadingHTTPServer(("0.0.0.0", a.porta), Pedido).serve_forever()


if __name__ == "__main__":
    main()
