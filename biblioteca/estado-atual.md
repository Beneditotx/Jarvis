# Estado atual do Jarvis

Atualizado em 14/12/2026.

## Publicado
- **v1.6.1** (tag no GitHub; release criada pelo link pré-preenchido, o usuário clica em Publish): esfera do
  menu circular nítida (o canvas agora conta o zoom do CSS da janela).
- **Interface nova:** `interface.html` com a esfera WebGL (`esfera.js`), chat, ações rápidas e os painéis Sistema,
  Hardware, Ações e Lembretes, que são arrastáveis. Ajustes > "Interface nova" desligado volta ao `holodesk.html`.
- **Apresentação cinematográfica** (`apresentacao_esfera.html`): atos ligados às frases e som sintetizado. As
  travadinhas da abertura foram corrigidas (medido: 7 quadros acima de 25 ms em 2263, o maior com 76 ms).
- **Menu circular** (`hud_web.html`) e **Ajustes** (`hud_ajustes.html`, sem moldura) no visual novo. Ícone novo.
- **Gestos** no PC todo: pinça curta = clique (o duplo clique abre ícones), pinça segurada andando = arrasto.
  Câmeras na ordem do DirectShow.
- **Modo jogo** segura com o PC carregado. Voz da ElevenLabs com tom constante; hotwords no Whisper.
- **`iniciar.bat`** cria `venv\Scripts\Jarvis.exe` (com console) e `venv\Jarvis\Jarvis.exe` (sem janela), que
  são cópias assinadas do Python.
- **README** (PT e EN) com imagens reais em `imagens/`.

## Feito, ainda sem release
- **Modo Híbrido / Local** (Ajustes › Geral › Modo). Local: `jarvis.py` zera em memória `cerebro_online`,
  `voz_elevenlabs`; a voz é a da Microsoft (`voz_online`, hoje o William), com o Kokoro sem internet. Troca também por
  voz (`trocar_modo`).
- **Microfone e alto-falante seguem o padrão do Windows** sem reiniciar (`dispositivos_padrao`, Core Audio por ctypes,
  checado a cada 2 s; ~3 ms).
- **Ollama aberto sozinho** quando a IA local não responde (`abrir_ollama`).
- **Reconhecimento sem a placa** (`modelo_fala_cpu`, só no config, sem opção nos Ajustes até medir o `small`, que
  precisa baixar ~480 MB): medido large-v3-turbo na CPU ~4,4 s por frase (8 threads é o melhor dos 10 núcleos), na
  placa ~0,3 s. Se o modelo escolhido não abrir, cai para o do PC.
- **Segurança:** `criar_documento` em `SENSIVEIS`; rotinas escapadas no `<textarea>` dos Ajustes (antes dava para
  injetar HTML com acesso ao `pywebview.api`). Portas conferidas: Ollama só em 127.0.0.1; o Jarvis não escuta nada.
- **Word, Excel e PowerPoint do zero** (`criar_documento`, módulo `documentos.py`; python-docx novo, python-pptx e
  openpyxl vêm do markitdown). Conversor: `Close`/`Quit` do Word com `[ref]` (antes toda conversão pelo Word dava
  erro no fim e deixava o Word aberto). README com a seção "Arquivos que o Jarvis cria".
- **Arquivos .md e na Área de Trabalho** (`escrever_nota`/`ler_nota`, opções `formato` e `local`): na Área de
  Trabalho só o nome exato (nunca escreve num arquivo parecido do usuário); substituir guarda a versão antiga na
  lixeira do Jarvis.
- **Imagens e vídeos no PC** (`gerador.py`, ferramentas `gerar_imagem`/`gerar_video`, botões "Criar imagem" e
  "Gerar vídeo" da interface): modelos SANA da NVIDIA em `modelos/sana` (~13 GB). Imagem 1024 px em ~30 s
  (~90 s na primeira, carregando do disco); vídeo de 5 s em 832x480 em ~7,5 min (30 passos). Os dois só com a GPU ligada. O resultado
  aparece no chat da interface (ou abre no app padrão) e fica em Imagens\Jarvis e Vídeos\Jarvis.
