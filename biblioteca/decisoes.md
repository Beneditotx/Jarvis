# Decisões

- **Sem administrador, sem exceção no antivírus.** Testes só por `python -` ou `python -c`, nunca arquivo .py de teste.
- **Dados locais.** Chaves só em `chave_*.txt` (fora do git). Nunca publicar dados pessoais no repositório público.
- **Holodesk na frente das janelas**, não como papel de parede animado: mais simples e estável. Não fica por cima de tudo (Alt+Tab funciona).
- **"EM ESPERA" só quando o Centro de Comando é chamado**, para não ocupar o monitor extra o tempo todo.
- **Estado dos monitores centralizado no Python**: auxiliares desbloqueados = Holodesk aberto. O laço do HUD manda o estado às janelas; fechar o Holodesk (Esc, voz, Alt+F4) trava os auxiliares.
- **Com um monitor só**, não há janela auxiliar: o Holodesk faz o papel do Centro de Comando.
- **Gestos (Etapa 3) usam os mesmos Pointer Events** das janelas virtuais: a mão só substitui o mouse.
- **Impressão 3D (Etapa 5) adiada** até o usuário dizer se tem impressora.
- **Telefonia (Etapa 6): caminho B** (aprovação pelo bot do Telegram + página de voz por Tailscale). Ligação real (Twilio/Telnyx + Vapi/ElevenLabs) só se ele quiser, depois de ver custo; nada de conta ou número ainda.
- **FPS:** RivaTuner primeiro; média = todos os quadros desde que o jogo abriu; 1% low = 1% quadros mais lentos do último minuto.
- Gestos movem o cursor real do Windows (não eventos só no Holodesk): funciona em qualquer janela, e o Holodesk já usa Pointer Events. Ligados valem no PC todo, independentes do Holodesk; o modo jogo os desliga (mão no volante/teclado clicaria no jogo). Esc da mão aberta só sai nas janelas do Jarvis (em outro app tiraria vídeo da tela cheia). Imagens só na memória.
- Jogo detectado continua jogo enquanto o mesmo processo estiver na frente: a tela cheia do Windows oscila em jogos sem bordas e o overlay piscava (Assetto Corsa).
- Iniciar o Centro de Comando já abre o Holodesk (pedido do usuário); EM ESPERA só quando pedido. Janelas em tela cheia do Jarvis usam easy_drag=False: no pywebview, janela sem borda se arrasta por qualquer ponto, e a pinça a tirava da tela cheia.
- Esc ou mão aberta no Holodesk com o Centro de Comando aberto encerra tudo (monitores extras também); "desativar monitor" por voz ainda deixa os extras EM ESPERA.
- Modo jogo automático só sai sozinho se o PC também não estiver carregado (processador ou placa de vídeo abaixo de alto_uso_pct, 60%): a tela cheia de jogo sem bordas sumia por minutos e ele acordava no meio da partida. Com o PC carregado, "hey Jarvis" precisa de 0,9 (sensibilidade_hey_jarvis_em_carga); em qualquer modo, dois blocos de 80 ms seguidos acima do limite.
- Voz da ElevenLabs: seed fixa e frases da mesma resposta emendadas por previous_request_ids (tom constante).
- Whisper recebe os comandos do Jarvis como hotwords (Holodesk, Centro de Comando, Apresente-se...).
- Interface nova abre na mesma janela do Holodesk (mesmo título: gestos, Centro de Comando e trazer para frente continuam valendo). Texto digitado entra pela fila hud.comandos, como os botões da roda. Histórico do chat só na memória da janela.
- Interface nova: esfera no centro da tela inteira (position:fixed), não da coluna; painéis do Holodesk antigo (Sistema, Hardware, Ações, Lembretes) arrastáveis por cima, minimizados na doca em telas com menos de 1500 px.
- Ajustes sem moldura do Windows: barra de título própria (pywebview-drag-region) com minimizar/maximizar/fechar pela API. Sem borda para redimensionar; maximizar cobre isso.
- Ícone novo (esfera de partículas) em jarvis.ico/jarvis.png; o antigo ficou em jarvis_classico.ico.
- Nome "Jarvis" no Gerenciador de Tarefas: um .exe próprio ou editado (ícone, descrição) é bloqueado pelo Controle Inteligente de Aplicativos (sem assinatura). Saída: cópia INTACTA do python.exe/pythonw.exe chamada Jarvis.exe (assinatura da Microsoft continua válida). Aba Detalhes mostra Jarvis.exe; a aba Processos segue "Python" (a descrição vem da assinatura). Precisa das DLLs do Python ao lado e do pyvenv.cfg na pasta de cima (por isso venv\Jarvis\ e venv\Scripts\). Código que reconhece o próprio processo aceita jarvis.exe.
- Câmeras: gestos.cameras() lê a lista do próprio DirectShow (COM via ctypes), na ordem em que o OpenCV numera; a lista antiga (Gerenciador de Dispositivos + registro) trocava os nomes. A câmera virtual do NVIDIA Broadcast chega preta no OpenCV (o ffmpeg lê): a prévia avisa "só manda imagem preta".
- Menu circular (hud_web.html) no visual novo: esfera de partículas (3500) no núcleo, pausada no modo jogo.
- Apresentação nova em atos ligados às frases: "Permita" explode a semente em estrelas, "Eu sou" decodifica o nome, "Todos os sistemas" implode a esfera (onda, clarão, tremor, anéis), cada módulo ganha um feixe, o final põe os módulos em órbita. Som todo sintetizado na página. esfera.js: montar(x, vel) e perspectiva limitada (partícula solta perto da câmera não vira bolha gigante).
- Gestos, clique x arrasto: ao fechar a pinça o cursor fica parado 0,6 s (TRAVA_APERTO_S) e, ao abrir, 0,25 s (TRAVA_SOLTA_S). Só se a mão andar mais que 45 px (LIVRA_PX) com a pinça fechada vira arrasto. Sem isso o tremor da pinça movia o cursor além da tolerância do Windows: todo clique virava arrasto e o duplo clique nunca caía no mesmo ponto.
- Fluidez das páginas sobre a esfera: o tamanho do ponto é limitado (min(persp, 2,5) em esfera.js); nada de backdrop-filter ou filter:blur animado (era refeito a cada quadro); animações só por transform/opacity com will-change; as camadas são aquecidas por 0,5 s na tela preta antes da apresentação começar.
- Interface: a esfera usa min(45vh, 36vw) e top:42%; com 50vh ela cobria o nome "JARVIS" em telas 16:9.
- Imagens do README: tiradas numa janela pywebview de teste com dados reais dos sensores, com o painel Hardware minimizado (mostra os modelos das peças) e os medidores da apresentação escondidos (resolução e núcleos). Salvas em JPG em imagens/.
- Imagens e vídeos locais, sem API paga (pedido do usuário): modelos SANA da NVIDIA, não DreamShaper XL + Wan 2.1. O Sana Sprint 1.6B (imagem) e o SANA-Video 2B 480p usam o MESMO leitor de texto Gemma 2 (arquivos idênticos): fica uma cópia só, em modelos/sana/imagem/text_encoder (o vídeo foi baixado sem ele). O Wan oficial tinha 29 GB (leitor UMT5 em fp32); o SANA-Video veio em fp32 e foi convertido para bf16 (gerador.preparar_video).
- O gerador roda em processo separado (`python -c "import gerador; gerador.principal()"`): o jarvis.py nunca importa o torch, o processo sai sozinho após 2 min parado e o modo jogo o mata (Ferramentas.parar_geracao), devolvendo RAM e VRAM na hora. Rodar o gerador.py como script o Kaspersky bloqueia (Acesso negado); importar funciona. O python.exe do venv é um lançador com um filho: encerrar mata a árvore (psutil). O stdin é lido no laço principal: uma thread lendo o stdin travava junto com os imports do torch.
- Memória do gerador: o leitor de texto (5 GB) roda sozinho e sai antes do desenhista carregar. O vídeo não cabe na placa com os pesos nela (as contas pedem ~5 GB): os pesos ficam na RAM com group offload por camada (pico de 4,8 GB, ~12 s por passo, 30 passos). set_per_process_memory_fraction(0.93): sem a trava o Windows passava a usar a RAM como VRAM e cada passo levava 288 s. Imagem e vídeo só com a GPU: no processador, uma imagem de 768 px levou 25 min (a de 512 px passou de 15 min, a decodificação final é lenta) e em fp32 nem terminou; o gerador recusa com uma explicação.
- Claude Code pelo Jarvis: `claude -p` com a tarefa pelo stdin, saída JSON, acceptEdits e só Read/Edit/Write/Glob/Grep/WebSearch/WebFetch/TodoWrite (sem Bash). ANTHROPIC_API_KEY é tirada do ambiente e `claude auth status` precisa dizer authMethod claude.ai: sempre pelo plano, nunca cobrança por token. Sempre pede "sim" (PERIGOSAS), uma tarefa por vez, 30 min no máximo, nunca em C:\Jarvis nem nas pastas do Windows.

