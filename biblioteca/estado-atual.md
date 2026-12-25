# Estado atual do Jarvis

Atualizado em 25/12/2026.

## Feito depois da v1.9.6, ainda sem release (25/12/2026)
- Escuta: menos frase cortada e filtro contra texto inventado. Cofre (DPAPI) para chaves e dados. Áudio do Telegram corrigido.
- Tranca das chaves com o Windows Hello e aviso de arquivo alterado: o Hello foi testado de verdade com uma chave falsa; falta a primeira
  abertura com as chaves reais.
- Volume por programa, música que abaixa, lembrete insistente, rotinas com mais passos, hábitos, contagem e limpeza leve.
- Gmail, Spotify, Home Assistant/Alexa, Todoist, Notion, GitHub e webhooks: testados só com serviços simulados.
- Falta com o usuário: usar a escuta no dia a dia e criar as chaves das contas.

## Publicado
- **v1.9.6** (24/12/2026): menu circular volta ao lugar ao trocar de monitor (troca real confirmada pelo usuário) e mostra as
  opções no modo jogo.
- **v1.9.5** (24/12/2026): bateria no topo do overlay (ícone e porcentagem) e aviso de bloqueio do `Jarvis.exe` no README.
- **v1.9.4** (24/12/2026): bateria no overlay de FPS, `Jarvis.exe` na raiz e chave do Claude só de `chave_anthropic.txt`,
  sem usar a variável de ambiente.
- **v1.9.x:** servidor na rede, overlay de FPS novo, modo jogo mais estável.
- **v1.8.0:** Ilha do Jarvis (`"interface_modo": "ilha"`; "esfera" volta à pílula), Launchpad, dock e preto vidro.
- **v1.7.x:** imagem e vídeo no PC, hub de IAs, sensores e benchmark, documentos do Office, Modo Híbrido/Local (no Local a voz da Microsoft é online),
  Kokoro offline, WhatsApp na pílula.
- **v1.6.x:** interface de esfera e apresentação nova.

## Testado
- `Jarvis.exe`: aberto com dois cliques pelo usuário (24/12/2026), depois de liberado no Kaspersky.
- Confirmado pelo usuário no uso real (23/12/2026): Ilha, gestos com câmera, som da apresentação, interface nova e
  overlay da v1.9.3.
- Parcialmente: Kokoro e William (pouco uso).
- Claude e ChatGPT no hub. Gemini deixado de lado (o Google recusa a conta).
- Nemotron 3 Nano 4B errou 4 de 6 pedidos com ferramentas; o Qwen 3 4B segue padrão.
- Servidor: só com o notebook no papel de servidor e voz clonada simulada.
- Medidos: Whisper large-v3-turbo ~4,4 s por frase na CPU e ~0,3 s na placa; imagem ~30 s; vídeo ~7,5 min.

## Pendente com o usuário
- Montar o servidor (`biblioteca/servidor.md`), gravar a voz de referência e fazer o teste de ouvido.
- Medir o Whisper `small` na CPU (~480 MB) antes de pôr a opção nos Ajustes.
- WhatsApp pela pílula: fazer um teste de envio de verdade.
- WhatsApp para Windows: ainda interessa, como reserva; falta conectar no PC.
- Kokoro e William: usar mais no dia a dia.
- Testar por voz: imagem, vídeo e tarefa do Claude.
- Opcional: liberar mais pastas para o Claude Code em "claude_pastas".

## Próximo
- Reestruturar a Ilha com a nova versão do Opus.

## Adiado
- Mandar de volta pelo Telegram as imagens e vídeos pedidos por lá.
- Etapa 5 (impressão 3D) e Etapa 6 (telefonia, caminho B, sem conta criada).

## PC do usuário
Os detalhes do PC ficam fora do repositório público.
