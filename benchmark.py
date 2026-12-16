"""Benchmark de CPU e GPU com pontuação (1000 = PC de referência; o dobro de desempenho = 2000).

Roda num processo separado (`python -c "import benchmark; benchmark.principal('cpu')"`), como o gerador: o jarvis.py
não trava nem importa o torch, e o processo some no fim. Cada linha do stdout é um JSON: {"etapa": ...} durante o
teste e {"fim": {...}} com os resultados. O histórico fica em benchmark.json (local, fora do Git).

CPU: SHA-256 e zlib liberam o GIL, então threads usam todos os núcleos sem multiprocessing (que o antivírus vigia);
       um núcleo e todos os núcleos, mais multiplicação de matrizes (NumPy) e velocidade da memória.
GPU: torch na placa NVIDIA (requirements-gerador.txt): matrizes em FP32 e FP16 e velocidade da VRAM.
"""
import hashlib, json, math, os, subprocess, sys, threading, time, zlib
from datetime import datetime
from pathlib import Path

PASTA = Path(__file__).resolve().parent
HISTORICO = PASTA / "benchmark.json"
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# valores do "PC de referência" (pontuação 1000 em cada teste): números redondos, de um PC intermediário
# não mude depois de publicado: as notas antigas do histórico deixariam de ser comparáveis
REFERENCIA = {"sha_1": 1500, "zlib_1": 100, "sha_n": 12000, "zlib_n": 700, "matriz": 400, "memoria": 25,
              "fp32": 8, "fp16": 30, "vram": 250}
UNIDADES = {"sha_1": "MB/s", "zlib_1": "MB/s", "sha_n": "MB/s", "zlib_n": "MB/s", "matriz": "GFLOPS",
            "memoria": "GB/s", "fp32": "TFLOPS", "fp16": "TFLOPS", "vram": "GB/s"}
NOMES = {"sha_1": "SHA-256, 1 núcleo", "zlib_1": "Compressão, 1 núcleo", "sha_n": "SHA-256, todos os núcleos",
         "zlib_n": "Compressão, todos os núcleos", "matriz": "Matrizes (NumPy)", "memoria": "Velocidade da RAM",
         "fp32": "Matrizes FP32 na GPU", "fp16": "Matrizes FP16 na GPU", "vram": "Velocidade da VRAM"}
GRUPOS = {"cpu_1": ("sha_1", "zlib_1"), "cpu_n": ("sha_n", "zlib_n", "matriz", "memoria"), "gpu": ("fp32", "fp16", "vram")}
_trava = threading.Lock()


def pontos(chaves, medidas):
    """Média geométrica das razões contra a referência, x1000 (um teste muito alto não domina a nota)."""
    r = [medidas[k] / REFERENCIA[k] for k in chaves if medidas.get(k)]
    return round(1000 * math.exp(sum(map(math.log, r)) / len(r))) if r else None


# ======================= processo do benchmark =======================
def _por_tempo(funcao, segundos, threads=1):
    """Roda funcao() (que devolve bytes processados) em N threads por X segundos; devolve MB/s."""
    fim, total, trava = time.perf_counter() + segundos, [0], threading.Lock()

    def laco():
        feito = 0
        while time.perf_counter() < fim:
            feito += funcao()
        with trava:
            total[0] += feito
    ts = [threading.Thread(target=laco) for _ in range(threads)]
    t0 = time.perf_counter()
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return total[0] / (time.perf_counter() - t0) / 1e6


def _cpu(etapa):
    import numpy as np
    n = os.cpu_count() or 1
    bloco = os.urandom(1 << 22)  # 4 MB aleatórios para o hash
    texto = (b"Jarvis benchmark " * 4096 + os.urandom(1 << 14)) * 8  # comprimível, como arquivos reais
    sha = lambda: (hashlib.sha256(bloco).digest(), len(bloco))[1]
    comp = lambda: (zlib.compress(texto, 6), len(texto))[1]
    m = {}
    etapa("SHA-256 em 1 núcleo"); m["sha_1"] = _por_tempo(sha, 4)
    etapa("Compressão em 1 núcleo"); m["zlib_1"] = _por_tempo(comp, 4)
    etapa(f"SHA-256 em {n} threads"); m["sha_n"] = _por_tempo(sha, 5, n)
    etapa(f"Compressão em {n} threads"); m["zlib_n"] = _por_tempo(comp, 5, n)
    etapa("Multiplicação de matrizes")
    from threadpoolctl import threadpool_limits
    a = np.random.rand(2048, 2048).astype(np.float32)
    with threadpool_limits(limits=n, user_api="blas"):  # o jarvis.py limita o OpenBLAS a 1 thread para poupar RAM
        a @ a  # aquece
        t0, voltas = time.perf_counter(), 0
        while time.perf_counter() - t0 < 4:
            a @ a
            voltas += 1
        m["matriz"] = voltas * 2 * 2048 ** 3 / (time.perf_counter() - t0) / 1e9
    etapa("Velocidade da memória RAM")
    x = np.ones(1 << 26, dtype=np.float32)  # 256 MB
    y = np.empty_like(x)
    t0, voltas = time.perf_counter(), 0
    while time.perf_counter() - t0 < 3:
        np.copyto(y, x)
        voltas += 1
    m["memoria"] = voltas * 2 * x.nbytes / (time.perf_counter() - t0) / 1e9  # lê e escreve
    return m