## Hub de IAs pelos CLIs, não pelas APIs (v1.7)
ChatGPT e Gemini entram pelos próprios CLIs (Codex e Antigravity), com o login da assinatura, como o Claude Code:
sem chave de API e sem custo extra. As variáveis de chave são tiradas do ambiente. O Codex fica na sandbox
`workspace-write`; o agy roda com `--sandbox` e `--mode accept-edits`. O Gemini CLI antigo deixou de aceitar o
login do Google AI Pro em 06/2026, por isso o Antigravity. Vídeo continua só local (SANA).

## Benchmark próprio e janela de sensores (v1.7)
Benchmark em Python puro + NumPy + torch (já instalados), num processo separado; threads com SHA-256/zlib
(liberam o GIL) em vez de multiprocessing. As referências de pontuação não mudam depois de publicadas. A janela
de sensores lê o LibreHardwareMonitor (servidor web na 8085) e soma o Windows e o nvidia-smi; sem o LHM aparece
um aviso.

## Nemotron como opção, não como padrão (v1.7)
Testado com o prompt e as ferramentas reais: o Nemotron 3 Nano 4B chamou ferramentas erradas ou inexistentes
(4 de 6 erros); o Qwen 3 4B acertou todas. Fica na lista para quem quiser testar.

## Word, Excel e PowerPoint do zero com texto simples (v1.7.6)
O conteúdo de `criar_documento` vem num texto parecido com Markdown (`#`, `-`, células separadas por `|`), não num
JSON estruturado, para o Ollama também acertar. Fórmulas do Excel em inglês (o .xlsx guarda assim; o Excel traduz).
Não precisa do Office: python-docx, python-pptx e openpyxl.

