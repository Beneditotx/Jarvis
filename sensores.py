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
         "voltages": "Voltage", "controls": "Control", "data": "Data", "throughput": "Throughput",
         "levels": "Level", "timings": "Timing", "factors": "Factor", "currents": "Current", "capacities": "Energy"}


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


# uma chamada só ao PowerShell para todas as classes do Windows; datas em UTC (o Windows as grava à meia-noite UTC)
_FICHA_PS = r"""[Console]::OutputEncoding=[Text.Encoding]::UTF8
$d = { param($x) if ($x) { $x.ToUniversalTime().ToString('dd/MM/yyyy') } }
@{
 cpu = Get-CimInstance Win32_Processor | Select -First 1 Name,NumberOfCores,NumberOfLogicalProcessors,MaxClockSpeed,L2CacheSize,L3CacheSize,SocketDesignation,Caption
 cache = @(Get-CimInstance Win32_CacheMemory | Select Purpose,MaxCacheSize)
 mem = @(Get-CimInstance Win32_PhysicalMemory | Select Capacity,Speed,ConfiguredClockSpeed,SMBIOSMemoryType,PartNumber,DeviceLocator)
 placa = Get-CimInstance Win32_BaseBoard | Select -First 1 Manufacturer,Product
 bios = Get-CimInstance Win32_BIOS | Select -First 1 SMBIOSBIOSVersion,@{n='Data';e={& $d $_.ReleaseDate}}
 gpus = @(Get-CimInstance Win32_VideoController | Select Name,DriverVersion,@{n='Data';e={& $d $_.DriverDate}},AdapterRAM,VideoProcessor,CurrentHorizontalResolution,CurrentVerticalResolution,CurrentRefreshRate)
} | ConvertTo-Json -Depth 3 -Compress"""
_TIPOS_RAM = {20: "DDR", 21: "DDR2", 24: "DDR3", 26: "DDR4", 29: "LPDDR3", 30: "LPDDR4", 34: "DDR5", 35: "LPDDR5"}
# IsProcessorFeaturePresent: o próprio Windows diz quais instruções a CPU tem, sem driver nem admin
_INSTRUCOES = [("SSE3", 13), ("SSSE3", 36), ("SSE4.1", 37), ("SSE4.2", 38), ("AVX", 39), ("AVX2", 40),
               ("AVX-512", 41), ("NX", 12)]


def _tipos_de_nucleo():
    """{"p": [núcleos, threads], "e": [...]} pelo EfficiencyClass que o Windows dá a cada núcleo físico
    (classe mais alta = P-core). None se a CPU não for híbrida ou o Windows não informar."""
    import ctypes
    k32, tam = ctypes.windll.kernel32, ctypes.c_ulong(0)
    k32.GetLogicalProcessorInformationEx(0, None, ctypes.byref(tam))  # 0 = RelationProcessorCore
    buf = ctypes.create_string_buffer(tam.value)
    if not tam.value or not k32.GetLogicalProcessorInformationEx(0, buf, ctypes.byref(tam)):
        return None
    nucleos, i = [], 0
    while i < tam.value:  # registros de tamanho variável: Relationship, Size, Flags, EfficiencyClass, ..., GroupMask
        tamanho, classe = int.from_bytes(buf.raw[i + 4:i + 8], "little"), buf.raw[i + 9]
        grupos = int.from_bytes(buf.raw[i + 30:i + 32], "little")
        threads = sum(bin(int.from_bytes(buf.raw[i + 32 + 16 * g:i + 40 + 16 * g], "little")).count("1")
                      for g in range(grupos))
        nucleos.append((classe, threads))
        i += tamanho
    classes = {c for c, _ in nucleos}
    if len(classes) < 2:
        return None
    conta = lambda sel: [sum(1 for c, _ in nucleos if sel(c)), sum(t for c, t in nucleos if sel(c))]
    return {"p": conta(lambda c: c == max(classes)), "e": conta(lambda c: c != max(classes))}


