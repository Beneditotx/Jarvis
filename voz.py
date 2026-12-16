"""Microfone, "hey Jarvis", fala->texto (Whisper) e texto->fala (Edge TTS online ou Piper offline)."""
import collections, difflib, os, queue, re, sys, threading, time
from pathlib import Path
import numpy as np

TAXA, BLOCO = 16000, 1280  # 80 ms
# shortcut: porta padrão do VoiceStudio fixa; se alguém mudar OMNIVOICE_PORT, vira uma opção dos Ajustes.
# Fixo em 127.0.0.1 de propósito: o Modo Local promete que a conversa não sai do PC
VOICESTUDIO = "http://127.0.0.1:3900"
# shortcut: pasta escolhida no app (Ambiente do aplicativo); se mudar de lugar, vira uma opção dos Ajustes
PASTA_VOICESTUDIO = Path.home() / "VoiceStudio"


def abrir_voicestudio():
    """Liga o motor do VoiceStudio por fora do app: o app da Store roda numa caixa isolada que não consegue abrir o
    Python dele (spawn EPERM) nem falar com 127.0.0.1. True se havia motor instalado para ligar."""
    import subprocess
    projeto = PASTA_VOICESTUDIO / "project"
    py = projeto / ".venv" / "Scripts" / "python.exe"
    if not py.exists():
        return False
    # RAM: OpenBLAS com 2 threads (~1 GB a menos; a voz roda na placa) e sem o que o Jarvis não usa (ditado, MCP).
    # FREE_VRAM_BEFORE_GENERATE=never: com menos de 6 GB de RAM livre (sempre, neste PC) ele apagava o cache da voz
    # clonada antes de cada frase e reprocessava a gravação de referência: ~1,5 s viravam ~4 s
    env = dict(os.environ, OMNIVOICE_DATA_DIR=str(PASTA_VOICESTUDIO / "data"),
               OMNIVOICE_CACHE_DIR=str(PASTA_VOICESTUDIO / "models"), OMNIVOICE_PORT="3900",
               OPENBLAS_NUM_THREADS="2", OMNIVOICE_PRELOAD_CAPTURE_ASR="0", OMNIVOICE_MCP_DISABLE="1",
               OMNIVOICE_ANALYTICS_DISABLED="1", OMNIVOICE_FREE_VRAM_BEFORE_GENERATE="never")
    log = open(PASTA_VOICESTUDIO / "motor.log", "ab")
    # --host 127.0.0.1: o motor nunca fica aberto para a rede
    subprocess.Popen([str(py), "-m", "uvicorn", "main:app", "--app-dir", str(projeto / "backend"),
                      "--host", "127.0.0.1", "--port", "3900"], cwd=projeto, env=env, stdout=log, stderr=log,
                     stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return True


def _dlls_nvidia():
    if sys.platform != "win32":
        return
    for base in map(Path, sys.path):
        for d in base.glob("nvidia/*/bin"):
            os.add_dll_directory(str(d))
            os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]


def _com(obj, indice, *tipos):
    """Método `indice` da tabela de uma interface COM (chamada crua por ctypes, sem comtypes)."""
    import ctypes
    tabela = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *tipos)(tabela[indice])


def dispositivos_padrao():
    """(microfone, alto-falante) padrão do Windows agora, como ids do Core Audio (None se não houver). O PortAudio só
    lê o padrão quando inicia: sem comparar isto, trocar o padrão ou conectar um fone exigia reiniciar o Jarvis."""
    import ctypes, uuid
    guid = lambda s: (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(s).bytes_le)
    ole = ctypes.windll.ole32
    ole.CoInitializeEx(None, 0)  # já iniciado nesta thread: devolve só um aviso
    enum = ctypes.c_void_p()
    if ole.CoCreateInstance(guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 23,  # MMDeviceEnumerator
                            guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), ctypes.byref(enum)) or not enum:
        return None
    ids = []
    try:
        for fluxo in (1, 0):  # eCapture, eRender (papel eConsole = o "dispositivo padrão" das Configurações)
            dev, nome = ctypes.c_void_p(), ctypes.c_wchar_p()
            if _com(enum, 4, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)(enum, fluxo, 0, ctypes.byref(dev)) or not dev:
                ids.append(None)  # nenhum dispositivo desse tipo
                continue
            if _com(dev, 5, ctypes.c_void_p)(dev, ctypes.byref(nome)) == 0:  # IMMDevice::GetId
                ids.append(nome.value)
                ole.CoTaskMemFree(nome)
            else:
                ids.append(None)
            _com(dev, 2)(dev)  # Release
    finally:
        _com(enum, 2)(enum)
    return tuple(ids)