## Modo Local com VoiceStudio pela API da ElevenLabs (v1.7.7)
> **Substituída** (nota de 23/12/2026, só histórico). Hoje: no Híbrido a voz é a ElevenLabs, com a voz da Microsoft de
> reserva; no Modo Local a IA é no PC, mas a voz é a da Microsoft (Edge TTS, online: o texto falado sai do PC). Voz
> offline, só o Kokoro (sem internet ou com "Só offline" nos Ajustes). Com o servidor ligado, a voz clonada dele vem
> primeiro. VoiceStudio e Piper saíram do código.
O VoiceStudio imita a API da ElevenLabs, então a voz local é um pedido HTTP para `127.0.0.1:3900/elevenlabs` (fixo em
127.0.0.1: no Modo Local a IA e a voz ficam no PC; pesquisas, clima, notícias, Hub de IAs e celular continuam na
internet quando pedidos), sem chave (uma chave errada é recusada) e em PCM 24 kHz (sem
decodificar). O modo é aplicado em memória no `jarvis.py` (o config guarda as escolhas do Híbrido). O Jarvis não instala
o VoiceStudio: o instalador do GitHub pode não ter assinatura (Smart App Control); a versão da Microsoft Store tem.
O app da Store roda numa caixa isolada: não consegue abrir o Python que ele mesmo instala (`spawn EPERM`, e o
`0xc0000135` com o ambiente dentro do AppData) nem falar com 127.0.0.1. Por isso o ambiente fica em `~/VoiceStudio`
(escolhido no app) e o Jarvis liga o motor por fora (`voz.abrir_voicestudio`: `uvicorn main:app --host 127.0.0.1`,
sem janela, registro em `~/VoiceStudio/motor.log`) quando o Modo Local não o encontra. Enquanto sobe ele responde 503;
leva ~45 s até a 1ª frase e ~1 s por frase depois. Licenças do OmniVoice e do tokenizador aceitas pelo usuário via
`/models/licenses/accept` (o app não alcança o motor para mostrar o catálogo).
Trocar de modo por voz (`trocar_modo`) está em `PERIGOSAS`: reinicia o Jarvis, então sempre pede "sim". Grava o
config por arquivo temporário e `os.replace`, e reinicia pelo mesmo `_sair(reiniciar=True)` dos Ajustes.

