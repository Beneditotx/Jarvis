# Decisões

- **Sem administrador, sem exceção no antivírus.** Testes só por `python -` ou `python -c`, nunca arquivo .py de teste.
- **Dados locais.** Chaves só em `chave_*.txt` (fora do git). Nunca publicar dados pessoais no repositório público.
- **Holodesk na frente das janelas**, não como papel de parede animado: mais simples e estável. Não fica por cima de tudo (Alt+Tab funciona).
- **"EM ESPERA" só quando o Centro de Comando é chamado**, para não ocupar o monitor vertical o tempo todo.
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
