"""FPS de um jogo pelo PresentMon (Intel): lê os eventos de vídeo do Windows, sem injetar nada no jogo
(não mexe com anti-cheat). Sem administrador, a conta precisa estar no grupo "Usuários de log de desempenho"."""
import collections, csv, subprocess, threading, time
from pathlib import Path

EXE = Path(__file__).resolve().parent / "presentmon" / "PresentMon.exe"
SEM_JANELA = 0x08000000


class FPS:
    def __init__(self):
        self.pid, self.proc, self.erro = None, None, None
        self.quadros = collections.deque()  # (instante, ms do quadro)
        self.trava = threading.Lock()

    def acompanhar(self, pid):
        """Passa a medir este processo (reinicia o PresentMon só se o processo mudou)."""
        if pid == self.pid and self.proc and self.proc.poll() is None:
            return
        self.parar()
        if not EXE.exists():
            self.erro = "PresentMon não encontrado"
            return
        self.pid, self.erro = pid, None
        self.proc = subprocess.Popen(
            [str(EXE), "--process_id", str(pid), "--output_stdout", "--no_console_stats", "--v1_metrics",
             "--session_name", "JarvisFPS", "--stop_existing_session", "--terminate_on_proc_exit"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=SEM_JANELA)
        threading.Thread(target=self._ler, args=(self.proc,), daemon=True).start()

    def parar(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        self.proc, self.pid = None, None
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

    def leitura(self):
        """{'fps', 'ms', 'low1'} dos últimos 2 s, ou None sem dados."""
        with self.trava:
            ms = [q[1] for q in self.quadros if q[1] > 0]
        if len(ms) < 5:
            return None
        media = sum(ms) / len(ms)
        pior = sorted(ms)[-max(1, len(ms) // 100):]  # 1% piores quadros
        return {"fps": 1000 / media, "ms": media, "low1": 1000 / (sum(pior) / len(pior))}