## Modo Local cabendo numa placa com pouca VRAM
> **Substituída em parte** (23/12/2026): o que fala de VoiceStudio e Piper é histórico, e o Whisper hoje usa float16
> na placa. O contexto de 8.192 e os 60 s de pouca RAM continuam.
As 53 ferramentas ocupam ~5.460 tokens: com as instruções, 6.144 de contexto estourava e o Ollama cortava a conversa.
Contexto de 8.192 (KV de 1,15 GB). Para o Qwen 3 4B caber inteiro (37/37 camadas, ~85 tokens/s; com 6 camadas na CPU
eram 5 a 17), o Whisper usa int8_float16 no Modo Local (~0,3 GB a menos). Orçamento medido: Qwen 3,6 + Whisper 1,1 +
VoiceStudio 1,1 + Windows ~0,7 = ~6,8 GB no total. Demora do VoiceStudio (40 s) manda só aquela frase no Piper; a pausa
de 1 min fica só para o motor fechado (antes uma demora trocava a voz por 1 min). Whisper continua carregando antes da
IA ao sair do modo jogo: se o Ollama ocupasse a placa antes, o Whisper cairia para a CPU (~4 s por frase).
Enquanto o motor sobe (só depois de ligar o PC: ele sobrevive aos reinícios do Jarvis), as frases esperam em vez de
irem no Piper: uma voz diferente na saudação parecia defeito. O modo jogo por "pouca RAM" precisa de 60 s seguidos
(jogo e tela cheia seguem com 10 s): o PyTorch do motor subindo derrubava a RAM livre a 0,5 GB por alguns segundos.

## RAM: OpenBLAS com poucas threads
> **Substituída em parte** (23/12/2026): os trechos sobre o motor do VoiceStudio e `voz_local_no_hibrido` são
> histórico. A regra do OpenBLAS continua.
O numpy e o scipy (puxado pelo openWakeWord) trazem cada um um OpenBLAS que reserva memória por núcleo lógico:
~1 GB só por importar. O jarvis.py põe `OPENBLAS_NUM_THREADS=1` antes de tudo (o Jarvis sem IA e Whisper caiu de
1,13 para 0,19 GB); o benchmark de CPU libera os núcleos com `threadpoolctl` só durante a multiplicação de matrizes
(nota igual, ~500 GFLOPS). O motor do VoiceStudio sobe com 2 threads e sem ditado, MCP e estatísticas.
`OMNIVOICE_FREE_VRAM_BEFORE_GENERATE=never`: com menos de 6 GB de RAM disponível (comum em PC com pouca RAM) o motor apagava o
cache da voz clonada antes de cada frase e reprocessava a referência (frase de ~1,5 s virava 4 a 6 s).
Testado o Qwen3-TTS 0.6B Base (faster-qwen3-tts) com o mesmo trecho: clona bem e tem streaming (1º pedaço em 0,6 s),
mas ocupa ~3,2 GB da placa e não cabe na placa junto com a IA local. Fica o OmniVoice. Picar a 1ª frase não compensa:
"Pois não," (1,5 s de áudio) leva 1,2 s, quase o mesmo de uma frase inteira.
`voz_local_no_hibrido`: a voz do VoiceStudio também no Híbrido, com a ElevenLabs e a Microsoft de reserva.

## Microfone pelo padrão do Windows via Core Audio (v1.7.7)
O PortAudio só lê o dispositivo padrão ao iniciar. Ler o padrão pelo Core Audio (ctypes cru, sem comtypes/pycaw) a cada
2 s e reabrir o microfone quando muda custa ~3 ms e não precisa de biblioteca nova.

