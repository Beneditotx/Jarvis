"""Avisos do notebook: carregador desconectado, bateria baixa e CPU/GPU quentes.
Fala no PC e, se o usuário estiver longe (sem mexer no mouse/teclado há 5 min), manda no Telegram."""
import ctypes, threading, time

import psutil


class _ULTIMA(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def ocioso_s():
    """Segundos desde o último uso do mouse ou teclado."""
    u = _ULTIMA(ctypes.sizeof(_ULTIMA), 0)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(u))
    return (ctypes.windll.kernel32.GetTickCount() - u.dwTime) / 1000


class Avisos:
    def __init__(self, cfg, sensores, falar, celular=None):
        self.cfg, self.sens, self.falar, self.celular = cfg, sensores, falar, celular
        self.na_tomada, self.avisado = None, set()  # avisado: níveis de bateria já ditos nesta descarga
        self.quente_ate = {}  # componente -> só avisa de novo depois desta hora

    def iniciar(self):
        threading.Thread(target=self._rodar, daemon=True, name="avisos").start()

    def _rodar(self):
        while True:
            try:
                for texto in self.checar():
                    self._dizer(texto)
            except Exception as e:
                print(f"   Avisos: {e}")
            time.sleep(20)

    def _dizer(self, texto):
        self.falar(texto)
        if self.celular and ocioso_s() > 300:
            self.celular(texto)

    def checar(self, bat=None, cpu=None, gpu=None):
        """Devolve os avisos novos. Os parâmetros servem para testar sem hardware."""
        s, saida = self.cfg.get("como_te_chamar", "senhor"), []
        if self.cfg.get("avisos_bateria", True):
            bat = bat if bat is not None else psutil.sensors_battery()
            if bat:
                pct, tomada = round(bat.percent), bat.power_plugged
                if self.na_tomada and not tomada:
                    saida.append(f"{s}, o carregador foi desconectado. Bateria em {pct} por cento.")
                if tomada:
                    self.avisado.clear()
                else:
                    for nivel in (10, 20):  # do mais grave para o mais leve: só o mais grave é dito
                        if pct <= nivel and nivel not in self.avisado:
                            self.avisado.update(n for n in (10, 20) if n >= nivel)
                            saida.append(f"{s}, bateria em {pct} por cento." +
                                         (" Conecte o carregador agora." if nivel == 10 else " Melhor conectar o carregador."))
                            break
                self.na_tomada = tomada
        if self.cfg.get("avisos_temperatura", True):
            if cpu is None:
                cpu = self.sens.leitura()["cpu_temp"]  # precisa do LibreHardwareMonitor aberto
            if gpu is None:
                g = self.sens.gpu()  # None com a placa NVIDIA desligada: aí simplesmente não avisa
                gpu = g and g["temp"]
            agora = time.time()
            for nome, temp, limite in (("o processador", cpu, self.cfg.get("limite_temp_cpu", 95)),
                                       ("a placa de vídeo", gpu, self.cfg.get("limite_temp_gpu", 87))):
                if temp and temp >= limite and agora >= self.quente_ate.get(nome, 0):
                    self.quente_ate[nome] = agora + 600  # no máximo um aviso a cada 10 min
                    saida.append(f"{s}, {nome} está a {temp:.0f} graus. Vale aliviar a carga ou melhorar a ventilação.")
        return saida
