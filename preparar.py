"""Baixa os modelos de voz (chamado pelo instalar.bat)."""
import json, subprocess, sys
from pathlib import Path
p = Path(__file__).resolve().parent
(p / "vozes").mkdir(exist_ok=True)
subprocess.run([sys.executable, "-m", "piper.download_voices", "pt_BR-faber-medium", "--download-dir", str(p / "vozes")], check=True)
if not (p / "vozes" / "pt_BR-faber-medium.onnx").exists():
    sys.exit("A voz nao foi baixada.")
from openwakeword.utils import download_models
download_models(["hey_jarvis"])
from faster_whisper import download_model
cfg = p / "config.json" if (p / "config.json").exists() else p / "config.exemplo.json"  # recém-baixado do GitHub
download_model(json.loads(cfg.read_text(encoding="utf-8"))["modelo_fala"])
print("Modelos de voz prontos.")