## VoiceStudio removido
> Continua valendo no notebook. A voz clonada com Qwen3-TTS só existe no servidor (ver "Servidor na rede").
Tirado do Jarvis e do PC a pedido do usuário. No uso real travava: o modelo (OmniVoice) disputava a placa com a
IA local e o Whisper e a RAM com o resto do PC (4 a 8 s por frase), a referência clonada trazia ruído e eco, e no
Híbrido o Jarvis ficou preso em "falando" esperando o motor subir. Não voltar a ele (nem ao Qwen3-TTS, que ocupa
~3,2 GB de placa). A IA local de reserva sai da placa quando o Claude
está online (o Ollama guardava o modelo de uma sessão no Modo Local com keep_alive=-1).

## Piper trocado pelo Kokoro; Modo Local com a voz da Microsoft
O usuário não gostou de nenhuma voz do Piper (Faber, Cadu, Jeff, Tugão) nem das do Kokoro sozinhas, e escolheu o William
(en-AU-WilliamMultilingualNeural, Edge TTS, fala português) também no Modo Local: o Modo Local agora é "IA no PC", e o
texto falado vai para a Microsoft. Sem internet fala o Kokoro (kokoro-onnx, int8, voz pm_alex: a única masculina em
PT que o Whisper entendeu sem erro; ~0,8 s por frase na CPU, ~160 MB de RAM, sem placa). Piper removido (pacote, vozes e
download no preparar.py). Não voltar ao Piper.

## WhatsApp Web na pílula
O usuário quer o WhatsApp DENTRO da pílula, não numa janela. O WhatsApp Web não deixa ser embutido (iframe), então o
botão estica a pílula para 900 (base reta) e cola embaixo uma janela sem borda, da mesma largura e com só os cantos
de baixo redondos: parece uma peça só. O botão de novo, ou o mouse fora da pílula e do WhatsApp por 1 s, recolhe (fica carregado; o modo jogo fecha de vez,
~300 MB). Logado, o WhatsApp põe lista e conversa lado a lado e precisa de ~880 px: com 654 o chat saía cortado.
Em tela menor a página diminui o zoom até caber (WA_CABER). `enviar_whatsapp` manda por ele:
abre a conversa por `web.whatsapp.com/send?phone=...&text=...` (escondida, se a janela estiver fechada), clica em
enviar e espera a caixa esvaziar e o relógio sumir. Sem login (QR code na tela) cai no jeito antigo (app + Enter).
O login fica salvo porque o `webview.start` usa `private_mode=False` com `storage_path=dados_webview/` (gitignored:
tem a sessão do WhatsApp). Nenhuma página do Jarvis usa localStorage, então guardar dados não muda as outras janelas.
A confirmação antes de enviar (PERIGOSAS) continua.