class Ouvido:
    def __init__(self, cfg, carregar=True):
        _dlls_nvidia()
        self.cfg, self.modelo, self.trava, self.na_gpu = cfg, None, threading.Lock(), False
        if carregar:
            self.carregar()

    def carregar(self):
        from faster_whisper import WhisperModel
        cfg = self.cfg
        with self.trava:
            if self.modelo is not None:
                return
            self.na_gpu = False
            # "auto" (ou true): usa a placa se ela estiver ligada agora; false: sempre o processador
            if cfg.get("usar_gpu_na_fala", "auto") and self._placa_ligada():
                try:
                    # Modo Local: a IA e o VoiceStudio dividem a placa; int8 ocupa ~0,6 GB a menos e entende igual
                    tipo = "int8_float16" if cfg.get("modo") == "local" else "float16"
                    self.modelo = WhisperModel(cfg["modelo_fala"], device="cuda", compute_type=tipo)
                    self._transcrever(np.zeros(TAXA, np.int16), vad=False)  # aquece e testa a placa
                    self.na_gpu = True
                except Exception as e:
                    print(f"   Placa de vídeo indisponível para a fala ({e}); usando o processador.")
                    self.modelo = None
            if self.modelo is None and cfg.get("modelo_fala_cpu"):  # no processador o large-v3-turbo leva ~4 s por frase
                try:
                    self.modelo = WhisperModel(cfg["modelo_fala_cpu"], device="cpu", compute_type="int8",
                                               cpu_threads=cfg.get("threads_da_fala", 6))
                except Exception as e:  # ainda não baixado e sem internet: fica com o modelo que já está no PC
                    print(f"   Modelo rápido de fala indisponível ({type(e).__name__}); usando o {cfg['modelo_fala']}.")
            if self.modelo is None:
                self.modelo = WhisperModel(cfg["modelo_fala"], device="cpu", compute_type="int8",
                                           cpu_threads=cfg.get("threads_da_fala", 6))
            print("   Reconhecimento de voz na", "placa de vídeo." if self.na_gpu else "CPU.")

    @staticmethod
    def _placa_ligada():
        try:
            import ctranslate2
            return ctranslate2.get_cuda_device_count() > 0
        except Exception:
            return False

    def descarregar(self):
        """Modo jogo: solta o modelo de reconhecimento (~1,5 GB de RAM)."""
        import gc
        with self.trava:
            self.modelo = None
        gc.collect()

    def transcrever(self, audio, vad=True):
        self.carregar()
        try:
            with self.trava:
                return self._transcrever(audio, vad)
        except Exception as e:
            if not self.na_gpu:
                raise
            # a placa foi desligada com o Jarvis aberto: recarrega no processador e tenta de novo
            print(f"   A placa de vídeo parou de responder ({type(e).__name__}); passando a fala para a CPU.")
            cfg, self.cfg = self.cfg, dict(self.cfg, usar_gpu_na_fala=False)
            self.descarregar()
            self.carregar()
            self.cfg = cfg  # na próxima recarga (ex.: saída do modo jogo) tenta a placa de novo
            with self.trava:
                return self._transcrever(audio, vad)

    def _palavras(self):
        """Palavras que o Whisper deve preferir: apps comuns, a cidade e os nomes dos contatos (relidos a cada fala)."""
        try:
            from mensagens import _contatos
            nomes = [n for n in _contatos(Path(__file__).resolve().parent) if n != "exemplo"][:20]
        except Exception:
            nomes = []
        # frases de exemplo ensinam o Whisper o jeito dos pedidos (sem elas "que horas são" virava "que oração")
        # comandos do próprio Jarvis: "Apresente-se" saía "A presença", e Holodesk não é palavra que o Whisper conheça
        return (f"Jarvis, que horas são? Como está o tempo em {self.cfg.get('cidade', '')}? Abre o Spotify, o WhatsApp, "
                f"o YouTube, o Discord, o Steam, o Chrome e o Telegram. Apresente-se. Ativar o Holodesk, iniciar o "
                f"Centro de Comando, ativar gestos, modo jogo, mostrar o overlay de FPS. Dispensado. " + ", ".join(nomes))

    def _transcrever(self, audio, vad=True):
        seg, _ = self.modelo.transcribe(audio.astype(np.float32) / 32768, language="pt",
                                        beam_size=5 if self.na_gpu else 3,  # na placa sobra tempo para ouvir melhor
                                        vad_filter=vad, condition_on_previous_text=False, hotwords=self._palavras())
        # sem fala de verdade o Whisper inventa texto (muitas vezes repetindo as dicas): descarta trechos incertos
        texto = " ".join(s.text.strip() for s in seg if s.no_speech_prob < 0.6 and s.avg_logprob > -1.0
                         and s.compression_ratio < 2.2).strip()
        return "" if alucinacao(texto) else texto


