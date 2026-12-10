"""Leitura do hardware para o HUD e para o status: psutil (sempre), nvidia-smi (placa NVIDIA ligada)
e LibreHardwareMonitor (temperaturas, ventoinhas, clocks, energia e voltagens).

O LibreHardwareMonitor precisa estar aberto (como administrador, pelo próprio usuário) com
Options > Remote Web Server > Run ligado; o Jarvis só lê http://localhost:8085/data.json.
"""
import json, re, shutil, subprocess, threading, time
from urllib.request import urlopen

import psutil

GB = 1024 ** 3
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TIPOS = {"temperatures": "Temperature", "load": "Load", "clocks": "Clock", "fans": "Fan", "powers": "Power",
         "voltages": "Voltage", "controls": "Control", "data": "Data", "throughput": "Throughput"}


def _numero(texto):
    m = re.search(r"-?\d+(?:[.,]\d+)?", str(texto or ""))
    return float(m.group().replace(",", ".")) if m else None


def _categoria(sensor_id, imagem, nome_hw):
    s = f"{sensor_id} {imagem} {nome_hw}".lower()
    if "cpu" in s and "gpu" not in s:
        return "cpu"
    if "gpu" in s or "nvidia" in s or "radeon" in s:
        return "gpu"
    if any(x in s for x in ("nvme", "hdd", "ssd", "storage")):
        return "disco"
    if any(x in s for x in ("lpc", "mainboard", "motherboard", "superio")):
        return "placa-mae"
    if "ram" in s or "memory" in s:
        return "memoria"
    if "battery" in s:
        return "bateria"
    return "outro"