## Ilha do Jarvis (Fase A, protótipo)
Modo novo por cima do que existe, sem apagar a esfera, o Holodesk e o Centro: `interface_modo` = "esfera" (padrão,
a pílula de antes), "ilha" ou "hibrido" (os dois carregam `ilha.html`). Voltar atrás = "esfera" no config.
A Ilha usa a MESMA janela da pílula (já resolve foco, clique que atravessa, tela cheia e posição): no modo Ilha a
janela nasce com 470 de altura e o recorte (SetWindowRgn) mostra só o estado atual: mini 150x30, barra 372x38 (mouse
por cima), Ilha aberta 780x450 com cantos de 28. Só aberta por clique ela tira o NOACTIVATE e pega o foco (campo de
texto, Esc); recolher (Esc, clique fora, modo jogo) devolve o NOACTIVATE. Launchpad (tela cheia) e Dock (lateral,
sem foco) são janelas próprias criadas só quando abertas e destruídas ao fechar (cada janela é um processo do
WebView2). Ponte JS→Python: `_ApiIlha` = `_Api` + expandir, launchpad, dock, metricas (só leitura) e
voltar_para_esfera; nada de eval. Vidro simulado (sem desfoque do Windows: o Mica pinta o retângulo todo e ignora o
recorte). Fase A: estados, abas, temas, apps e botões de energia são de exemplo e rotulados; métricas são reais.
Fase B (Jarvis de verdade na Ilha): o laço do HUD manda, só no modo Ilha, modo, cérebro, voz, 1ª frase, último
pedido e última resposta (`ao_falar`), a pergunta pendente (`fer.pergunta`, enquanto `fer.pendente` vale) e o
ditado. O Sim/Não da Ilha NÃO executa nada sozinho: vira "sim"/"não" na mesma fila do texto digitado, e quem decide
é o `resolver_pendente`, como na voz; sem confirmação pendente o clique é ignorado. Texto, ouvir e parar usam os
mesmos caminhos da interface nova (comandos, pedido_ouvir, pedido_parar). Nova conversa limpa o histórico do cérebro.
No ditado os atalhos da Ilha ficam desligados (só Parar, Dispensar e Encerrar ditado). Todo texto entra por textContent.
Vidro da Ilha: o acrílico do Windows (SetWindowCompositionAttribute) e o Mica pintam o retângulo todo da janela e
ignoram o recorte (testado). Então, só com a Ilha aberta, uma thread fotografa a área atrás dela 1 vez por segundo
(a janela sai da captura por WDA_EXCLUDEFROMCAPTURE só durante a foto), reduz a 1/6, desfoca e satura com o Pillow e
manda como fundo (data URL); a tinta do tema vai por cima (opacidade nos Ajustes da Ilha). Nada é salvo em disco.
Mini pílula e barra continuam pretas (ficam sempre na tela: uma foto parada ficaria velha). Custo medido: ~1,2% de CPU.
Fase C (Mídia e Central, `central.py`): o que está tocando vem do Windows (winrt-Windows.Media.Control, instalado
com o "sim" do usuário; sem ele a aba diz "leitor não instalado"); a capa só é relida quando a música muda e só entra
como data URL png/jpeg conferida. Controles pelas teclas de mídia (valem para o app ativo do Windows). Volume e mudo
pelo Core Audio por ctypes (IAudioEndpointVolume), sem pycaw. Wi-Fi (netsh, no máximo a cada 10 s), cabo e Bluetooth
(serviço bthserv) só leitura. Energia pela Ilha: o botão só cria a pergunta (`fer.executar("energia")`, ou a
pendência de bloquear_tela, que pela Ilha também pede "sim"); quem executa é o "sim" pelo resolver_pendente.
Depois do sim, `fer.energia_agendada` faz a pílula contar ("⏻ 29 s") e a aba Jarvis mostrar Cancelar
(cancelar_desligamento, que agora também cancela o atraso de suspender e de "sair"). "sair" (encerrar sessão) entrou
na ferramenta energia com 15 s de espera.
Borda da Ilha: o pywebview não faz janela transparente de verdade (testados transparent=True e
DwmExtendFrameIntoClientArea: fundo cinza/preto). Solução, a mesma da roda: `_HaloIlha` (subclasse do `_Halo`)
desenha por cima do recorte um anel suavizado (UpdateLayeredWindow, cliques passam): preto na pílula/barra; na Ilha
aberta, com os mesmos pixels do vidro (a foto desfocada com a tinta do tema, refeita junto com o vidro 1×/s), então
não aparece contorno. Um aro escuro sólido foi testado e o usuário recusou ("fundo preto").
Com a escala em 100% (96 DPI) a Ilha já desenha em resolução nativa; o "pixelado" era o recorte.
Fase D: Launchpad com os apps do Get-StartApps (sem desinstaladores, manuais e links), categorias por palavras do
nome, ícones do Windows (IShellItemImageFactory) com cache em `icones/` (gitignored); a página só recebe o número de
cada app, e o Python abre pelo AppID (explorer shell:AppsFolder). Botão direito fixa (launchpad_apps_fixados no
config). Ferramentas rápidas: OCR e captura pelo recorte do Windows (ms-screenclip, espera a imagem na área de
transferência), seletor de cor com Ctrl (não clica em nada), Pomodoro = lembrete de 25 min, nota rápida em
"Notas rápidas.txt" (escrever_nota pelo _rodar, que registra e respeita bloqueios), conversor com o diálogo nascendo
da Ilha, e "texto copiado" vira pedido para a IA usar area_transferencia (marca "leu de fora").
Fase E: a aba Aparência salva no config.json (`ilha_aparencia`: tema, opacidade, movimento, vidro; e `ilha_dock_lado`),
tudo conferido no Python. "Vidro fosco: Não" para a foto do fundo (gasta menos). Os "efeitos ambientes" animados ficaram
de fora (custo de CPU/GPU sobre a esfera, e ninguém pediu).
Dock: não fica por cima dos apps. Some sozinho e volta quando o mouse encosta na borda da tela, na altura dele
(ocultar automático, thread `_dock_na_borda`; não aparece em jogo nem com app em tela cheia). Preto vidro sólido,
borda lisa pelo `_HaloIlha`, marca no item aberto e um botão que abre os nomes para dentro da tela.
Revisão visual da Fase A (prompt do usuário): a Ilha aberta flutua 12 px abaixo do topo com os 4 cantos de 24 px e
sombra suave (desenhada pelo anel, que também faz a borda fina); pílula e dock em preto vidro #06080c com a linha clara fina na borda (o azul foi recusado); tinta do vidro nunca
abaixo de 0,68 e véu da tinta atrás de texto e botões (≈0,9 efetivo; contraste medido ≥4,5:1 em fundo escuro, claro e
colorido); uma linha de status só (sem a grade MODO/CÉREBRO/VOZ; latência só em Sistema); escala 12/14/16/20;
microfone com anel fino e cor por estado, onda só ouvindo/falando; "Ouvir agora" primária, "Parar fala" só com fala
ativa, Enviar desabilitado com o campo vazio; barra VISUAL só no "Modo protótipo" (Aparência, `ilha_aparencia.dev`);
bateria abaixo de 25% fora da tomada desliga o vidro (fica quase sólida).
Menu circular (roda) e painel do monitor também em preto vidro: fundo #06080c (FUNDO e a cor do anel suave), tons neutros no lugar do azul e borda branca fina; as cores de estado e o gradiente que gira continuam.
Launchpad, apresentação (apresentacao_esfera.html) e Centro de Comando (interface.html e centro.html) também em preto vidro: fundo #06080c (também o padrão da esfera.js e o fundo das janelas, FUNDO), superfícies e bordas neutras; o Launchpad usa a tela de trás reduzida e desfocada (só em memória) sob um véu escuro. Os destaques coloridos ficaram para estado, botão principal e efeitos da esfera.

