<div align="center">

🌐 **English** · [Português](README.md)

# 🤖 J.A.R.V.I.S.

### Your personal voice assistant for Windows

Say *"Hey Jarvis"* and that's it: he opens apps, searches the web, controls your music,
keeps track of your reminders, watches over your PC and talks to you like a polite butler with a dry sense of humor.

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=for-the-badge&logo=windows&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Claude](https://img.shields.io/badge/AI-Claude%20%2B%20Ollama-D97757?style=for-the-badge&logo=anthropic&logoColor=white)
![PT-BR](https://img.shields.io/badge/speaks-PT--BR-009C3B?style=for-the-badge)

<img src="imagens/interface.jpg" alt="The new interface: chat, PC panels and the sphere that reacts to the voice" width="100%">

<sub>The new interface: chat, PC panels and the sphere that reacts to the voice</sub>

</div>

> 🇧🇷 **Language note:** Jarvis currently listens and speaks in **Brazilian Portuguese**.
> The example commands below are shown in Portuguese, with the English meaning next to them.

---

## ✨ Who is Jarvis

Jarvis runs quietly in the background, listening only for his wake word.
When you call him, he understands what you said, decides what to do and answers out loud,
sentence by sentence while he is still thinking. You can interrupt him at any time.

- 🧠 **Two brains:** uses **Claude** (online) when there is an API key and internet, and falls back on its own
  to a **local AI** (Ollama) when there isn't. It works even offline.
- 👂 **Great hearing:** **Whisper large-v3-turbo** speech recognition, on the graphics card when it is on
  and on the CPU when it isn't (great for laptops).
- 🗣️ **Natural voice:** Microsoft or ElevenLabs neural voices, with an offline voice (Piper) as backup.
- 🎮 **Stays out of your games:** switches to *game mode* on its own, frees memory and comes back when you call.

## 📸 Real screenshots

<table>
<tr>
<td width="50%"><img src="imagens/apresentacao-online.jpg" alt="The intro show (“apresente-se”): all systems online"><br><sub>The intro show (“apresente-se”): all systems online</sub></td>
<td width="50%"><img src="imagens/apresentacao-modulo.jpg" alt="The intro show presenting each module"><br><sub>The intro show presenting each module</sub></td>
</tr>
<tr>
<td width="50%"><img src="imagens/apresentacao-final.jpg" alt="The end of the intro: say “Hey Jarvis”"><br><sub>The end of the intro: say “Hey Jarvis”</sub></td>
<td width="50%" align="center"><img src="imagens/menu-circular.jpg" alt="The circular menu, always at hand in the screen corner" width="70%"><br><sub>The circular menu, always at hand in the screen corner</sub></td>
</tr>
</table>

## 🚀 What he does

| | Feature | Example (what you say → meaning) |
|---|---|---|
| 🖥️ | **Apps and websites** | *"Abre o Spotify"* → open Spotify · *"fecha o Chrome"* → close Chrome |
| 🔎 | **Search and news** | *"Quanto está o dólar?"* → dollar rate · *"quais as notícias?"* → top news |
| 🌦️ | **Weather** | *"Vai chover hoje?"* → will it rain today? |
| 🎵 | **Music and volume** | *"Toca lo-fi"* → play lo-fi · *"próxima"* → next · *"abaixa o volume"* → volume down |
| ⏰ | **Reminders and alarms** | *"Me lembra de beber água em 20 minutos"* → remind me in 20 min · *"me acorda às 7"* → wake me at 7 |
| 👀 | **Sees your screen** | *"O que é isso na tela?"* → what's on my screen? |
| ⌨️ | **Dictation** | *"Modo ditado"* → everything you say gets typed |
| 💬 | **Messages** | *"Lê minhas notificações"* → read my notifications · send WhatsApp messages |
| 📝 | **Notes** | *"Anota na lista de mercado: leite"* → add milk to the shopping list; text (.txt) or Markdown (.md) files, also on your Desktop |
| 📄 | **Word, Excel and PowerPoint** | *"Create a spending spreadsheet for the month"*, *"make a 5-slide presentation about solar power"*: made from scratch, no Office needed |
| 📊 | **PC health** | *"Como está o PC?"* → CPU, RAM, temperatures, on-screen HUD and in-game FPS |
| 🔮 | **Sphere interface** | *"Ativa o Holodesk"* (open the Holodesk): text chat, PC panels and a particle sphere that reacts to the voice; *"apresente-se"* plays the intro show |
| ⚡ | **Power** | Shut down / restart / sleep / hibernate the PC (always asks for confirmation) |
| 🔁 | **Routines** | Create a "study mode" that opens your apps and music with one command |
| ☀️ | **Good morning** | On the first chat of the day: reminders, weather and news |
| 🔄 | **File converter** | *"Converte o relatório para PDF"* → convert the report to PDF, or use the **Conversor** tab: documents, spreadsheets, presentations, images, audio, video, and any file to Markdown (.md): PDFs and images with OCR, audio and video transcribed |
| 🛡️ | **Security under your control** | **Segurança** tab: block actions, require confirmation and see a log of everything he did |
| 📱 | **From your phone** | Chat by text or voice message through **Telegram** or **WhatsApp** |
| 🎨 | **Images and videos on your PC** | *"Create an image of an astronaut cat"*, *"make a video of waves on a beach"*: NVIDIA SANA models, 100% local and free (needs an NVIDIA GPU) |
| 🤝 | **AI hub** | *"Have Claude build a website"*, *"ask ChatGPT for a logo image"*: they work in the background on your own plan, and Jarvis tells you when they finish |
| 🌡️ | **Sensors and benchmark** | Wheel › **HARDWARE** › **SENSORES**: every sensor with min, max and average, HWiNFO-style; *"run a benchmark"* scores your CPU and GPU; the windows open side by side and can be dragged |
| 🧠 | **Local Mode (100% on your PC)** | Settings › **Modo** or by voice ("modo local", "modo híbrido"): *Hybrid* uses Claude and ElevenLabs, with the PC as backup; *Local* keeps the AI (Qwen 3 or NVIDIA **Nemotron**) and the voice on your PC, with your voice cloned in [VoiceStudio](https://github.com/debpalash/VoiceStudio) or the offline Piper voice |

> 💡 No memorized phrases: just talk naturally. Say **"dispensado"** (dismissed) to make him stop listening.

## 📄 Files Jarvis creates

| How | Types | Where they go |
|---|---|---|
| **From scratch, by voice** | Text (.txt), Markdown (.md), Word (.docx), Excel (.xlsx) and PowerPoint (.pptx) | Documents\Jarvis or, if you ask, your Desktop |
| **Images and videos on your PC** | Images (.jpg) and 5-second videos (.mp4), with an NVIDIA GPU | Pictures\Jarvis and Videos\Jarvis |
| **Converting one of your files** | Documents (PDF, DOCX, DOC, RTF, ODT, TXT, HTML, XPS), spreadsheets (PDF, XLSX, XLS, CSV, ODS), presentations (PDF, PPTX, PPT, ODP, PNG, JPG), images (PNG, JPG, WEBP, BMP, GIF, TIFF, ICO, PDF), audio (MP3, WAV, OGG, FLAC, M4A, OPUS), video (MP4, MKV, AVI, MOV, WEBM, GIF) and any of them to .md | Next to the original (Word, Excel and PowerPoint need Office) |
| **Asking another AI** | Almost any file: websites, code, documents; ChatGPT makes images (.png) | Documents\Jarvis\Claude and Pictures\Jarvis |

> 🗑️ On the Desktop he only touches a file with the **exact name**, and when he replaces a file the old version goes to `Documents\Jarvis\lixeira`.

## 📥 Download and install

**Requirements:** Windows 10 or 11 · microphone · ~12 GB free · NVIDIA GPU *optional*

1. **Download the project:** click **`<> Code` → `Download ZIP`** here on GitHub
   (or run `git clone https://github.com/Beneditotx/Jarvis.git`).
2. **Extract** it to a simple folder, for example `C:\Apps\Jarvis`.
3. **Run `instalar.bat`** (install) and wait for it to finish. It installs Python 3.12, Ollama, the libraries,
   and downloads the voice models and the local AI (about 15 GB, first time only).
4. **Run `iniciar.bat`** (start) and say: ***"Hey Jarvis, que horas são?"*** (what time is it?)

> 🧪 Microphone trouble? Use `iniciar-texto.bat` to chat by typing.

### 🔑 Optional extras (make Jarvis even better)

Create these files in the Jarvis folder, each containing its key. They are **never** uploaded to GitHub.

| File | What for |
|---|---|
| `chave_anthropic.txt` | **Claude** online brain: faster, smarter answers |
| `chave_elevenlabs.txt` | Ultra-realistic **ElevenLabs** voice |
| `chave_telegram.txt` | Talk to Jarvis through **Telegram** |
| `chave_whatsapp.txt` | Talk to Jarvis through **WhatsApp** (official API) |
| `contatos.json` | Contacts for sending messages (see `contatos.exemplo.json`) |

**Images and videos on your PC** (~16 GB, NVIDIA GPU only):
`venv\Scripts\python.exe -m pip install -r requirements-gerador.txt`, then
`venv\Scripts\python.exe -c "import gerador; gerador.baixar_modelos()"`.

**Local voice (Local Mode)**: install **VoiceStudio** from the Microsoft Store and, under *App environment › Change*, pick `C:\Users\<you>\VoiceStudio` (outside AppData: inside it the Store app cannot run its own Python). Jarvis starts the engine by itself, on `127.0.0.1` only. To clone your voice, ~10 s of clean speech; then put the ID in Settings › Voz › Voz local (or `default`). The voice models are for **non-commercial** use (CC-BY-NC).

**Other AIs** (each one through your own subscription login, no API key): Claude Code (`claude`, then `/login`)
and ChatGPT (`npm i -g @openai/codex`, then `codex login`).

Step-by-step setup for each one, fine-tuning and game mode are in **[LEIA-ME.txt](LEIA-ME.txt)** (in Portuguese).
Almost everything can also be changed in the **Ajustes** (Settings) window, from the tray icon.

## 🔒 Privacy

- Keys, contacts, memory and reminders stay **only on your PC**.
- Speech recognition runs **locally**: microphone audio never leaves your computer.
  Only the text of your request goes to the online AI (if you use Claude), and the spoken text to the voice service.
- Risky actions (shutting down the PC, sending messages) **always ask for confirmation**, and so does any action right after
  reading a website, the screen or a notification: outside text never gives Jarvis orders.
- He never types into terminals or the Run box, and every action is logged in `jarvis.acoes.log`.

---

## License

MIT — see [LICENSE](LICENSE).

<div align="center">

Made with ☕ and Python · *"At your service, sir."*

</div>