- **Hub de IAs** (`claude_code.py`, ferramentas `delegar_a_ia`/`cancelar_tarefa_ia`): manda tarefas longas para o
  Claude Code (`claude -p`), o ChatGPT (Codex CLI, `codex exec`, que também cria imagens com o gpt-image) e o Gemini
  (Antigravity CLI, `agy -p`), cada um pelo plano do usuário, em segundo plano; uma tarefa por IA, várias ao mesmo
  tempo; avisa por voz e pelo Telegram quando termina. Claude e ChatGPT testados. Gemini deixado de lado pelo usuário: o Google recusa a conta ("not eligible for Antigravity") mesmo após a verificação; o código fica, sem uso.
- **Benchmark** (`benchmark.py`): CPU em 1 e em todos os núcleos (SHA-256, zlib), matrizes NumPy, RAM; GPU em FP32,
  FP16 e VRAM (torch). Pontuação com 1000 = PC intermediário (média geométrica), histórico em `benchmark.json`.
  ~45 s, num processo separado; recusado no modo jogo.
- **Janela Hardware** (`hardware.html`, roda > HARDWARE > SENSORES/BENCHMARK, ou por voz): todos os sensores do
  LibreHardwareMonitor + Windows + nvidia-smi (~270), com atual, mínimo, máximo e média, filtro e grupos recolhíveis;
  aba Benchmark com as notas, detalhes e histórico.
- **Nemotron 3 Nano 4B** (NVIDIA) como opção de IA local (Ajustes > IA local, ou o botão IA LOCAL da roda). Errou 4
  de 6 pedidos com ferramentas no teste; o Qwen 3 4B acertou 6 e continua o padrão.

## Pendente com o usuário
- Servidor na rede: código pronto e testado com o notebook no papel de servidor (voz clonada simulada). Falta o
  usuário montar o servidor (Zorin/Ubuntu, RTX 3060 12 GB) seguindo `biblioteca/servidor.md`, gravar a voz de
  referência e fazer o teste de ouvido entre os modelos.
- **Ilha do Jarvis, Fases A a E** (`ilha.html`, `launchpad.html`, `dock.html`, `central.py`; B = estados, confirmação,
  texto, ouvir/parar, nova conversa e ditado; C = mídia do Windows, volume/mudo, rede só leitura e energia com
  confirmação e Cancelar; vidro fosco e bordas suaves; D = Launchpad com os apps reais e Ferramentas rápidas;
  E = Aparência salva): testar no
  Jarvis real. Ligar com
  `"interface_modo": "ilha"` no config.json e reiniciar; "esfera" volta à pílula de antes. Fases todas feitas.
- Ler o QR code do WhatsApp Web (botão da pílula) e testar um envio de verdade pelo Jarvis.
- Testar no uso real o Kokoro (voz offline) e o William no Modo Local.
- Publicar as releases v1.6.0 e v1.6.1 pelos links.
- Para o Jarvis mandar WhatsApp, conectar o WhatsApp para Windows no PC (hoje não está logado).
- Opcional: liberar mais pastas para o Claude Code em "claude_pastas" no config.json (padrão: Documentos\Jarvis\Claude).
- Testar no Jarvis real: pedir imagem e vídeo por voz, uma tarefa do Claude e os gestos com a câmera de verdade, o som da apresentação e a interface nova de ponta a ponta.

## Próximo
- Mandar de volta pelo Telegram as imagens e vídeos pedidos por lá (o usuário disse "agora não").
- Testar o Nemotron 3 Nano 4B (NVIDIA, 2,8 GB no Ollama) como IA local no lugar do qwen3:4b.
- `centro.html` (monitores extras) ainda está na estética antiga.
- Etapa 5 (impressão 3D) adiada; Etapa 6 (telefonia) no caminho B, sem conta criada.

## PC do usuário
- Notebook com GPU híbrida (NVIDIA liga e desliga), webcam FHD, monitor principal ultrawide e um monitor vertical.
- LibreHardwareMonitor e RivaTuner abertos; sem administrador.