class Sensores:
    def __init__(self, cfg):
        self.url = cfg.get("lhm_url", "http://localhost:8085/data.json")
        self.trava = threading.Lock()
        self._lhm, self._lhm_t, self._lhm_falhou = [], 0.0, 0.0
        self._gpu, self._gpu_t, self._gpu_falhou = None, 0.0, 0.0
        self._io = None
        self.smi = shutil.which("nvidia-smi") or r"C:\Windows\System32\nvidia-smi.exe"
        psutil.cpu_percent(None)

    # ---------- LibreHardwareMonitor ----------
    def lhm(self):
        """Lista de sensores: dicts com hw, cat, tipo, nome, valor. Vazia se o LHM não estiver aberto."""
        agora = time.time()
        with self.trava:
            if agora - self._lhm_t < 1.5 or agora - self._lhm_falhou < 15:
                return self._lhm
        try:
            with urlopen(self.url, timeout=1.5) as r:
                arvore = json.loads(r.read().decode("utf-8", "replace"))
        except Exception:
            with self.trava:
                self._lhm, self._lhm_falhou = [], agora
            return []
        saida = []

        def andar(no, hw="", imagem="", grupo=""):
            filhos = no.get("Children") or []
            img = no.get("ImageURL") or ""
            if filhos and no.get("Text", "").lower() in TIPOS:
                grupo = TIPOS[no["Text"].lower()]
            elif filhos and img and not img.endswith(("computer.png", "transparent.png")) and "SensorId" not in no:
                hw, imagem = no.get("Text", hw), img
            limite = any(x in no.get("Text", "").lower() for x in ("critical", "warning", "limit", "threshold"))
            if not filhos and no.get("Value") not in (None, "") and not limite:
                valor = _numero(no.get("Value"))
                if valor is not None:
                    saida.append({"hw": hw, "cat": _categoria(no.get("SensorId", ""), imagem, hw),
                                  "tipo": no.get("Type") or grupo, "nome": no.get("Text", ""), "valor": valor})
            for f in filhos:
                andar(f, hw, imagem, grupo)

        andar(arvore)
        with self.trava:
            self._lhm, self._lhm_t = saida, agora
        return saida

    def _pegar(self, sensores, cat, tipo, preferidos=()):
        lista = [s for s in sensores if s["cat"] == cat and s["tipo"] == tipo]
        for p in preferidos:
            for s in lista:
                if p.lower() in s["nome"].lower():
                    return s["valor"]
        return max((s["valor"] for s in lista), default=None) if tipo == "Temperature" else None

    # ---------- NVIDIA ----------
    def gpu(self):
        agora = time.time()
        with self.trava:
            if agora - self._gpu_t < 2 or agora - self._gpu_falhou < 30:
                return self._gpu
        campos = "name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw,clocks.gr,fan.speed"
        try:
            r = subprocess.run([self.smi, f"--query-gpu={campos}", "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=4, creationflags=SEM_JANELA)
            v = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
            dado = {"nome": v[0].replace("NVIDIA GeForce ", ""), "uso": _numero(v[1]), "vram": _numero(v[2]) / 1024,
                    "vram_total": _numero(v[3]) / 1024, "temp": _numero(v[4]), "watts": _numero(v[5]),
                    "mhz": _numero(v[6]), "fan": _numero(v[7])}
        except Exception:
            with self.trava:
                self._gpu, self._gpu_falhou = None, agora
            return None
        with self.trava:
            self._gpu, self._gpu_t = dado, agora
        return dado

    # ---------- tudo junto (HUD) ----------
    def leitura(self):
        agora = time.time()
        v = psutil.virtual_memory()
        freq = psutil.cpu_freq()
        io_d, io_r = psutil.disk_io_counters(), psutil.net_io_counters()
        taxas = {"disco_l": 0.0, "disco_e": 0.0, "rede_d": 0.0, "rede_u": 0.0}
        if self._io:
            t0, d0, r0 = self._io
            dt = max(agora - t0, 0.1)
            if io_d and d0:
                taxas["disco_l"] = (io_d.read_bytes - d0.read_bytes) / dt
                taxas["disco_e"] = (io_d.write_bytes - d0.write_bytes) / dt
            taxas["rede_d"] = (io_r.bytes_recv - r0.bytes_recv) / dt
            taxas["rede_u"] = (io_r.bytes_sent - r0.bytes_sent) / dt
        self._io = (agora, io_d, io_r)
        s = self.lhm()
        g = self.gpu()
        bat = psutil.sensors_battery()
        return {
            "cpu": psutil.cpu_percent(None), "mhz": freq.current if freq else None,
            "cpu_temp": self._pegar(s, "cpu", "Temperature", ("Package", "Tctl", "Core Average", "Core Max")),
            "cpu_watts": self._pegar(s, "cpu", "Power", ("Package",)),
            "ram": (v.total - v.available) / GB, "ram_total": v.total / GB, "ram_pct": v.percent,
            "gpu": g, "gpu_temp_lhm": self._pegar(s, "gpu", "Temperature", ("Core", "GPU")),
            "fans": [x["valor"] for x in s if x["tipo"] == "Fan" and x["valor"] > 0],
            "disco_temp": self._pegar(s, "disco", "Temperature"),
            "bateria": (bat.percent, bat.power_plugged) if bat else None,
            "lhm": bool(s), **taxas,
        }

    # ---------- texto para a IA ----------
    def resumo_sensores(self):
        s = self.lhm()
        if not s:
            g = self.gpu()
            base = ("O LibreHardwareMonitor não está aberto (ou o Remote Web Server está desligado), então não leio "
                    "temperaturas da CPU, ventoinhas nem voltagens.")
            if g:
                base += (f" GPU {g['nome']}: {g['temp']:.0f} graus, {g['uso']:.0f}% de uso, "
                         f"{g['watts'] or 0:.0f} W, ventoinha {g['fan'] or 0:.0f}%.")
            return base
        partes = []
        nomes = {"cpu": "processador", "gpu": "placa de vídeo", "disco": "disco", "placa-mae": "placa-mãe",
                 "memoria": "memória", "bateria": "bateria", "outro": "outro"}
        for cat in ("cpu", "gpu", "disco", "placa-mae"):
            temps = [x for x in s if x["cat"] == cat and x["tipo"] == "Temperature"]
            if temps:
                quente = max(temps, key=lambda x: x["valor"])
                partes.append(f"{nomes[cat]}: {quente['valor']:.0f} graus ({quente['nome']})")
        w_cpu = self._pegar(s, "cpu", "Power", ("Package",))
        if w_cpu:
            partes.append(f"processador consumindo {w_cpu:.0f} W")
        clocks = [x["valor"] for x in s if x["cat"] == "cpu" and x["tipo"] == "Clock" and "core" in x["nome"].lower()]
        if clocks:
            partes.append(f"núcleos entre {min(clocks):.0f} e {max(clocks):.0f} MHz")
        fans = [f"{x['nome']} {x['valor']:.0f} rpm" for x in s if x["tipo"] == "Fan" and x["valor"] > 0]
        partes.append("ventoinhas: " + (", ".join(fans[:4]) if fans else "paradas ou sem leitura"))
        volts = [f"{x['nome']} {x['valor']:.2f} V" for x in s if x["tipo"] == "Voltage"][:3]
        if volts:
            partes.append("voltagens: " + ", ".join(volts))
        return "Sensores: " + "; ".join(partes) + "."