## Servidor na rede (fala, voz clonada e IA local)
O pesado pode ir para um PC Linux com NVIDIA (`servidor_jarvis.py`; guia em `biblioteca/servidor.md`). O notebook fica
com o microfone, o "hey Jarvis", as janelas e os comandos do Windows. Liga com `"servidor"` no config e a chave em
`chave_servidor.txt` (a mesma nos dois). Sem resposta do servidor, cada parte volta ao notebook (pausa de 60 s; 10 min
se o servidor estiver sem a voz clonada). O Ollama do servidor fica em 127.0.0.1: ele não tem senha, então o serviço
repassa `/api/*` só com a chave. Só a biblioteca padrão no serviço (http.server), sem registro dos pedidos.
A voz clonada volta, agora no servidor: o VoiceStudio e o Qwen3-TTS tinham saído por falta de placa e RAM no
notebook, o que não vale para uma placa dedicada só para isso. Modelo: Qwen3-TTS 1.7B Base (Apache 2.0, português,
clona com poucos segundos), o 0.6B com `--modelo-voz` para o Modo Local com modelo grande. Escolha final por teste de
ouvido (Qwen3-TTS 1.7B, VoxCPM2 e Chatterbox PT-BR) quando o servidor existir. A voz do servidor é a 1ª da fila,
antes da ElevenLabs; frase a frase como as outras (streaming dentro da frase fica para depois do teste).

O ponto da pílula volta a pulsar no repouso (o usuário sentiu falta); só fica parado no modo jogo e com "Reduzir movimento".

Tela cheia de navegador ou player de vídeo (modo_jogo.VIDEO) não liga o modo jogo: cada vídeo do Firefox em tela cheia
fazia o Jarvis dormir e acordar 1 min depois. Dock e pílula continuam se escondendo na tela cheia. Jogo pelo navegador
(nuvem) não entra sozinho: "modo jogo" por voz.

Modo jogo só sai sozinho quando entrou por um jogo da lista `jogos`. Por tela cheia, uso alto ou pouca RAM ele espera o
"hey Jarvis" (o que ele mesmo avisa ao entrar): esses sinais oscilam e ele saía no meio de vídeos e jogos sem bordas.

