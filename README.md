<div align="center">

🌐 **Português** · [English](README.en.md)

# 🤖 J.A.R.V.I.S.

### Seu assistente de voz pessoal para Windows, em português

*"Hey Jarvis"* e pronto: ele abre programas, pesquisa na internet, controla a música,
cuida dos seus lembretes, vigia o PC e conversa com você como um mordomo educado e de humor seco.

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=for-the-badge&logo=windows&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Claude](https://img.shields.io/badge/IA-Claude%20%2B%20Ollama-D97757?style=for-the-badge&logo=anthropic&logoColor=white)
![PT-BR](https://img.shields.io/badge/idioma-PT--BR-009C3B?style=for-the-badge)

<img src="imagens/interface.jpg" alt="A interface nova: conversa, painéis do PC e a esfera que reage à voz" width="100%">

<sub>A interface nova: conversa, painéis do PC e a esfera que reage à voz</sub>

</div>

---

## ✨ Quem é o Jarvis

O Jarvis fica rodando discretamente no seu PC, ouvindo só a palavra de ativação.
Quando você chama, ele entende o que você disse, decide o que fazer e responde em voz alta,
frase a frase, enquanto ainda está pensando, e você pode interromper a qualquer momento.

- 🧠 **Dois cérebros:** usa o **Claude** (online) quando há chave e internet, e cai sozinho para
  uma **IA local** (Ollama) quando não há. Funciona até sem internet.
- 👂 **Ouve bem:** reconhecimento de voz **Whisper large-v3-turbo**, na placa de vídeo quando ela está
  ligada e no processador quando não está (ótimo para notebooks).
- 🗣️ **Fala natural:** vozes neurais da Microsoft ou ElevenLabs, com voz offline (Kokoro) de reserva.
- 🎮 **Não atrapalha os jogos:** entra em *modo jogo* sozinho, libera a memória e volta quando você chama.

## 📸 Imagens reais

<table>
<tr>
<td width="50%"><img src="imagens/apresentacao-online.jpg" alt="A apresentação (“apresente-se”): todos os sistemas online"><br><sub>A apresentação (“apresente-se”): todos os sistemas online</sub></td>
<td width="50%"><img src="imagens/apresentacao-modulo.jpg" alt="A apresentação mostrando cada módulo"><br><sub>A apresentação mostrando cada módulo</sub></td>
</tr>
<tr>
<td width="50%"><img src="imagens/apresentacao-final.jpg" alt="O fim da apresentação: diga “Hey Jarvis”"><br><sub>O fim da apresentação: diga “Hey Jarvis”</sub></td>
<td width="50%" align="center"><img src="imagens/menu-circular.jpg" alt="O menu circular, sempre à mão no canto da tela" width="70%"><br><sub>O menu circular, sempre à mão no canto da tela</sub></td>
</tr>
</table>

### 🏝️ Novo na v1.8.0: a Ilha do Jarvis

Uma pílula preta no topo da tela, que mostra o que o Jarvis está fazendo (ouvindo, pensando, falando) e, com um clique,
se abre num painel de vidro fosco com seis abas:

- **Jarvis:** a última conversa, campo para digitar, **Ouvir agora**, e o *Sim/Não* das confirmações na tela.
- **Mídia:** a música que estiver tocando em qualquer app (capa, tempo, anterior/pausar/próxima) e o volume do Windows.
- **Central:** volume, mudo, Wi-Fi, Bluetooth, bateria e energia (dormir, bloquear, reiniciar, sair, desligar, sempre com
  confirmação e com contagem para cancelar).
- **Sistema:** relógio, CPU, memória, placa de vídeo, disco, rede e temperaturas.
- **Ferramentas:** OCR de um recorte da tela, captura, seletor de cor (aponte e aperte Ctrl), Pomodoro, nota rápida,
  conversor de arquivos e o resumo do texto copiado.
- **Aparência:** seis temas, opacidade do vidro, lado do dock e vidro ligado/desligado, tudo salvo.

E mais:

- **Launchpad:** os apps do menu Iniciar com os ícones do Windows, em categorias, com busca e apps fixados.
- **Dock lateral:** atalhos para as janelas do Jarvis; fica escondido na borda da tela e aparece quando o mouse encosta.
- **Preto vidro em tudo:** pílula, dock, menu circular, Holodesk, Centro de Comando e apresentação no mesmo visual, com
  bordas suaves (sem serrilhado) e leitura garantida sobre qualquer papel de parede.

Para ligar: `"interface_modo": "ilha"` no `config.json` e reinicie o Jarvis. `"esfera"` volta à pílula clássica.

<table>
<tr>
<td width="50%"><img src="imagens/ilha-jarvis.jpg" alt="A Ilha aberta na aba Jarvis"><br><sub>A Ilha aberta: conversa, campo de texto e ações</sub></td>
<td width="50%"><img src="imagens/ilha-midia.jpg" alt="A aba Mídia"><br><sub>Mídia: o que está tocando em qualquer app</sub></td>
</tr>
<tr>
<td width="50%"><img src="imagens/ilha-ferramentas.jpg" alt="A aba Ferramentas"><br><sub>Ferramentas rápidas, todas no PC</sub></td>
<td width="50%"><img src="imagens/ilha-aparencia.jpg" alt="A aba Aparência"><br><sub>Aparência: temas e vidro, salvos</sub></td>
</tr>
<tr>
<td width="50%" align="center"><img src="imagens/ilha-pilula.jpg" alt="A pílula recolhida no topo da tela"><br><sub>Recolhida: só a pílula no topo</sub></td>
<td width="50%" align="center"><img src="imagens/dock.jpg" alt="O dock lateral" height="320"><br><sub>O dock lateral, que se esconde sozinho</sub></td>
</tr>
</table>

## 🚀 O que ele faz

| | Recurso | Exemplo |
|---|---|---|
| 🖥️ | **Programas e sites** | *"Abre o Spotify"*, *"fecha o Chrome"*, *"abre o YouTube"* |
| 🔎 | **Pesquisa e notícias** | *"Quanto está o dólar?"*, *"quais as notícias?"* |
| 🌦️ | **Clima** | *"Vai chover hoje?"* |
| 🎵 | **Música e volume** | *"Toca lo-fi"*, *"próxima"*, *"abaixa o volume"* |
| ⏰ | **Lembretes e alarmes** | *"Me lembra de beber água em 20 minutos"*, *"me acorda às 7"* |
| 👀 | **Vê a sua tela** | *"O que é isso na tela?"*, *"o download terminou?"* |
| ⌨️ | **Ditado** | *"Modo ditado"*: tudo o que você fala é digitado |
| 💬 | **Mensagens** | *"Lê minhas notificações"*, *"manda no WhatsApp pra mãe que vou chegar tarde"*; o botão de WhatsApp estica a pílula com o WhatsApp Web dentro, e o Jarvis envia por ele |
| 📝 | **Notas** | *"Anota na lista de mercado: leite"*, *"cria na área de trabalho um arquivo md com as minhas ideias"* |
| 📄 | **Word, Excel e PowerPoint** | *"Cria uma planilha de gastos do mês"*, *"faz uma apresentação de 5 slides sobre energia solar"*: criados do zero, sem precisar do Office |
| 📊 | **Saúde do PC** | *"Como está o PC?"*, temperaturas, HUD na tela e FPS nos jogos |
| 🔮 | **Interface de esfera** | *"Ativa o Holodesk"*: conversa por texto, painéis do PC e uma esfera de partículas que reage à voz; *"apresente-se"* abre a apresentação |
| 🏝️ | **Ilha do Jarvis** | Uma pílula no topo da tela que se abre em abas de vidro: conversa, mídia tocando, volume e rede, saúde do PC, ferramentas rápidas (OCR de um recorte, captura, seletor de cor, Pomodoro, nota rápida, conversor), temas e um **Launchpad** com os apps do menu Iniciar. Ligue com `"interface_modo": "ilha"` no `config.json`; `"esfera"` volta à pílula clássica (fotos em **Imagens reais**, acima) |
| ⚡ | **Energia** | *"Desliga / reinicia / suspende / hiberna o PC"* (sempre pede confirmação) |
| 🔁 | **Rotinas** | *"Cria a rotina estudo: abrir Notion e tocar lofi"*, depois *"modo estudo"* |
| ☀️ | **Bom dia** | Na primeira conversa da manhã: lembretes, clima e notícias |
| 🔄 | **Conversor de arquivos** | *"Converte o relatório para PDF"*, ou pela aba **Conversor**: documentos, planilhas, apresentações, imagens, áudio, vídeo, e qualquer arquivo para Markdown (.md): PDF e imagens com OCR, áudio e vídeo transcritos |
| 🛡️ | **Segurança sob controle** | Aba **Segurança**: bloqueie ações, exija confirmação e veja o histórico de tudo o que ele fez |
| 📱 | **Pelo celular** | Converse por texto ou áudio via **Telegram** ou **WhatsApp** |
| 🎨 | **Imagens e vídeos no PC** | *"Cria uma imagem de um gato astronauta"*, *"gera um vídeo de ondas na praia"*: modelos SANA da NVIDIA, 100% locais e grátis (precisa de placa NVIDIA) |
| 🤝 | **Hub de IAs** | *"Manda o Claude criar um site"*, *"pede pro ChatGPT uma imagem de logo"*: elas trabalham em segundo plano, pelo seu plano, e o Jarvis avisa quando terminam |
| 🌡️ | **Sensores e benchmark** | Roda › **HARDWARE** › **SENSORES**: todos os sensores com mínimo, máximo e média, como o HWiNFO; *"roda um benchmark"* dá a nota do processador e da placa de vídeo; as janelas abrem lado a lado e podem ser arrastadas |
| 🧠 | **Modo Local (IA no PC)** | Ajustes › **Modo** ou por voz ("modo local", "modo híbrido"): *Híbrido* usa o Claude e a ElevenLabs, com o PC de reserva; *Local* deixa a IA (Qwen 3 ou o **Nemotron** da NVIDIA) só no PC, com a voz da Microsoft escolhida em Ajustes (ou só a voz offline Kokoro, sem internet) |

> 💡 Não há frases decoradas: fale do seu jeito. Diga **"dispensado"** para ele parar de ouvir.

## 📄 Arquivos que o Jarvis cria

| Como | Tipos | Onde ficam |
|---|---|---|
| **Do zero, por voz** | Texto (.txt), Markdown (.md), Word (.docx), Excel (.xlsx) e PowerPoint (.pptx) | Documentos\Jarvis ou, se você pedir, na Área de Trabalho |
| **Imagens e vídeos no PC** | Imagens (.jpg) e vídeos de 5 s (.mp4), com placa NVIDIA | Imagens\Jarvis e Vídeos\Jarvis |
| **Convertendo um arquivo seu** | Documentos (PDF, DOCX, DOC, RTF, ODT, TXT, HTML, XPS), planilhas (PDF, XLSX, XLS, CSV, ODS), apresentações (PDF, PPTX, PPT, ODP, PNG, JPG), imagens (PNG, JPG, WEBP, BMP, GIF, TIFF, ICO, PDF), áudio (MP3, WAV, OGG, FLAC, M4A, OPUS), vídeo (MP4, MKV, AVI, MOV, WEBM, GIF) e qualquer um deles para .md | Ao lado do original (Word, Excel e PowerPoint precisam do Office) |
| **Pedindo a outra IA** | Praticamente qualquer arquivo: sites, código, documentos; o ChatGPT gera imagens (.png) | Documentos\Jarvis\Claude e Imagens\Jarvis |

> 🗑️ Na Área de Trabalho ele só mexe num arquivo com o **nome exato**, e quando substitui um arquivo a versão antiga vai para `Documentos\Jarvis\lixeira`.

## 📥 Como baixar e instalar

**Requisitos:** Windows 10 ou 11 · microfone · ~12 GB livres · placa NVIDIA *opcional*

1. **Baixe o projeto:** clique em **`<> Code` → `Download ZIP`** aqui no GitHub
   (ou use `git clone https://github.com/Beneditotx/Jarvis.git`).
2. **Extraia** numa pasta simples, por exemplo `C:\Apps\Jarvis`.
3. **Abra `instalar.bat`** e espere terminar. Ele instala o Python 3.12, o Ollama, as bibliotecas
   e baixa os modelos de voz e a IA local (cerca de 15 GB, só na primeira vez).
4. **Abra `Jarvis.exe`** (o instalador cria na pasta) e diga: ***"Hey Jarvis, que horas são?"***

> 🛡️ **O Windows ou o antivírus bloqueou o `Jarvis.exe`?** Ele é criado no seu PC a partir do `iniciador.cs` e não tem
> assinatura digital, por isso pode ser barrado (às vezes só aparece "Acesso negado").
> - **Antivírus (ex.: Kaspersky):** se você confia no arquivo, permita só o `Jarvis.exe` no aviso do antivírus. Não
>   precisa desativar a proteção.
> - **Controle Inteligente de Aplicativos (Smart App Control) do Windows 11:** ele não permite liberar um programa
>   específico. Não o desligue por causa disso: use o `iniciar.bat`.
>
> O `iniciar.bat` abre o mesmo Jarvis, usando o Python, que é assinado.

> 🧪 O microfone deu problema? Use `iniciar-texto.bat` para conversar digitando.

### 🔑 Opcionais (deixam o Jarvis ainda melhor)

Crie estes arquivos na pasta do Jarvis, cada um com a sua chave. Eles **nunca** vão para o GitHub.

| Arquivo | Para quê |
|---|---|
| `chave_anthropic.txt` | Cérebro online **Claude**: respostas mais rápidas e inteligentes |
| `chave_elevenlabs.txt` | Voz ultra-realista da **ElevenLabs** |
| `chave_telegram.txt` | Falar com o Jarvis pelo **Telegram** |
| `chave_whatsapp.txt` | Falar com o Jarvis pelo **WhatsApp** (API oficial) |
| `chave_gmail.txt` | Ler seus e-mails (só leitura): linhas `email=` e `senha=` (senha de app do Google) |
| `chave_spotify.txt` | Curtidas, playlists e faixas do **Spotify** Premium: `client_id=`; depois diga *"conectar o Spotify"* |
| `chave_casa.txt` | **Home Assistant** (Smart Life e Alexa entram por ele): `url=` e `token=` |
| `chave_todoist.txt` · `chave_notion.txt` · `chave_github.txt` | Tarefas, páginas e notificações: `token=` |
| `chave_automacoes.txt` | Webhooks (n8n, Make, Zapier, IFTTT): um `nome=endereço` por linha |
| Ajustes > Contatos | Contatos para enviar mensagens no WhatsApp |

Pergunte *"como ligo o Spotify?"* que ele explica cada uma. Na primeira vez que o Jarvis abre, os arquivos são
criptografados; para trocar uma chave, apague o conteúdo e cole a nova.

**Imagens e vídeos no PC** (~16 GB, só com placa NVIDIA):
`venv\Scripts\python.exe -m pip install -r requirements-gerador.txt` e depois
`venv\Scripts\python.exe -c "import gerador; gerador.baixar_modelos()"`.

**Outras IAs** (cada uma pelo login da sua assinatura, sem chave de API): Claude Code (`claude`, depois `/login`)
e ChatGPT (`npm i -g @openai/codex`, depois `codex login`).

O passo a passo de cada um, os ajustes finos e o modo jogo estão no **[LEIA-ME.txt](LEIA-ME.txt)**.
Quase tudo também pode ser mudado pela janela **Ajustes**, no ícone da bandeja.

## 🔒 Privacidade

- Chaves, contatos, memória, lembretes e histórico ficam **só no seu PC**, criptografados pela sua conta do Windows (DPAPI):
  copiados para outro PC ou outra conta, não abrem. Em Ajustes > Segurança dá para exigir também o **Windows Hello**
  (rosto, digital ou PIN) para abrir as chaves, o que dificulta a vida de um vírus na sua conta. Ele avisa se um arquivo dele mudar.
- O reconhecimento de voz roda **localmente**: o áudio do microfone não sai do computador.
  Só o texto do pedido vai para a IA online (se você usar o Claude) e o texto falado para o serviço de voz.
- Ações perigosas (desligar o PC, enviar mensagens) **sempre pedem confirmação**, e qualquer ação depois de ler um site,
  a tela ou uma notificação também: texto de fora nunca dá ordens ao Jarvis.
- Ele nunca digita em terminais nem na caixa Executar, e cada ação fica registrada (Ajustes > Segurança > Histórico de ações).
- E-mails, Todoist, Notion e GitHub contam como texto de fora. Fechaduras, alarmes e portões ele não controla.

---

## Licença

MIT — veja [LICENSE](LICENSE).

<div align="center">

Feito com ☕ e Python · *"Às suas ordens, senhor."*

</div>