def _montar_ficha(w):
    import ctypes
    c, mem, gpus = w.get("cpu") or {}, w.get("mem") or [], w.get("gpus") or []
    l1 = sum(x.get("MaxCacheSize") or 0 for x in w.get("cache") or [] if "L1" in str(x.get("Purpose")))
    fam = re.search(r"Family (\d+) Model (\d+) Stepping (\d+)", c.get("Caption") or "")
    tem = ctypes.windll.kernel32.IsProcessorFeaturePresent
    canais = {m.group() for x in mem if (m := re.search(r"Controller\d+-Channel\w+", x.get("DeviceLocator") or ""))}
    tipo = next((x.get("SMBIOSMemoryType") for x in mem), None)
    total = sum(x.get("Capacity") or 0 for x in mem)
    placa, bios = w.get("placa") or {}, w.get("bios") or {}
    return {
        "cpu": {"nome": re.sub(r"\s+", " ", (c.get("Name") or "?").replace("(R)", "").replace("(TM)", "")).strip(),
                "nucleos": c.get("NumberOfCores"), "threads": c.get("NumberOfLogicalProcessors"),
                "tipos": _tipos_de_nucleo(),
                "base_mhz": c.get("MaxClockSpeed") or 0, "soquete": c.get("SocketDesignation"),
                "familia": f"{fam[1]} · modelo {fam[2]} · stepping {fam[3]}" if fam else c.get("Caption"),
                "l1_kb": l1, "l2_kb": c.get("L2CacheSize") or 0, "l3_kb": c.get("L3CacheSize") or 0,
                "instrucoes": [n for n, pf in _INSTRUCOES if tem(pf)]},
        "memoria": {"total_gb": total / GB, "tipo": _TIPOS_RAM.get(tipo), "modulos": len(mem),
                    "por_modulo": [round((x.get("Capacity") or 0) / GB) for x in mem],
                    "mhz": next((x.get("ConfiguredClockSpeed") or x.get("Speed") for x in mem), None),
                    "canais": len(canais) or None, "peca": next((x.get("PartNumber") or "" for x in mem), "").strip()},
        "placa": {"fabricante": placa.get("Manufacturer"), "modelo": placa.get("Product"),
                  "bios": bios.get("SMBIOSBIOSVersion"), "bios_data": bios.get("Data")},
        "gpus": [{"nome": g.get("Name") or "?", "chip": g.get("VideoProcessor"), "driver": g.get("DriverVersion"),
                  "driver_data": g.get("Data"),
                  "vram_gb": (g.get("AdapterRAM") or 0) / GB or None,  # 32 bits: até 4 GB; a NVIDIA corrige pelo nvidia-smi
                  "tela": (f"{g['CurrentHorizontalResolution']}x{g['CurrentVerticalResolution']} "
                           f"@ {g.get('CurrentRefreshRate')} Hz") if g.get("CurrentHorizontalResolution") else None}
                 for g in gpus],
    }


