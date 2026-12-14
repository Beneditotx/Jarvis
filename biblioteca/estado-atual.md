# Estado atual do Jarvis

Atualizado em 13/12/2026.

## Publicado
- v1.4 no GitHub: ficha de hardware estilo CPU-Z/GPU-Z (CPU com P-cores e E-cores, GPU, memória, placa-mãe), submenu HARDWARE na roda e overlay do jogo com clock e consumo de CPU e GPU.

## Pronto, ainda sem commit
- Overlay do jogo: frequência da RAM (MT/s) e da VRAM (MHz); média de FPS desde que o jogo abriu; 1% low do último minuto, calculado com o histórico de frametimes do RivaTuner.
- Voz: frase solta (avisos) usa uma frase fixa como contexto de tom na ElevenLabs; aviso de temperatura diz "a placa de vídeo".
- Etapa 1, Holodesk: `holodesk.html` em tela cheia no monitor principal, com núcleo circular e janelas virtuais arrastáveis (Sistema, Hardware, Ações, Lembretes). Abre por voz ("ativar Holodesk"), pela fatia HOLODESK na roda; Esc fecha; fecha sozinho no modo jogo.
- Tela cheia do próprio Jarvis não aciona mais o modo jogo.
- Etapa 2, Centro de Comando: `centro.html` em cada monitor além do principal. "Iniciar/abrir Centro de Comando" ou "ativar monitor" abre o Holodesk com anéis de luz, os auxiliares desbloqueiam (cadeado abre, painéis de hora, CPU/GPU, memória, rede e sensores) e ele fala a confirmação; "desativar monitor" (ou "Centro de Comando em espera") volta tudo a EM ESPERA; "encerrar" fecha. Fecha sozinho no modo jogo.

- Overlay de FPS também fora de jogo: roda > HARDWARE > OVERLAY ou "mostrar overlay de FPS"; mede o app da frente pelo RivaTuner.

- Etapa 3, gestos (gestos.py): "ativar gestos", botão GESTOS no Holodesk; câmera em Ajustes > Gestos, com prévia. A mão move o cursor como um touchpad (parte de onde ele está), pinça clica/arrasta, mão aberta 1 s = Esc, punho = pausa. Valem no PC todo (GESTOS na roda liga/desliga), não só no Holodesk; o modo jogo desliga. Cursor alcança todos os monitores. MediaPipe instalado com --no-deps; o modelo fica em modelos/ (baixado sozinho se faltar).

- Interface nova (Fases A e B): `esfera.js` (esfera de partículas WebGL, reserva em Canvas 2D), `interface.html` (abre no lugar do Holodesk: chat digitado com os modos das ações rápidas, pedido falado e respostas na conversa, esfera reage ao estado e ao volume do microfone/voz, Esc para e depois fecha, botão de gestos) e `apresentacao_esfera.html` (usada pelo apresentar_se). Ajustes > "Interface nova" desligado volta para holodesk.html e apresentacao.html. Briefing "bora trabalhar" (ferramenta briefing) só com sensores e este arquivo.
- Modo jogo segura com o PC carregado; "hey Jarvis" mais firme no jogo; hotwords com os comandos; voz com seed e frases emendadas.

## Próximo
- Usuário testar a interface nova no Jarvis real (testada no navegador e numa janela WebView2 de teste).
- centro.html (monitores extras) ainda na estética antiga.

## PC do usuário
- Notebook com GPU híbrida (NVIDIA liga e desliga), webcam FHD, monitor principal ultrawide e um monitor vertical.
- LibreHardwareMonitor e RivaTuner abertos; sem administrador.