Overlay de FPS em preto vidro (#06080c, medidores neutros, cor só no FPS e nas temperaturas), cantos de 16 px com a
borda lisa do halo, como o dock. Mesmos dados e mesmo contrato atualizar().

Botão "OVERLAY FPS" da roda: fora de jogo mostra/esconde o overlay na hora (overlay_fora); no jogo continua ligando e
desligando a preferência overlay_fps. Antes, fora de jogo ele só mudava a preferência e nada aparecia.

Overlay de FPS clean: sem a linha da borda, sem a sombra do halo e sem o brilho no alto (o usuário não gostou dos
detalhes nas bordas). Fica 100% opaco (era 90%): com o anel opaco, a diferença aparecia como contorno.

Overlay opaco no _preparar (era 230): o _mostrar repreparava a janela a cada vez e devolvia os 90%, e o anel opaco virava
contorno grosso. Atalho do HUD: com jogo ou app em tela cheia na frente mexe só no overlay (mesmo fora do modo jogo);
o menu circular só abre sem nada em tela cheia.

## Chave do Claude só pelo arquivo (23/12/2026)
`cerebro_claude.py` lê só o `chave_anthropic.txt`. Sem ele, ou vazio, avisa e usa a IA local: não tenta
`ANTHROPIC_API_KEY` nem o login do `ant auth login`.
O cliente da Anthropic ignora o ambiente: destino fixo em `https://api.anthropic.com`, sem proxy (nem o do Windows) e sem
`ANTHROPIC_CUSTOM_HEADERS` (zera `_custom_headers`, atributo interno do SDK: conferir ao atualizar o `anthropic`). Proxy
só se o usuário pedir.

Bateria no overlay de FPS: ícone e porcentagem no topo, ao lado do 1% LOW (escolha do usuário; a linha própria embaixo da
v1.9.4 foi descartada). Verde na tomada, amarelo até 40%, vermelho até 20%; some num PC sem bateria. A janela segue em
256x156. Sem leitura de FPS, o recado (ex.: "aguardando o jogo no RivaTuner") fica no lugar do gráfico.

Jarvis.exe na raiz (pedido do usuário): iniciador em C# (`iniciador.cs`) compilado no PC pelo `instalar.bat` com o csc.exe
do Windows. Só dá a partida no `venv\Jarvis\Jarvis.exe`, a cópia assinada do Python, que continua sendo o motor. Sem
assinatura: o Kaspersky barrou ("Acesso negado") até o usuário liberar, e um recompilado pode ser barrado de novo; por isso
o instalador não refaz o que já existe e o .exe fica fora do git e do release. O `iniciar.bat` segue como reserva.

Menu circular: o laço do HUD o recoloca quando o monitor principal ou a resolução muda (`_reposicionar_roda`), como já fazia
com a pílula; antes a posição só era calculada ao ligar. No modo jogo as opções aparecem sem a animação de entrada: pausada
no início, ela as deixava invisíveis.

## Escuta, cofre e integrações (25/12/2026)
Escuta: silêncio mínimo de 0,6 s (0,8 s no começo e depois de 4 s de fala); frase pela metade espera 2,5 s e é juntada.
Conversa aberta e interrupção usam filtro exigente (escolha do usuário), menos com pergunta ou lembrete esperando resposta.
As dicas longas do Whisper ficam: uma lista mais curta errou "Holodesk" no teste. Temperatura só até 0,2.
Cofre: DPAPI por usuário, sem senha própria. config.json continua em texto puro porque não guarda chave. O log em arquivo não
traz as falas, a menos que "falas_no_log" seja ligado.
Integrações por API direta, não MCP: servem também para a IA local e só ocupam a lista de ferramentas quando há chave.
E-mail só lê (EXAMINE e BODY.PEEK). Casa: sem fechadura, alarme, portão ou cortina. Comando livre da Alexa sempre confirma.
Alexa só pelo Home Assistant: a Amazon não tem porta para programas de terceiros controlarem as caixas.
Google Agenda não foi feita: o usuário marcou só Gmail. Não fazer "otimização profunda" nem download de vídeos.
Windows Hello (`hello.py`, opcional, "cofre_hello"): só as chaves pedem o Hello; lembretes, contatos e memória não, para
abrirem mesmo se ele for recusado ou refeito. Os arquivos do Jarvis têm registro (`integridade.dat`): só avisa, não bloqueia.
