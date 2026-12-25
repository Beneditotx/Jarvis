# Jarvis com um servidor na rede

O notebook continua com o microfone, o "hey Jarvis", as janelas e os comandos do Windows. O servidor faz o pesado:
fala→texto (Whisper), a voz clonada (Qwen3-TTS) e a IA local (Ollama). Se o servidor não responder, o notebook faz
tudo sozinho, como antes.

## 1. No servidor (Ubuntu, Zorin, Pop!_OS ou outro derivado do Ubuntu)

1. Instale o sistema e o **driver da NVIDIA** (no Zorin/Ubuntu: app "Drivers adicionais", o driver "proprietário,
   testado"). Reinicie e confira com `nvidia-smi`.
2. Em Configurações → Energia, desligue a **suspensão automática** (o servidor precisa ficar acordado). Reserve um **IP fixo** para o servidor no roteador (ex.: `192.168.0.50`).
3. Instale o **Ollama** (`curl -fsSL https://ollama.com/install.sh | sh`) e baixe o mesmo modelo do `config.json`
   do notebook (`ollama pull qwen3:4b-instruct`). Deixe o Ollama como vem: ele só escuta no próprio servidor
   (127.0.0.1); o notebook fala com ele pelo serviço do Jarvis, que exige a chave.
4. Baixe o Jarvis (o repositório é público; só `servidor_jarvis.py` e `requirements-servidor.txt` são usados aqui):
   ```
   sudo apt install git python3-venv
   git clone https://github.com/Beneditotx/Jarvis.git ~/jarvis
   ```
   Para atualizar depois: `cd ~/jarvis && git pull` e reinicie o serviço (`sudo systemctl restart jarvis`).
5. Crie o ambiente:
   ```
   cd ~/jarvis && python3 -m venv venv && venv/bin/pip install -r requirements-servidor.txt
   ```
6. **Chave:** gere uma (`python3 -c "import secrets; print(secrets.token_urlsafe(32))"`) e salve a MESMA em
   `~/jarvis/chave_servidor.txt` e em `chave_servidor.txt` na pasta do Jarvis no notebook. Nunca vai para o git.
   Para levar arquivos do notebook ao servidor (a chave, a voz de referência) sem pendrive: no servidor
   `sudo apt install openssh-server`; no notebook (PowerShell) `scp chave_servidor.txt USUARIO@192.168.0.50:~/jarvis/`.
   Copie antes de abrir o Jarvis: ao abrir, ele criptografa o arquivo do notebook, e essa versão não serve no servidor.
7. **Voz clonada:** `voz_referencia.wav` (10 a 20 s da voz, sem eco, sem música, microfone perto da boca) e
   `voz_referencia.txt` (o texto exato que é dito na gravação), na mesma pasta. Sem eles o servidor fica só com
   o Whisper e a IA, e o notebook segue com a voz de sempre.
8. **Firewall:** só a rede de casa chega na porta do serviço:
   ```
   sudo ufw allow from 192.168.0.0/24 to any port 8765 proto tcp
   sudo ufw enable
   ```
   (troque `192.168.0.0/24` pela faixa da sua rede). Nunca abra essa porta no roteador. Fora de casa: Tailscale.
9. **Testar à mão** (a 1ª vez baixa os modelos, alguns GB):
   ```
   cd ~/jarvis
   LIBS=$(venv/bin/python -c 'import os, nvidia.cublas.lib, nvidia.cudnn.lib; print(os.path.dirname(nvidia.cublas.lib.__file__) + ":" + os.path.dirname(nvidia.cudnn.lib.__file__))')
   LD_LIBRARY_PATH=$LIBS venv/bin/python servidor_jarvis.py
   ```
   Deve aparecer "Whisper pronto.", "Voz clonada pronta" e "Ouvindo na porta 8765.". Ctrl+C para parar.
10. **Ligar sozinho com o servidor** (no mesmo terminal do passo 9, que já tem o `LIBS`):
    ```
    sudo tee /etc/systemd/system/jarvis.service > /dev/null <<EOF
    [Unit]
    Description=Servico do Jarvis
    After=network-online.target ollama.service

    [Service]
    User=$USER
    WorkingDirectory=$HOME/jarvis
    Environment=LD_LIBRARY_PATH=$LIBS
    ExecStart=$HOME/jarvis/venv/bin/python servidor_jarvis.py
    Restart=on-failure

    [Install]
    WantedBy=multi-user.target
    EOF
    sudo systemctl daemon-reload && sudo systemctl enable --now jarvis
    ```
    Registro: `journalctl -u jarvis -f`.

## 2. No notebook

No `config.json`: `"servidor": "http://192.168.0.50:8765"` (o IP fixo do passo 2) e o `chave_servidor.txt` do
passo 6. Reinicie o Jarvis. No registro aparece "Reconhecimento de voz no servidor." e, no Modo Local,
"IA local no servidor.". Para voltar a tudo no notebook: `"servidor": ""`.

## Opções do serviço

- `--modelo-voz Qwen/Qwen3-TTS-12Hz-0.6B-Base`: voz mais leve (~3 GB de placa), para o Modo Local com um modelo
  grande no Ollama. O padrão é o 1.7B (melhor clonagem).
- `--modelo-fala large-v3-turbo` (padrão) e `--porta 8765` (padrão).

## Memória de vídeo de cada parte, mais ou menos

Whisper ~2 GB, Qwen3-TTS 1.7B ~4–5 GB, 0.6B ~3 GB, Ollama 4B ~4 GB, 8B ~6 GB. No Híbrido (Claude) sobra placa;
no Modo Local com um modelo de 8B, use a voz 0.6B.
