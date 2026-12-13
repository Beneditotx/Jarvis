# Índice

- `estado-atual.md` — o que está publicado, o que está pronto sem commit e o próximo passo.
- `decisoes.md` — regras do projeto e escolhas já feitas (não refazer).

Arquivos principais do Jarvis:
- `jarvis.py` — laço principal (voz, modo jogo, comandos).
- `hud_web.py` / `hud_web.html` — HUD, roda de comandos e painel; `holodesk.html` — Holodesk; `centro.html` — monitores auxiliares do Centro de Comando; `hud_overlay.html` — overlay do jogo.
- `sensores.py` — leitura do hardware (psutil, nvidia-smi, LibreHardwareMonitor) e ficha técnica.
- `fps.py` — FPS pelo RivaTuner ou PresentMon.
- `voz.py` — reconhecimento e fala (ElevenLabs, voz da Microsoft, Piper).
- `ferramentas.py` — ferramentas que a IA chama.