def alucinacao(texto):
    """Texto em loop ("o WhatsApp, o WhatsApp, o WhatsApp...") é invenção do Whisper, não fala de alguém."""
    p = re.findall(r"\w+", texto.lower())
    return len(p) >= 8 and len(set(p)) / len(p) < 0.5


_UN = "zero um dois três quatro cinco seis sete oito nove dez onze doze treze quatorze quinze dezesseis dezessete dezoito dezenove".split()
_DZ = "_ _ vinte trinta quarenta cinquenta sessenta setenta oitenta noventa".split()
_CT = "_ cento duzentos trezentos quatrocentos quinhentos seiscentos setecentos oitocentos novecentos".split()


def _extenso(n):
    """Número inteiro por extenso em português (até 999.999; acima disso devolve os algarismos)."""
    if n < 20:
        return _UN[n]
    if n < 100:
        return _DZ[n // 10] + ("" if n % 10 == 0 else " e " + _UN[n % 10])
    if n < 1000:
        return "cem" if n == 100 else _CT[n // 100] + ("" if n % 100 == 0 else " e " + _extenso(n % 100))
    if n < 1_000_000:
        m, r = divmod(n, 1000)
        txt = "mil" if m == 1 else _extenso(m) + " mil"
        return txt if r == 0 else txt + (" e " if r < 100 or r % 100 == 0 else " ") + _extenso(r)
    return str(n)


_CANCELADO = threading.Event()
_CANCELADO.set()

def _para_fala(t):
    """Escreve do jeito que se fala: as vozes (principalmente as em inglês, como o Brian) leem mal algarismos.
    19h09 / 19:09 -> dezenove e nove, 25°C -> vinte e cinco graus, 3,5 -> três vírgula cinco."""
    import re
    fem = lambda n: _extenso(n).replace("um", "uma").replace("dois", "duas")  # "uma hora", "vinte e duas"
    # "vinte horas e sete minutos": "vinte e sete" soava como 27
    hora = lambda m: fem(int(m[1])) + (" hora" if int(m[1]) == 1 else " horas") + (
        "" if int(m[2]) == 0 else " e " + _extenso(int(m[2])) + (" minuto" if int(m[2]) == 1 else " minutos"))
    t = re.sub(r"\b(\d{1,2})[h:](\d{2})(?:min)?\b", hora, t)
    t = re.sub(r"\b(\d{1,2})h\b", lambda m: fem(int(m[1])) + (" hora" if int(m[1]) == 1 else " horas"), t)
    t = re.sub(r"°\s?C\b|º\s?C\b|°|º(?=\s|$)", " graus", t)
    t = re.sub(r"(\d)\s?%", r"\1 por cento", t)
    t = re.sub(r"(\d)\s?km/h", r"\1 quilômetros por hora", t)
    t = re.sub(r"(\d)\s?km\b", r"\1 quilômetros", t)
    # siglas de hardware lidas letra a letra em inglês ("gee-bee") puxavam a voz da ElevenLabs para outro sotaque
    for sigla, nome in (("TB", "teras"), ("GB", "gigas"), ("MB", "megas"), ("GHz", "giga-hertz"),
                        ("MHz", "mega-hertz"), ("W", "watts"), ("rpm", "rotações por minuto")):
        t = re.sub(rf"(\d+(?:[.,]\d+)?)\s?{sigla}\b",
                   lambda m: f"{m[1]} {nome[:-1] if m[1] == '1' and nome.endswith('as') else nome}", t)
    t = re.sub(r"\bR\$\s?(\d[\d.]*)(?:,(\d{2}))?",
               lambda m: m[1] + " reais" + (f" e {int(m[2])} centavos" if m[2] and int(m[2]) else ""), t)
    t = re.sub(r"(\d)\.(\d{3})\b", r"\1\2", t)  # 1.500 -> 1500
    t = re.sub(r"(\d)\.(\d{1,2})\b", r"\1,\2", t)  # 3.2 (como a IA às vezes escreve) -> 3,2
    t = re.sub(r"(\d+),(\d+)", lambda m: _extenso(int(m[1])) + " vírgula " + " ".join(_extenso(int(c)) for c in m[2]), t)
    t = re.sub(r"\d+", lambda m: _extenso(int(m[0])), t)
    return re.sub(r"  +", " ", t)


class Boca:
    """Texto->fala. Usa a voz neural online da Microsoft (Edge TTS) se "voz_online" estiver no config;
    sem internet, cai sozinha para o Piper (offline). Enquanto uma frase toca, a próxima já é preparada."""

    def __init__(self, cfg, pasta):
        import sounddevice as sd
        self.sd, self.saida, self.pasta = sd, cfg["alto_falante"], Path(pasta)
        self.velocidade = cfg["velocidade_da_voz"]
        self.voz_online = cfg.get("voz_online")
        self.offline_ate, self.piper = 0.0, None
        # ElevenLabs (opcional): voz principal se houver chave e voz escolhida; o Antonio fica de reserva
        chave = Path(pasta) / "chave_elevenlabs.txt"
        self.eleven_voz = cfg.get("voz_elevenlabs")
        self.eleven_chave = chave.read_text(encoding="utf-8").strip() if chave.exists() and self.eleven_voz else None
        self.eleven_ate, self.eleven_ajustes = 0.0, None
        # VoiceStudio (Modo Local): voz clonada no próprio PC; o Piper fica de reserva
        local = cfg.get("modo") == "local" or cfg.get("voz_local_no_hibrido")  # no Híbrido, a ElevenLabs vira reserva
        self.voz_local = cfg.get("voz_local") if local else None
        self.local_ate = 0.0
        self.local_pronto = threading.Event()  # até o aquecimento acabar, as frases esperam em vez de irem no Piper
        if self.voz_local:
            threading.Thread(target=self._aquecer_local, daemon=True).start()
        else:
            self.local_pronto.set()
        if not self.voz_online:
            self._carregar_piper()
        self.textos, self.audios = queue.Queue(), queue.Queue()
        self.pendentes, self.trava = 0, threading.Lock()
        self.nome_ate = 0.0  # até quando o alto-falante está dizendo "Jarvis" (o microfone não pode achar que é o usuário)
        self.cortado = 0.0   # calar(): tudo o que foi pedido até este instante é descartado
        self.tocando = None  # frase (como foi escrita) que está saindo no alto-falante agora; a apresentação acompanha
        self.ditas = collections.deque(maxlen=8)    # (instante, frase) já tocadas: reconhece o próprio eco
        self.niveis = collections.deque(maxlen=60)  # (instante, volume) do que foi tocado: separa o eco da voz do usuário
        self._anterior = (None, None)   # (pedido, texto) da última frase gerada: dá continuidade ao tom
        self._ids = []  # request-id da ElevenLabs das frases já geradas desta resposta
        self.ao_falar = None  # a interface nova mostra cada frase assim que ela é gerada
        threading.Thread(target=self._sintetizar, daemon=True).start()
        threading.Thread(target=self._tocar, daemon=True).start()

    def falar(self, texto, cancelar):
        if not texto.strip():
            return
        print("JARVIS:", texto)
        if self.ao_falar:
            self.ao_falar(texto)
        original, texto = texto, _para_fala(texto)
        with self.trava:
            self.pendentes += 1
        self.textos.put((texto, cancelar, time.time(), original))

    def calar(self):
        """Para de falar agora e descarta as frases que já estavam na fila."""
        self.cortado = time.time()

    def nivel_saida(self, janela=0.6):
        """Volume mais alto tocado nos últimos `janela` s (o eco chega ao microfone com atraso)."""
        agora = time.time()
        return max((v for t, v in list(self.niveis) if agora - t < janela), default=0.0)

    def ocupada(self):
        return self.pendentes > 0

    def eco(self, texto, janela=20):
        """True se `texto` é quase todo palavras que ele mesmo disse nos últimos `janela` s."""
        palavras = re.findall(r"\w{3,}", texto.lower())
        agora = time.time()
        ditas = set(re.findall(r"\w{3,}", " ".join(f for t, f in list(self.ditas) if agora - t < janela).lower()))
        if len(palavras) < 2 or not ditas:
            return False
        iguais = sum(1 for p in palavras if difflib.get_close_matches(p, ditas, 1, 0.7))
        return iguais / len(palavras) >= 0.66

    def _terminou(self):
        with self.trava:
            self.pendentes -= 1

    def esperar(self, limite=20):
        fim = time.time() + limite
        while self.ocupada() and time.time() < fim:
            time.sleep(0.1)

    def descarregar(self):
        """Modo jogo: solta a voz offline, se ela estiver carregada (a online não ocupa RAM)."""
        if self.voz_online:
            self.piper = None
        if self.voz_local:  # o VoiceStudio é outro programa: pede para ele soltar o modelo da placa
            try:
                import urllib.request
                urllib.request.urlopen(urllib.request.Request(VOICESTUDIO + "/model/unload/tts", method="POST"),
                                       timeout=3).close()
            except Exception:
                pass

    # ---------- texto -> áudio ----------
    def _carregar_piper(self):
        if self.piper is None:
            from piper import PiperVoice, SynthesisConfig
            self.piper = (PiperVoice.load(str(self.pasta / "vozes" / "pt_BR-faber-medium.onnx")),
                          SynthesisConfig(length_scale=1 / self.velocidade))
        return self.piper

    def _por_piper(self, texto):
        voz, ajuste = self._carregar_piper()
        pedacos = list(voz.synthesize(texto, ajuste))
        if not pedacos:
            return np.zeros(0, np.int16), 22050
        return np.concatenate([p.audio_int16_array for p in pedacos]), pedacos[0].sample_rate

    def _por_edge(self, texto):
        import asyncio, edge_tts, miniaudio
        taxa = f"{round((self.velocidade - 1) * 100):+d}%"

        async def baixar():
            mp3 = bytearray()
            async for c in edge_tts.Communicate(texto, self.voz_online, rate=taxa).stream():
                if c["type"] == "audio":
                    mp3 += c["data"]
            return bytes(mp3)

        mp3 = asyncio.run(asyncio.wait_for(baixar(), 12))  # o serviço às vezes leva 3–5 s; 12 s só estoura se a rede caiu
        d = miniaudio.decode(mp3, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=24000)
        return np.array(d.samples, dtype=np.int16), 24000

    def _por_eleven(self, texto, anterior=None, ids=None):
        import json, urllib.request, miniaudio
        if self.eleven_ajustes is None:  # os ajustes salvos na voz, no site da ElevenLabs (lidos uma vez)
            try:
                req = urllib.request.Request(f"https://api.elevenlabs.io/v1/voices/{self.eleven_voz}/settings",
                                             headers={"xi-api-key": self.eleven_chave})
                with urllib.request.urlopen(req, timeout=10) as r:
                    self.eleven_ajustes = json.load(r)
            except Exception as e:
                print(f"   ElevenLabs: não li os ajustes da voz ({type(e).__name__}); usando os padrões.")
                self.eleven_ajustes = {"stability": 0.5, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True}
            # com estabilidade 0,5 a voz clonada às vezes "escorregava" para outra voz em frases longas com números
            # (clima); 0,8 com similaridade 0,85 resolvia, mas deixou a voz séria e grave demais. 0,6 é o meio-termo
            a = self.eleven_ajustes
            a["stability"] = max(a.get("stability") or 0, 0.6)
        veloc = self.velocidade * (self.eleven_ajustes.get("speed") or 1.0)
        # multilingual_v2: mais lento que o flash, mas fiel à voz clonada (o flash deixa ela fina).
        # Sem language_code, como no site: forçar "pt" puxava o sotaque para outro lado (aceita 0.7 a 1.2 de velocidade)
        # seed fixa: cada frase sorteava uma variação nova e o tom mudava de vez em quando
        corpo = {"text": texto, "model_id": "eleven_multilingual_v2", "seed": 1234,
                 "voice_settings": dict(self.eleven_ajustes, speed=min(1.2, max(0.7, veloc)))}
        # cada frase é gerada sozinha: a anterior mantém o tom e o sotaque (frases curtas saíam estranhas).
        # Frase solta (avisos, início de resposta): uma frase fixa ancora o tom, senão cada aviso saía num tom
        corpo["previous_text"] = anterior or "Às suas ordens, Senhor."
        if ids:  # frases já geradas desta resposta: a ElevenLabs emenda o tom nelas (vale mais que o previous_text)
            corpo["previous_request_ids"] = ids[-3:]
        req = urllib.request.Request(
            f"https://api.elevenlabs.io/v1/text-to-speech/{self.eleven_voz}?output_format=mp3_44100_128",
            data=json.dumps(corpo).encode(),
            headers={"xi-api-key": self.eleven_chave, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            mp3 = r.read()
            if ids is not None and r.headers.get("request-id"):
                ids.append(r.headers["request-id"])
        d = miniaudio.decode(mp3, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=24000)
        return np.array(d.samples, dtype=np.int16), 24000

    def _por_voicestudio(self, texto, limite=20):
        """VoiceStudio pela API dele compatível com a da ElevenLabs. Sem chave: em 127.0.0.1 ele não pede, e uma
        chave errada é recusada. PCM cru de 24 kHz: sem decodificar e na mesma taxa do alto-falante."""
        import json, urllib.parse, urllib.request
        corpo = {"text": texto, "model_id": "eleven_multilingual_v2", "language_code": "pt",  # eleven_* = motor ativo no app
                 "voice_settings": {"speed": min(1.2, max(0.7, self.velocidade))}}
        req = urllib.request.Request(
            f"{VOICESTUDIO}/elevenlabs/v1/text-to-speech/{urllib.parse.quote(str(self.voz_local), safe='')}"
            "?output_format=pcm_24000", data=json.dumps(corpo).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=limite) as r:
            dados = r.read()
        if dados[:4] == b"RIFF":  # veio WAV em vez de PCM cru
            import miniaudio
            d = miniaudio.decode(dados, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=24000)
            return np.array(d.samples, dtype=np.int16), 24000
        return np.frombuffer(dados[:len(dados) // 2 * 2], dtype=np.int16), 24000

    def _aquecer_local(self):
        """A 1ª frase do VoiceStudio carrega o modelo (~45 s): carrega já, para a 1ª resposta sair rápida. Com o motor
        fechado, liga ele e espera subir (o PyTorch demora ~1 min para importar)."""
        try:
            self._subir_local()
        finally:
            self.local_pronto.set()

    def _subir_local(self):
        import urllib.error
        fim, ligou = time.time() + 240, False
        while True:
            try:
                self._por_voicestudio("Olá.", limite=150)
                self.local_ate = 0.0  # as falhas enquanto ele subia não podem deixar a voz no Piper
                print("   Voz local (VoiceStudio) pronta.")
                return
            except urllib.error.HTTPError as e:
                if e.code != 503 or time.time() > fim:  # 503 = o motor ainda está subindo
                    print(f"   VoiceStudio recusou (HTTP {e.code}); a voz local fica no Piper.")
                    return
                time.sleep(3)
            except Exception as e:
                if not ligou and abrir_voicestudio():
                    ligou = True
                    print("   VoiceStudio fechado; ligando o motor.")
                    continue
                if not ligou or time.time() > fim:
                    print(f"   VoiceStudio não respondeu ({type(e).__name__}); a voz local fica no Piper até ele abrir.")
                    return
                time.sleep(3)

    def _sintetizar(self):
        while True:
            texto, cancelar, quando, original = self.textos.get()
            pedido, ultimo = self._anterior
            if pedido is not cancelar:
                self._ids = []  # resposta nova: emenda só nas frases dela
            self._anterior = (cancelar, texto)
            anterior = ultimo if pedido is cancelar else None  # só a frase anterior da MESMA resposta
            if quando <= self.cortado:
                cancelar = _CANCELADO
            self.audios.put((self._gerar(texto, cancelar, anterior, self._ids), cancelar, quando, original))

    def gerar(self, texto):
        """Áudio (int16, taxa) de um texto, sem tocar: usado nas respostas em áudio do Telegram."""
        return self._gerar(_para_fala(texto), threading.Event())

    def _gerar(self, texto, cancelar, anterior=None, ids=None):
        """VoiceStudio (Modo Local) ou ElevenLabs -> voz da Microsoft (Híbrido) -> Piper offline, o primeiro que funcionar."""
        import urllib.error
        audio = None
        while self.voz_local and not self.local_pronto.wait(0.5) and not cancelar.is_set():
            pass  # o motor está subindo: uma voz diferente no meio é pior que esperar
        if not cancelar.is_set() and self.voz_local and time.time() > self.local_ate:
            try:
                audio = self._por_voicestudio(texto, limite=40)
            except Exception as e:
                # erro ou demora só desta frase: ela vai no Piper; programa fechado: 1 min no Piper antes de tentar de
                # novo. Demora não pausa: era a placa ocupada por um instante, e a voz trocava por 1 min inteiro
                fechado = isinstance(e, urllib.error.URLError) and not isinstance(e, urllib.error.HTTPError)
                print(f"   VoiceStudio falhou ({getattr(e, 'code', type(e).__name__)}); "
                      + ("usando a voz reserva por 1 min." if fechado else "esta frase vai na voz reserva."))
                self.local_ate = time.time() + 60 if fechado else 0
                if fechado:  # o motor caiu no meio do uso: religa (no máximo 1 vez por minuto, pelo local_ate)
                    threading.Thread(target=self._subir_local, daemon=True).start()
        if audio is None and not cancelar.is_set() and self.eleven_chave and time.time() > self.eleven_ate:
            for tentativa in (1, 2):
                try:
                    audio = self._por_eleven(texto, anterior, ids)
                    break
                except Exception as e:
                    http = isinstance(e, urllib.error.HTTPError)
                    detalhe = ""
                    if http:
                        try:
                            detalhe = e.read().decode("utf-8", "replace")[:200]
                        except Exception:
                            pass
                    # 429 sem ser cota = servidor ocupado ou pedidos demais ao mesmo tempo (Telegram + voz): passa logo
                    if http and e.code == 429 and "quota" not in detalhe and tentativa == 1:
                        time.sleep(1)
                        continue
                    cota = http and (e.code in (401, 402) or "quota" in detalhe)
                    # sem crédito: 30 min no Antonio; sem internet: 1 min; erro só desta frase: só ela vai no Antonio
                    pausa = 1800 if cota else 0 if http else 60
                    print(f"   ElevenLabs falhou ({getattr(e, 'code', type(e).__name__)} {detalhe}); "
                          + (f"usando o Antonio por {pausa // 60} min." if pausa else "esta frase vai no Antonio."))
                    self.eleven_ate = time.time() + pausa
                    break
        if audio is None and not cancelar.is_set():
            if self.voz_online and time.time() > self.offline_ate:
                for tentativa in (1, 2):  # falhas soltas são comuns: tenta de novo antes de desistir
                    try:
                        audio = self._por_edge(texto)
                        break
                    except Exception as e:
                        erro = type(e).__name__
                        if isinstance(e, TimeoutError):  # já esperou 12 s: não dobra a espera
                            break
                if audio is None:
                    print(f"   Voz online indisponível ({erro}); usando a voz offline por 20 s.")
                    self.offline_ate = time.time() + 20
            if audio is None:
                try:
                    audio = self._por_piper(texto)
                except Exception as e:
                    print("   Erro na voz:", e)
        return audio

    # ---------- áudio -> alto-falante ----------
    def _tocar(self):
        while True:
            audio, cancelar, quando, original = self.audios.get()
            try:
                if audio is not None and len(audio[0]) and not cancelar.is_set() and quando > self.cortado:
                    dados, taxa = audio
                    self.tocando = original
                    self.ditas.append((time.time(), original))
                    if "jarvis" in original.lower():  # duração da frase + folga do buffer de áudio e do eco
                        self.nome_ate = time.time() + len(dados) / taxa + 1.2
                    passo = taxa // 20
                    # latency="high": buffer maior, não picota quando a CPU/placa está ocupada
                    with self.sd.OutputStream(samplerate=taxa, channels=1, dtype="int16", device=self.saida,
                                              latency="high") as s:
                        for i in range(0, len(dados), passo):
                            if cancelar.is_set() or quando <= self.cortado:
                                s.abort()
                                break
                            pedaco = dados[i:i + passo]
                            self.niveis.append((time.time(), float(np.sqrt(np.mean(pedaco.astype(np.float32) ** 2)))))
                            s.write(pedaco.reshape(-1, 1))
            except Exception as e:
                print("   Erro no áudio:", e)
            finally:
                self.tocando = None
                self._terminou()

    def bipe(self, freq=880):
        t = np.arange(int(24000 * 0.12)) / 24000
        onda = np.sin(2 * np.pi * freq * t) * np.hanning(len(t)) * 0.25
        try:
            self.sd.play(onda.astype(np.float32), 24000, device=self.saida)
        except Exception as e:
            print("   Erro no bipe:", e)


class Gravador:
    """Junta os blocos de uma fala e avisa quando ela terminou (função pura, fácil de testar)."""
    def __init__(self, silencio, espera):
        self.silencio, self.espera = silencio, espera
        self.antes = collections.deque(maxlen=6)
        self.blocos, self.quieto, self.total, self.voz, self.falado = [], 0.0, 0.0, 0, 0.0

    def por(self, bloco, prob):
        dt = len(bloco) / TAXA
        self.total += dt
        fala = prob > 0.5
        self.quieto = 0.0 if fala else self.quieto + dt
        self.falado += dt if fala else 0.0
        if not self.blocos:
            self.antes.append(bloco)
            self.voz = self.voz + 1 if fala else 0
            if self.voz >= 2:
                self.blocos = list(self.antes)
            return "nada" if not self.blocos and self.total >= self.espera else None
        self.blocos.append(bloco)
        # no começo da frase a pessoa costuma pausar ("abre... o Steam"): só corta com silêncio maior
        silencio = self.silencio if self.falado >= 1.0 else max(self.silencio, 0.7)
        return "pronto" if self.quieto >= silencio or self.total > 30 else None

    def audio(self):
        return np.concatenate(self.blocos)


class Interrupcao:
    """Percebe o usuário falando por cima do Jarvis. O microfone também capta a voz dele pelo alto-falante (eco),
    mas o eco acompanha o volume do que está tocando; a voz do usuário não. Compara microfone / saída com o
    normal dos últimos ~3 s e só dispara com fala (VAD) bem acima disso por `blocos` seguidos (8 = 640 ms)."""

    def __init__(self, fator=5.0, blocos=8):
        self.fator, self.blocos = fator, blocos
        self.razoes = collections.deque(maxlen=40)
        self.recentes = collections.deque(maxlen=6)  # começo da fala do usuário, para não perder a primeira palavra
        self.seguidos = 0

    def por(self, bloco, prob, saida):
        self.recentes.append(bloco)
        mic = float(np.sqrt(np.mean(bloco.astype(np.float32) ** 2)))
        r = mic / (saida + 300)
        base = float(np.median(self.razoes)) if len(self.razoes) >= 10 else None
        alto = base is not None and prob > 0.6 and mic > 300 and r > self.fator * max(base, 0.02)
        self.seguidos = self.seguidos + 1 if alto else 0
        # só aprende enquanto a voz dele está tocando: o silêncio entre frases baixava a base e o eco passava por usuário
        if not alto and saida > 300:
            self.razoes.append(r)
        if self.seguidos >= self.blocos:
            self.seguidos = 0
            return True
        return False


class Vigia:
    def __init__(self):
        from openwakeword.model import Model
        from openwakeword.vad import VAD
        self.oww = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
        self.vad, self.mudo_ate, self.seguidos = VAD(), 0, 0

    def acordou(self, bloco, limite):
        nota = max(self.oww.predict(bloco).values())
        # dois blocos seguidos (160 ms): um "hey Jarvis" de verdade fica alto por vários; pico solto de ruído/jogo não
        self.seguidos = self.seguidos + 1 if nota >= limite else 0
        if self.seguidos < 2 or time.time() < self.mudo_ate:
            return False
        self.seguidos = 0
        self.mudo_ate = time.time() + 2
        self.oww.reset()
        return True

    def voz(self, bloco):
        return float(self.vad.predict(bloco, 640))
