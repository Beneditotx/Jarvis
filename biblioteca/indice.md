# Índice

- `estado-atual.md` — o que está publicado, o que está pronto sem commit e o próximo passo.
- `decisoes.md` — regras do projeto e escolhas já feitas (não refazer).

Arquivos principais do Jarvis:
- `jarvis.py` — laço principal (voz, modo jogo, comandos).
- `hud_web.py` e as páginas `.html` — janelas (roda, interface, Ilha, overlay, Ajustes).
- `sensores.py` — leitura do hardware (psutil, nvidia-smi, LibreHardwareMonitor) e ficha técnica.
- `fps.py` — FPS pelo RivaTuner ou PresentMon.
- `voz.py` — reconhecimento e fala (ElevenLabs e voz da Microsoft no Híbrido; voz da Microsoft no Local, que é Edge TTS pela internet; só o Kokoro é offline).
- `ferramentas.py` — ferramentas que a IA chama.
