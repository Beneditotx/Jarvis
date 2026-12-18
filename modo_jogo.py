"""Modo jogo: decide quando o Jarvis deve soltar a RAM da IA e do reconhecimento de voz.

Gatilhos automáticos (todos ajustáveis no config.json):
  - um jogo da lista "jogos" está aberto;
  - algum programa está em tela cheia (menos navegadores e players de vídeo, em VIDEO);
  - sobrou menos que "ram_livre_minima_gb" de memória disponível.
Só sai sozinho quando entrou por um jogo da lista; nos outros casos espera o "hey Jarvis". Para sair sozinho, nenhum gatilho pode estar ativo por 1 minuto (no modo jogo, processador ou placa de vídeo acima
de "alto_uso_pct" também conta: a tela cheia de jogos sem bordas some por minutos e ele acordava no meio da partida) e precisa haver RAM
suficiente para recarregar tudo sem sufocar o PC.
"""
import ctypes, os, time
import psutil

GB = 1024 ** 3
USO_DO_JARVIS_GB = 5.0   # IA (~3,2 GB) + reconhecimento turbo (~1,5 GB) + resto, medido neste PC
USO_ONLINE_GB = 1.5      # com o Claude a IA não ocupa RAM: só o reconhecimento (~0,6 GB na placa, ~1 GB na CPU)
ENTRAR_APOS, SAIR_APOS = 10, 60  # segundos com o gatilho ligado/desligado antes de mudar
# vídeo em tela cheia não é jogo: o Jarvis dormia a cada vídeo do YouTube e acordava 1 min depois de sair dele
VIDEO = {"firefox.exe", "chrome.exe", "msedge.exe", "brave.exe", "opera.exe", "vivaldi.exe", "vlc.exe", "mpv.exe",
         "mpc-hc64.exe", "mpc-be64.exe", "potplayermini64.exe", "wmplayer.exe", "video.ui.exe",
         "microsoft.media.player.exe", "netflix.exe", "spotify.exe"}


def tela_cheia():
    """True se o Windows diz que há um app em tela cheia (jogo, apresentação ou vídeo)."""
    estado = ctypes.c_int(0)
    pid = ctypes.c_ulong(0)  # tela cheia do próprio Jarvis (Holodesk, apresentação) não é jogo
    ctypes.windll.user32.GetWindowThreadProcessId(ctypes.windll.user32.GetForegroundWindow(), ctypes.byref(pid))
    if pid.value == os.getpid():
        return False
    try:
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(estado)) != 0:
            return False
    except Exception:
        return False
    return estado.value in (2, 3, 4)  # BUSY (tela cheia), D3D tela cheia, modo apresentação


def frente_e_video():
    """True se a janela da frente é de um navegador ou player de vídeo."""
    pid = ctypes.c_ulong(0)
    ctypes.windll.user32.GetWindowThreadProcessId(ctypes.windll.user32.GetForegroundWindow(), ctypes.byref(pid))
    try:
        return psutil.Process(pid.value).name().lower() in VIDEO
    except psutil.Error:
        return False


def ram_disponivel_gb():
    return psutil.virtual_memory().available / GB


def ram_do_jarvis_gb():
    """Memória usada pelo Jarvis (este Python) + pela IA no Ollama."""
    total = 0
    for p in psutil.process_iter(["name", "pid"]):
        try:
            nome = (p.info["name"] or "").lower()
            if p.info["pid"] == os.getpid() or nome.startswith("ollama"):
                total += p.memory_info().rss  # a "privada" conta ~3 GB reservados pela placa de vídeo
        except (psutil.Error, AttributeError):
            pass
    return total / GB


class Vigilante:
    def __init__(self, cfg):
        self.ativo = cfg.get("modo_jogo_automatico", True)
        self.jogos = {j.lower() for j in cfg.get("jogos", [])}
        self.usar_tela_cheia = cfg.get("modo_jogo_tela_cheia", True)
        self.ram_minima = cfg.get("ram_livre_minima_gb", 1.5)
        self.online = bool(cfg.get("cerebro_online"))
        self.uso = USO_ONLINE_GB if self.online else USO_DO_JARVIS_GB
        self.desde, self.ultimo, self.suprimido = None, None, False
        self.entrou_por = None
        self.alto_pct = cfg.get("alto_uso_pct", 60)
        self.gpu = None  # função que devolve a leitura da NVIDIA ({"uso": %...} ou None); o jarvis.py liga
        self.carga_alta, self._cpu = False, psutil.cpu_times()

    def _uso_alto(self):
        """Processador (média desde a última checagem, ~5 s) ou placa de vídeo acima de alto_uso_pct."""
        t = psutil.cpu_times()
        total = sum(t) - sum(self._cpu)
        cpu = 100 * (1 - (t.idle - self._cpu.idle) / total) if total > 0 else 0.0
        self._cpu = t
        try:
            gpu = ((self.gpu() if self.gpu else None) or {}).get("uso") or 0
        except Exception:
            gpu = 0
        self.carga_alta = cpu >= self.alto_pct or gpu >= self.alto_pct
        return self.carga_alta, cpu, gpu

    def motivo(self, em_jogo):
        """Por que o modo jogo deveria estar ligado agora (texto) ou None."""
        # mede sempre no modo jogo (antes dos retornos abaixo): carga_alta também endurece o "hey Jarvis"
        alto, cpu, gpu = self._uso_alto() if em_jogo else (False, 0, 0)
        self.carga_alta = alto
        if self.jogos:
            for p in psutil.process_iter(["name"]):
                if (p.info["name"] or "").lower() in self.jogos:
                    return f"jogo aberto ({p.info['name']})"
        if self.usar_tela_cheia and tela_cheia() and not frente_e_video():
            return "programa em tela cheia"
        if alto:
            return f"PC em alto uso (processador {cpu:.0f}%, placa de vídeo {gpu:.0f}%)"
        livre = ram_disponivel_gb()
        # com o cérebro online, dormir solta menos de 1 GB: não vale ficar surdo por falta de RAM
        if not em_jogo and not self.online and livre < self.ram_minima:
            return f"pouca RAM livre ({livre:.1f} GB)"
        if em_jogo and livre < self.ram_minima + self.uso:
            return f"RAM insuficiente para recarregar ({livre:.1f} GB livres)"
        return None

    def suprimir(self):
        """O usuário saiu do modo jogo na mão: não entra de novo sozinho até o gatilho atual sumir."""
        self.suprimido, self.desde = True, None

    def decidir(self, em_jogo):
        """Chame a cada poucos segundos. Devolve ("entrar", motivo), ("sair", None) ou (None, None)."""
        if not self.ativo:
            return None, None
        m = self.motivo(em_jogo)
        ligado = m is not None
        if ligado != self.ultimo:
            self.ultimo, self.desde = ligado, time.time()
        if not ligado:
            self.suprimido = False
        espera = time.time() - (self.desde or time.time())
        # falta de RAM precisa durar: carregar um modelo (IA, Whisper) dá picos de segundos que não são jogo
        if ligado and not em_jogo and not self.suprimido and espera >= (60 if m.startswith("pouca RAM") else ENTRAR_APOS):
            self.entrou_por = m
            return "entrar", m
        # só sai sozinho se entrou por um jogo da lista (o processo some quando ele fecha). Tela cheia, uso alto e RAM
        # oscilam (vídeo, alt+tab, a RAM que ele mesmo solta): saía e voltava toda hora. Nesses, só o "hey Jarvis" acorda
        if not ligado and em_jogo and espera >= SAIR_APOS and (self.entrou_por or "").startswith("jogo aberto"):
            return "sair", None
        return None, None