def _gpu(etapa):
    try:
        import torch
    except ImportError:
        return {"erro": "o teste da GPU precisa do PyTorch (requirements-gerador.txt)"}
    if not torch.cuda.is_available():
        return {"erro": "a placa de vídeo NVIDIA está desligada ou indisponível"}
    m = {"placa": torch.cuda.get_device_name(0)}
    for nome, tipo, lado in (("fp32", torch.float32, 4096), ("fp16", torch.float16, 8192)):
        etapa(f"Matrizes {nome.upper()} na GPU")
        a = torch.randn(lado, lado, device="cuda", dtype=tipo)
        a @ a
        torch.cuda.synchronize()
        t0, voltas = time.perf_counter(), 0
        while time.perf_counter() - t0 < 4:
            a @ a
            voltas += 1
            if voltas % 10 == 0:
                torch.cuda.synchronize()
        torch.cuda.synchronize()
        m[nome] = voltas * 2 * lado ** 3 / (time.perf_counter() - t0) / 1e12
        del a
    etapa("Velocidade da VRAM")
    x = torch.empty(1 << 28, dtype=torch.uint8, device="cuda")  # 256 MB
    y = torch.empty_like(x)
    torch.cuda.synchronize()
    t0, voltas = time.perf_counter(), 0
    while time.perf_counter() - t0 < 3:
        y.copy_(x)
        voltas += 1
    torch.cuda.synchronize()
    m["vram"] = voltas * 2 * x.numel() / (time.perf_counter() - t0) / 1e9
    return m


def principal(tipo="completo"):
    canal = sys.stdout
    etapa = lambda t: (canal.write(json.dumps({"etapa": t}) + "\n"), canal.flush())
    sys.stdout = sys.stderr
    m = {}
    try:
        if tipo in ("cpu", "completo"):
            m.update(_cpu(etapa))
        if tipo in ("gpu", "completo"):
            g = _gpu(etapa)
            m.update(g if "erro" not in g else {"erro_gpu": g["erro"]})
    except Exception as e:
        m["erro"] = str(e)[:200]
    canal.write(json.dumps({"fim": m}) + "\n")
    canal.flush()


# ======================= lado do Jarvis =======================
def rodar(tipo="completo", progresso=None):
    """Bloqueia até terminar (chame numa thread). Devolve o resultado com as pontuações, já salvo no histórico."""
    if not _trava.acquire(blocking=False):
        return {"erro": "já há um benchmark rodando"}
    try:
        proc = subprocess.Popen([sys.executable, "-c", f"import benchmark; benchmark.principal({tipo!r})"],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                cwd=PASTA, creationflags=SEM_JANELA)
        fim = {"erro": "o benchmark fechou sem terminar"}
        for linha in proc.stdout:
            try:
                d = json.loads(linha)
            except ValueError:
                continue
            if "etapa" in d and progresso:
                progresso(d["etapa"])
            if "fim" in d:
                fim = d["fim"]
        proc.wait()
    finally:
        _trava.release()
    if "erro" in fim:
        return fim
    r = {"data": datetime.now().strftime("%d/%m/%Y %H:%M"), "tipo": tipo, "medidas": fim,
         **{g: pontos(chaves, fim) for g, chaves in GRUPOS.items()}}
    notas = [r[g] for g in GRUPOS if r[g]]
    r["total"] = round(math.exp(sum(map(math.log, notas)) / len(notas))) if notas else None
    hist = historico()
    hist.append(r)
    HISTORICO.write_text(json.dumps(hist[-30:], ensure_ascii=False, indent=1), encoding="utf-8")
    return r


def historico():
    try:
        return json.loads(HISTORICO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def resumo(r):
    """Frase para a voz."""
    if "erro" in r:
        return f"O benchmark falhou: {r['erro']}."
    partes = []
    if r.get("cpu_1"):
        partes.append(f"processador {r['cpu_1']} pontos em um núcleo e {r['cpu_n']} em todos")
    if r.get("gpu"):
        partes.append(f"placa de vídeo {r['gpu']} pontos")
    elif r["medidas"].get("erro_gpu"):
        partes.append(f"a placa de vídeo ficou de fora ({r['medidas']['erro_gpu']})")
    return f"Benchmark concluído: {', '.join(partes)}. Nota geral {r['total']}, onde mil é um PC intermediário."
