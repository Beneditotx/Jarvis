"""Baixa os modelos de voz (chamado pelo instalar.bat)."""
import json, sys
from pathlib import Path
p = Path(__file__).resolve().parent
import urllib.request
kokoro = p / "modelos" / "kokoro"  # voz offline (sem internet)
kokoro.mkdir(parents=True, exist_ok=True)
for nome in ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin"):
    if not (kokoro / nome).exists():
        urllib.request.urlretrieve(f"https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/{nome}",
                                   kokoro / (nome + ".parcial"))
        (kokoro / (nome + ".parcial")).replace(kokoro / nome)  # download cortado não fica com cara de completo
from openwakeword.utils import download_models
download_models(["hey_jarvis"])
from faster_whisper import download_model
cfg = p / "config.json" if (p / "config.json").exists() else p / "config.exemplo.json"  # recém-baixado do GitHub
download_model(json.loads(cfg.read_text(encoding="utf-8"))["modelo_fala"])
print("Modelos de voz prontos.")
