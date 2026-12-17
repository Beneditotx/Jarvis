"""Fala com o servidor_jarvis.py (Whisper, voz clonada e IA local num PC da rede). Sem "servidor" no config, nada muda."""
import json, time, urllib.request
from pathlib import Path

CHAVE = Path(__file__).resolve().parent / "chave_servidor.txt"


class Servidor:
    def __init__(self, cfg):
        self.url = (cfg.get("servidor") or "").rstrip("/")
        self.chave = CHAVE.read_text(encoding="utf-8").strip() if self.url and CHAVE.exists() else ""
        self.pausa = {}  # parte ("fala", "voz") -> até quando não tentar o servidor de novo

    def ligado(self):
        return bool(self.url and self.chave)

    def disponivel(self, parte):
        return self.ligado() and time.time() > self.pausa.get(parte, 0)

    def falhou(self, parte, erro, segundos=60):
        print(f"   Servidor sem resposta para {parte} ({type(erro).__name__}); usando o notebook por {segundos} s.")
        self.pausa[parte] = time.time() + segundos

    def pedir(self, caminho, corpo=None, cabecalhos=None, tempo=20):
        req = urllib.request.Request(self.url + caminho, data=corpo,
                                     headers={"X-Chave": self.chave, **(cabecalhos or {})})
        with urllib.request.urlopen(req, timeout=tempo) as r:
            return r.read(), r.headers

    def saude(self):
        """{"fala", "voz", "ia"} ou None se o servidor não responder."""
        try:
            return json.loads(self.pedir("/saude", tempo=5)[0])
        except Exception:
            return None
