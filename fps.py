"""FPS de um jogo. Primeiro pelo RivaTuner (RTSS), que já mede o jogo e publica os números numa memória
compartilhada que qualquer programa lê, sem administrador. Sem o RTSS aberto, tenta o PresentMon (Intel), que
lê os eventos de vídeo do Windows (neste PC ele não recebe quadros sem administrador)."""
import collections, csv, ctypes, struct, subprocess, threading, time
from pathlib import Path

EXE = Path(__file__).resolve().parent / "presentmon" / "PresentMon.exe"
SEM_JANELA = 0x08000000


_k32 = ctypes.windll.kernel32
_k32.OpenFileMappingW.restype = ctypes.c_void_p
_k32.MapViewOfFile.restype = ctypes.c_void_p
_k32.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_size_t]
_k32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
_k32.CloseHandle.argtypes = [ctypes.c_void_p]


def rtss_apps():
    """[(pid, quadros, t0_ms, t1_ms, frametime_us)] do RivaTuner, ou None se ele não estiver aberto.
    Só ABRE a memória (OpenFileMapping): nunca a cria, para não atrapalhar o RTSS se ele abrir depois."""
    h = _k32.OpenFileMappingW(4, False, "RTSSSharedMemoryV2")  # FILE_MAP_READ
    if not h:
        return None
    try:
        v = _k32.MapViewOfFile(h, 4, 0, 0, 0)
        if not v:
            return None
        try:
            sig, _, tam, inicio, qtd = struct.unpack("<5I", ctypes.string_at(v, 20))
            if sig != 0x52545353:  # "RTSS"; vira "DEAD" quando o RivaTuner fecha
                return None
            dados = ctypes.string_at(v, inicio + tam * qtd)
        finally:
            _k32.UnmapViewOfFile(v)
    finally:
        _k32.CloseHandle(h)
    saida = []
    for i in range(qtd):
        o = inicio + i * tam
        pid, = struct.unpack_from("<I", dados, o)
        if pid:
            _, t0, t1, quadros, ft = struct.unpack_from("<5I", dados, o + 264)
            saida.append((pid, quadros, t0, t1, ft))
    return saida


class FPS:
    def __init__(self):
        self.pid, self.proc, self.erro = None, None, None
        self.quadros = collections.deque()  # (instante, ms do quadro)
        self.trava = threading.Lock()
        self.visto = {}  # pid -> (t1, quando mudou): entrada que para de mudar é de app que não desenha mais
        self.tentou = (None, 0.0)  # (pid, quando): não reabre o PresentMon para o mesmo jogo a cada 0,5 s

    def acompanhar(self, pid):
        """Passa a medir este processo (reinicia o PresentMon só se o processo mudou)."""
        if rtss_apps() is not None:  # RivaTuner aberto: não precisa do PresentMon
            if self.proc:
                self.parar()
            self.pid, self.erro = pid, None
            return
        if pid == self.pid and self.proc and self.proc.poll() is None:
            return
        if self.tentou[0] == pid and time.time() - self.tentou[1] < 30:  # falhou ou fechou há pouco: espera
            return
        self.tentou = (pid, time.time())
        self.parar()
        self.pid = pid
        if not EXE.exists():
            self.erro = "abra o RivaTuner"
            return
        self.erro = None
        try:  # o antivírus pode negar abrir programas a partir do Jarvis
            self.proc = subprocess.Popen(
            [str(EXE), "--process_id", str(pid), "--output_stdout", "--no_console_stats", "--v1_metrics",
             "--session_name", "JarvisFPS", "--stop_existing_session", "--terminate_on_proc_exit"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=SEM_JANELA)
        except OSError as e:
            self.proc, self.erro = None, f"abra o RivaTuner ({e.strerror or e})"
            return
        threading.Thread(target=self._ler, args=(self.proc,), daemon=True).start()

    def parar(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        self.proc, self.pid = None, None
        self.visto.clear()
        with self.trava:
            self.quadros.clear()

    def _ler(self, proc):
        leitor = csv.reader(proc.stdout)
        cab = next(leitor, None)
        if not cab or "MsBetweenPresents" not in cab:
            self.erro = (proc.stderr.read() or "sem dados").strip().splitlines()[-1][:120] if proc.poll() is not None \
                else "formato inesperado"
            return
        i = cab.index("MsBetweenPresents")
        for linha in leitor:
            try:
                ms = float(linha[i])
            except (ValueError, IndexError):
                continue
            agora = time.time()
            with self.trava:
                self.quadros.append((agora, ms))
                while self.quadros and agora - self.quadros[0][0] > 2:
                    self.quadros.popleft()
        if proc.returncode not in (None, 0) and not self.erro:
            self.erro = f"PresentMon parou (código {proc.returncode}); falta a permissão do grupo?"

    def _rtss(self, apps):
        """Do RivaTuner: o processo do jogo; se ele não aparecer (launcher, outra janela), o que desenhou por último."""
        agora, vivos = time.time(), []
        for pid, quadros, t0, t1, ft in apps:
            antes = self.visto.get(pid)
            if not antes or antes[0] != t1:
                self.visto[pid] = antes = (t1, agora)
            if quadros and t1 > t0 and agora - antes[1] < 2:
                vivos.append((pid == self.pid, t1, {"fps": 1000 * quadros / (t1 - t0),
                                                     "ms": ft / 1000 if ft else (t1 - t0) / quadros,
                                                     "low1": None, "fonte": "RTSS"}))
        return max(vivos, key=lambda x: x[:2])[2] if vivos else None

    def leitura(self):
        """{'fps', 'ms', 'low1', 'fonte'} (low1 só com o PresentMon), ou None sem dados."""
        apps = rtss_apps()
        if apps is not None:
            r = self._rtss(apps)
            self.erro = None if r else "aguardando o jogo no RivaTuner"
            return r
        with self.trava:
            ms = [q[1] for q in self.quadros if q[1] > 0]
        if len(ms) < 5:
            return None
        media = sum(ms) / len(ms)
        pior = sorted(ms)[-max(1, len(ms) // 100):]  # 1% piores quadros
        return {"fps": 1000 / media, "ms": media, "low1": 1000 / (sum(pior) / len(pior)), "fonte": "PresentMon"}