class Sensores:
    def __init__(self, cfg):
        self.url = cfg.get("lhm_url", "http://localhost:8085/data.json")
        self.trava = threading.Lock()
        self._lhm, self._lhm_t, self._lhm_falhou = [], 0.0, 0.0
        self._gpu, self._gpu_t, self._gpu_falhou = None, 0.0, 0.0
        self._io = self._ficha = None
        self.smi = shutil.which("nvidia-smi") or r"C:\Windows\System32\nvidia-smi.exe"
        psutil.cpu_percent(None)
        self.ram_mhz = None  # velocidade da RAM (MT/s): não muda, lida uma vez em segundo plano
        threading.Thread(target=self._ler_ram_mhz, daemon=True).start()

    def _ler_ram_mhz(self):
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-Command",
                                "(Get-CimInstance Win32_PhysicalMemory | Select -First 1).ConfiguredClockSpeed"],
                               capture_output=True, text=True, timeout=30, creationflags=SEM_JANELA)
            self.ram_mhz = _numero(r.stdout)
        except Exception:
            pass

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
        campos = "name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw,clocks.gr,fan.speed,clocks.mem"
        try:
            r = subprocess.run([self.smi, f"--query-gpu={campos}", "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=4, creationflags=SEM_JANELA)
            v = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
            dado = {"nome": v[0].replace("NVIDIA GeForce ", ""), "uso": _numero(v[1]), "vram": _numero(v[2]) / 1024,
                    "vram_total": _numero(v[3]) / 1024, "temp": _numero(v[4]), "watts": _numero(v[5]),
                    "mhz": _numero(v[6]), "fan": _numero(v[7]), "mem_mhz": _numero(v[8])}
        except Exception:
            with self.trava:
                self._gpu, self._gpu_falhou = None, agora
            return None
        with self.trava:
            self._gpu, self._gpu_t = dado, agora
        return dado

    # ---------- ficha técnica (estilo CPU-Z / GPU-Z) ----------
    def ficha(self):
        """Peças do PC: CPU, memória, placa-mãe e placas de vídeo. O que vem do Windows é lido uma vez;
        a NVIDIA é consultada a cada chamada, porque a placa liga e desliga (e o nvidia-smi a acorda)."""
        if self._ficha is None:
            try:
                r = subprocess.run(["powershell", "-NoProfile", "-Command", _FICHA_PS], capture_output=True,
                                   timeout=40, creationflags=SEM_JANELA)
                self._ficha = _montar_ficha(json.loads(r.stdout.decode("utf-8", "replace")))
            except Exception as e:
                return {"erro": f"não consegui ler o hardware ({e})"}
        f = json.loads(json.dumps(self._ficha))  # cópia: a parte da NVIDIA muda a cada chamada
        nv = self._nvidia_ficha()
        for g in f["gpus"]:
            if "nvidia" in g["nome"].lower():
                g["ligada"] = nv is not None
                if nv:
                    g.update(nv)
        return f

    def _nvidia_ficha(self):
        campos = ("driver_version,vbios_version,memory.total,clocks.max.gr,clocks.max.mem,clocks.gr,clocks.mem,"
                  "pcie.link.gen.current,pcie.link.gen.max,pcie.link.width.current,pcie.link.width.max,"
                  "power.limit,pstate,temperature.gpu,utilization.gpu")
        try:
            r = subprocess.run([self.smi, f"--query-gpu={campos}", "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=5, creationflags=SEM_JANELA)
            v = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
            n = [_numero(x) if "N/A" not in x else None for x in v]
            return {"driver": v[0], "bios": v[1], "vram_gb": n[2] / 1024 if n[2] else None,
                    "mhz_max": n[3], "mem_mhz_max": n[4], "mhz": n[5], "mem_mhz": n[6],
                    "pcie": f"PCIe {v[7]}.0 x{v[9]} (máx. {v[8]}.0 x{v[10]})" if None not in n[7:11] else None,
                    "watts_max": n[11], "pstate": v[12] if v[12].startswith("P") else None,
                    "temp": n[13], "uso": n[14]}
        except Exception:
            return None

    def resumo_ficha(self):
        f = self.ficha()
        if "erro" in f:
            return f["erro"]
        c, m, p = f["cpu"], f["memoria"], f["placa"]
        t = c.get("tipos")
        hibrido = (f" ({t['p'][0]} P-cores de desempenho com {t['p'][1]} threads e {t['e'][0]} E-cores de "
                   f"eficiência com {t['e'][1]} threads)") if t else ""
        partes = [f"processador {c['nome']}, {c['nucleos']} núcleos e {c['threads']} threads{hibrido}, base de "
                  f"{c['base_mhz'] / 1000:.1f} GHz, cache L2 de {c['l2_kb'] // 1024} MB e L3 de {c['l3_kb'] // 1024} MB, "
                  f"instruções {', '.join(c['instrucoes'])}"]
        if m["total_gb"]:
            partes.append(f"memória {m['total_gb']:.0f} GB {m['tipo'] or ''} a {m['mhz'] or '?'} MT/s em "
                          f"{m['modulos']} módulos, {m['canais']} canais")
        partes.append(f"placa-mãe {p['fabricante']} {p['modelo']}, BIOS {p['bios']} de {p['bios_data']}")
        for g in f["gpus"]:
            t = f"placa de vídeo {g['nome']}"
            if g.get("ligada") is False:
                t += " (desligada agora, sem detalhes)"
            elif g.get("mhz_max"):
                t += f" com {g['vram_gb']:.0f} GB, driver {g['driver']}, até {g['mhz_max']:.0f} MHz"
            else:
                t += f", driver {g['driver']}"
            partes.append(t)
        return "; ".join(partes) + "."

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
        # clock real por núcleo vem do LHM (o psutil no Windows trava no clock base); núcleo mais rápido de cada tipo
        nucleos = [x for x in s if x["cat"] == "cpu" and x["tipo"] == "Clock" and "core" in x["nome"].lower()]
        mais_rapido = lambda pre: max((x["valor"] for x in nucleos if x["nome"].lower().startswith(pre)), default=None)
        return {
            "cpu": psutil.cpu_percent(None),
            "mhz": max((x["valor"] for x in nucleos), default=None) or (freq.current if freq else None),
            "mhz_p": mais_rapido("p-core"), "mhz_e": mais_rapido("e-core"),
            "cpu_temp": self._pegar(s, "cpu", "Temperature", ("Package", "Tctl", "Core Average", "Core Max")),
            "cpu_watts": self._pegar(s, "cpu", "Power", ("Package",)),
            "ram_mhz": self.ram_mhz, "ram": (v.total - v.available) / GB, "ram_total": v.total / GB, "ram_pct": v.percent,
            "gpu": g, "gpu_temp_lhm": self._pegar(s, "gpu", "Temperature", ("Core", "GPU")),
            "fans": [x["valor"] for x in s if x["tipo"] == "Fan" and x["valor"] > 0],
            "disco_temp": self._pegar(s, "disco", "Temperature"),
            "bateria": (bat.percent, bat.power_plugged) if bat else None,
            "lhm": bool(s), **taxas,
        }

    # ---------- janela de sensores (estilo HWiNFO) ----------
    def todos(self):
        """Todos os sensores agrupados por peça: [[peça, [[tipo, nome, valor], ...]], ...]. O LibreHardwareMonitor
        traz quase tudo; o que o Windows e o nvidia-smi sabem entra junto (e é o que sobra com o LHM fechado)."""
        grupos = {}
        for s in self.lhm():
            peca = s["hw"].replace("\x00", "").strip() or "Memória"
            grupos.setdefault(peca, []).append([s["tipo"], s["nome"], s["valor"]])
        win = [["Load", f"Núcleo {i}", v] for i, v in enumerate(psutil.cpu_percent(None, percpu=True))]
        v, sw = psutil.virtual_memory(), psutil.swap_memory()
        win += [["Data", "RAM em uso", (v.total - v.available) / GB], ["Data", "RAM total", v.total / GB],
                ["Load", "RAM", v.percent], ["Load", "Memória virtual", sw.percent]]
        for d in psutil.disk_partitions(all=False):
            try:
                u = psutil.disk_usage(d.mountpoint)
                win += [["Load", f"Disco {d.device.rstrip(chr(92))} usado", u.percent],
                        ["Data", f"Disco {d.device.rstrip(chr(92))} livre", u.free / GB]]
            except OSError:
                pass
        l = self.leitura()
        win += [["Throughput", "Disco: leitura", l["disco_l"]], ["Throughput", "Disco: escrita", l["disco_e"]],
                ["Throughput", "Rede: download", l["rede_d"]], ["Throughput", "Rede: upload", l["rede_u"]]]
        if l["bateria"]:
            win.append(["Level", "Bateria" + (" (na tomada)" if l["bateria"][1] else ""), l["bateria"][0]])
        grupos["Windows"] = win
        g = self.gpu()
        if g:
            grupos[f"NVIDIA (nvidia-smi)"] = [["Temperature", "GPU", g["temp"]], ["Load", "GPU", g["uso"]],
                                             ["Clock", "Núcleo", g["mhz"]], ["Clock", "Memória", g["mem_mhz"]],
                                             ["Power", "Consumo", g["watts"]], ["Control", "Ventoinha", g["fan"]],
                                             ["SmallData", "VRAM em uso", g["vram"] * 1024],
                                             ["SmallData", "VRAM total", g["vram_total"] * 1024]]
        return {"lhm": bool(self._lhm), "grupos": [[k, [x for x in v if x[2] is not None]] for k, v in grupos.items()]}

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
