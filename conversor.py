"""Conversão de arquivos: imagens (Pillow), áudio e vídeo (ffmpeg), documentos do Office (Word/Excel/PowerPoint)
e qualquer arquivo para Markdown (.md): markitdown, PDF e imagens com OCR (pymupdf4llm), áudio e vídeo transcritos (Whisper).
Só oferece o que este PC consegue fazer; o arquivo novo fica ao lado do original e nunca substitui nada."""
import importlib.util, os, shutil, subprocess, tempfile, threading
from pathlib import Path

SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
IMAGENS = {"png", "jpg", "jpeg", "bmp", "gif", "tiff", "tif", "webp", "ico"}
IMAGEM_SAI = ["png", "jpg", "webp", "bmp", "gif", "tiff", "ico", "pdf"]
AUDIOS = {"mp3", "wav", "ogg", "flac", "m4a", "aac", "wma", "opus", "aiff"}
AUDIO_SAI = ["mp3", "wav", "ogg", "flac", "m4a", "opus"]
VIDEOS = {"mp4", "mkv", "avi", "mov", "webm", "wmv", "flv", "m4v", "mpeg", "mpg", "3gp"}
VIDEO_SAI = ["mp4", "mkv", "avi", "mov", "webm", "gif", "mp3", "wav"]  # mp3/wav: só o som do vídeo
# Office: formato de saída -> número do SaveAs (Word: WdSaveFormat; Excel: XlFileFormat; PowerPoint: PpSaveAsFileType)
WORD = {"entra": {"docx", "doc", "rtf", "odt", "txt", "htm", "html", "pdf", "xml", "dotx"},
        "sai": {"pdf": 17, "docx": 16, "doc": 0, "rtf": 6, "odt": 23, "txt": 2, "html": 10, "xps": 18}}
EXCEL = {"entra": {"xlsx", "xls", "xlsm", "csv", "ods", "tsv"},
         "sai": {"pdf": -1, "xlsx": 51, "xls": 56, "csv": 62, "ods": 60, "html": 44, "txt": 42}}
POWERPOINT = {"entra": {"pptx", "ppt", "odp", "pps", "ppsx"},
              "sai": {"pdf": 32, "pptx": 24, "ppt": 1, "odp": 35, "png": 18, "jpg": 17}}
OFFICE = {"Word.Application": WORD, "Excel.Application": EXCEL, "PowerPoint.Application": POWERPOINT}
# o markitdown lê estes direto; os outros do Office (.doc, .rtf, .odt, .ppt...) viram PDF pelo Office antes do .md
MARKITDOWN_LE = {"docx", "xlsx", "xls", "pptx", "csv", "tsv", "html", "htm", "txt", "xml", "json"}


def _tem_office(progid):
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, progid + "\\CLSID"))
        return True
    except OSError:
        return False


def _ffmpeg():
    return shutil.which("ffmpeg")


def _tem_md():
    return all(importlib.util.find_spec(m) for m in ("markitdown", "pymupdf4llm"))


def formatos(origem):
    """Formatos para os quais este arquivo pode ser convertido, neste PC."""
    ext = Path(origem).suffix.lower().lstrip(".")
    if ext in IMAGENS:
        saida = IMAGEM_SAI
    elif ext in AUDIOS and _ffmpeg():
        saida = AUDIO_SAI
    elif ext in VIDEOS and _ffmpeg():
        saida = VIDEO_SAI
    else:
        saida = next((list(t["sai"]) for p, t in OFFICE.items() if ext in t["entra"] and _tem_office(p)), [])
    if _tem_md():  # qualquer arquivo pode virar .md; se não houver texto nele, a conversão explica
        saida = saida + ["md"]
    return [f for f in saida if f != ext and not (ext in ("jpg", "jpeg") and f == "jpg")]


def tabela():
    """O que este PC converte, para mostrar na aba e no README: [(grupo, entradas, saídas)]."""
    linhas = [("Imagens", sorted(IMAGENS), IMAGEM_SAI)]
    if _ffmpeg():
        linhas += [("Áudio", sorted(AUDIOS), AUDIO_SAI), ("Vídeo", sorted(VIDEOS), VIDEO_SAI)]
    if _tem_md():
        linhas.append(("Markdown", ["qualquer arquivo"], ["md"]))
    for progid, nome in (("Word.Application", "Documentos (Word)"), ("Excel.Application", "Planilhas (Excel)"),
                         ("PowerPoint.Application", "Apresentações (PowerPoint)")):
        if _tem_office(progid):
            linhas.append((nome, sorted(OFFICE[progid]["entra"]), list(OFFICE[progid]["sai"])))
    return linhas


def _destino(origem, formato):
    """Arquivo novo ao lado do original, sem nunca sobrescrever: foto.png, foto (1).png..."""
    base, n = origem.with_suffix(f".{formato}"), 1
    while base.exists():
        base = origem.with_name(f"{origem.stem} ({n}).{formato}")
        n += 1
    return base


def converter(origem, formato, progresso=None):
    """Converte e devolve o caminho do arquivo novo; levanta ValueError com a explicação se não der.
    progresso(fração de 0 a 1) é chamado quando dá para medir (áudio, vídeo, PDF e transcrição)."""
    progresso = progresso or (lambda f: None)
    origem, formato = Path(origem), formato.lower().lstrip(".")
    if not origem.is_file():
        raise ValueError(f"o arquivo {origem.name} não existe")
    if formato not in formatos(origem):
        raise ValueError(f"não sei converter {origem.suffix or 'esse arquivo'} para {formato} neste PC")
    destino = _destino(origem, formato)
    ext = origem.suffix.lower().lstrip(".")
    if formato == "md":
        _markdown(origem, destino, ext, progresso)
    elif ext in IMAGENS:
        _imagem(origem, destino, formato)
    elif ext in AUDIOS or ext in VIDEOS:
        _midia(origem, destino, formato, ext in VIDEOS, progresso)
    else:
        _office(origem, destino, formato)
    if not destino.exists():
        raise ValueError("a conversão terminou sem gerar o arquivo")
    return destino


def _imagem(origem, destino, formato):
    from PIL import Image
    with Image.open(origem) as im:
        im.load()
        if formato in ("jpg", "pdf", "bmp") and im.mode not in ("RGB", "L"):  # sem transparência: fundo branco
            fundo = Image.new("RGB", im.size, "white")
            fundo.paste(im.convert("RGBA"), mask=im.convert("RGBA").split()[3])
            im = fundo
        elif formato == "ico":
            im = im.convert("RGBA")
            im.thumbnail((256, 256))
        im.save(destino, {"jpg": "JPEG", "tif": "TIFF"}.get(formato, formato.upper()),
                **({"quality": 92} if formato in ("jpg", "webp") else {}))


def _markdown(origem, destino, ext, progresso):
    if ext in AUDIOS or ext in VIDEOS:
        texto = _transcricao(origem, progresso)
    elif ext == "pdf":
        texto = _pdf_md(origem, progresso)
    elif ext in IMAGENS:
        texto = _via_pdf(origem, lambda pdf: _imagem(origem, pdf, "pdf"))  # foto de documento: OCR
    elif ext not in MARKITDOWN_LE and "pdf" in formatos(origem):
        texto = _via_pdf(origem, lambda pdf: _office(origem, pdf, "pdf"))
    else:
        from markitdown import MarkItDown
        try:
            texto = MarkItDown().convert(str(origem)).text_content
        except Exception as e:
            raise ValueError(f"não consegui tirar texto de {origem.name} ({type(e).__name__})")
    if not (texto or "").strip():
        raise ValueError(f"não achei texto em {origem.name}")
    destino.write_text(texto, encoding="utf-8")


def _pdf_md(pdf, progresso):
    """PDF para Markdown em ~8 blocos de páginas, para medir o progresso (PDF escaneado passa pelo OCR).
    Cada chamada tem um custo fixo: página a página dobrava o tempo de um PDF de texto."""
    import pymupdf, pymupdf4llm
    with pymupdf.open(str(pdf)) as doc:
        n = doc.page_count
        passo, partes = max(1, -(-n // 8)), []
        for i in range(0, n, passo):
            partes.append(pymupdf4llm.to_markdown(doc, pages=list(range(i, min(n, i + passo)))).strip())
            progresso(min(n, i + passo) / n)
    return "\n\n".join(p for p in partes if p)


def _via_pdf(origem, gerar_pdf):
    import pymupdf4llm
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
        pdf = Path(pasta) / (origem.stem + ".pdf")
        gerar_pdf(pdf)
        return pymupdf4llm.to_markdown(str(pdf))


def _duracao(origem):
    """Duração em segundos (ffprobe); 0 se não souber."""
    sonda = shutil.which("ffprobe")
    if not sonda:
        return 0.0
    r = subprocess.run([sonda, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(origem)],
                       capture_output=True, text=True, timeout=30, creationflags=SEM_JANELA)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _transcricao(origem, progresso):
    """Áudio ou vídeo vira texto com o mesmo Whisper do Jarvis (modelo próprio, solto ao terminar):
    um parágrafo por trecho de fala, no idioma que o Whisper detectar."""
    import json
    import numpy as np
    from faster_whisper import WhisperModel
    from voz import Ouvido, _dlls_nvidia
    try:
        cfg = json.loads((Path(__file__).resolve().parent / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cfg = {}
    _dlls_nvidia()
    nome = cfg.get("modelo_fala", "large-v3-turbo")
    modelo = None
    if cfg.get("usar_gpu_na_fala", "auto") and Ouvido._placa_ligada():
        try:
            modelo = WhisperModel(nome, device="cuda", compute_type="float16")
        except Exception:
            modelo = None
    if modelo is None:
        modelo = WhisperModel(nome, device="cpu", compute_type="int8", cpu_threads=cfg.get("threads_da_fala", 6))
    if not _ffmpeg():
        raise ValueError("preciso do ffmpeg para ler áudio e vídeo")
    # o ffmpeg entrega o som já em 16 kHz mono (o leitor embutido do faster-whisper não abre arquivos com este PyAV)
    r = subprocess.run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-i", str(origem), "-vn", "-ac", "1",
                        "-ar", "16000", "-f", "s16le", "-"], capture_output=True, timeout=3600, creationflags=SEM_JANELA)
    if r.returncode or not r.stdout:
        raise ValueError(f"não achei som em {origem.name}")
    try:
        som = np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768
        segmentos, info = modelo.transcribe(som, vad_filter=True, condition_on_previous_text=False)
        textos = []
        for t in segmentos:  # o Whisper entrega trecho a trecho: o fim do trecho mostra quanto já ouviu
            if t.no_speech_prob < 0.6 and t.text.strip():
                textos.append(t.text.strip())
            progresso(min(1.0, t.end / (info.duration or 1)))
        return "\n\n".join(textos)
    except Exception as e:
        raise ValueError(f"não consegui ouvir o áudio de {origem.name} ({type(e).__name__})")


def _midia(origem, destino, formato, video, progresso):
    cmd = [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-n", "-i", str(origem)]
    if formato == "gif":  # gif leve: 12 quadros/s e no máximo 640 px de largura
        cmd += ["-vf", "fps=12,scale='min(640,iw)':-2:flags=lanczos", "-loop", "0"]
    elif video and formato in AUDIO_SAI:
        cmd += ["-vn"]
    elif formato == "webm":
        cmd += ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "32", "-c:a", "libopus"]
    elif formato in ("mp4", "mov", "mkv") and video:
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac"]
    total = _duracao(origem)
    with tempfile.TemporaryFile() as erros:  # stderr num arquivo: o stdout é lido linha a linha sem travar
        p = subprocess.Popen(cmd + ["-progress", "pipe:1", "-nostats", str(destino)], stdout=subprocess.PIPE,
                             stderr=erros, text=True, creationflags=SEM_JANELA)
        limite = threading.Timer(3600, p.kill)  # mesmo limite de antes: 1 hora
        limite.start()
        for linha in p.stdout:  # out_time_us=<microssegundos já convertidos>
            if total and linha.startswith("out_time_us=") and linha[12:].strip().isdigit():
                progresso(min(1.0, int(linha[12:]) / 1e6 / total))
        p.wait()
        limite.cancel()
        erros.seek(0)
        stderr = erros.read().decode("utf-8", "replace")
    if p.returncode:
        destino.unlink(missing_ok=True)
        raise ValueError("o ffmpeg falhou: " + (stderr.strip().splitlines() or ["sem detalhes"])[-1][:200])


# Os caminhos vão por variáveis de ambiente, nunca dentro do script (um nome de arquivo com aspas viraria comando).
# Macros desligadas à força (AutomationSecurity = 3). O Office só é fechado se não houver outro documento aberto,
# para nunca derrubar um trabalho do usuário.
_PS = {
    "Word.Application": r"""
$a = New-Object -ComObject Word.Application; $a.DisplayAlerts = 0; $a.AutomationSecurity = 3
try { $d = $a.Documents.Open($env:J_ORIGEM, $false, $true, $false)
      $d.SaveAs2($env:J_DESTINO, [int]$env:J_FORMATO, $false, '', $false, '', $false, $false, $false, $false, $false, 65001)
      $d.Close([ref]0) }  # Close e Quit pedem [ref]: sem ele o PowerShell dava erro e o Word ficava aberto
finally { if ($a.Documents.Count -eq 0) { $a.Quit([ref]0) } }""",
    "Excel.Application": r"""
$a = New-Object -ComObject Excel.Application; $a.DisplayAlerts = $false; $a.AutomationSecurity = 3
try { $w = $a.Workbooks.Open($env:J_ORIGEM, 0, $true)
      if ($env:J_FORMATO -eq '-1') { $w.ExportAsFixedFormat(0, $env:J_DESTINO) } else { $w.SaveAs($env:J_DESTINO, [int]$env:J_FORMATO) }
      $w.Close($false) }
finally { if ($a.Workbooks.Count -eq 0) { $a.Quit() } }""",
    "PowerPoint.Application": r"""
$a = New-Object -ComObject PowerPoint.Application; $a.AutomationSecurity = 3
try { $p = $a.Presentations.Open($env:J_ORIGEM, -1, 0, 0)
      $p.SaveAs($env:J_DESTINO, [int]$env:J_FORMATO); $p.Close() }
finally { if ($a.Presentations.Count -eq 0) { $a.Quit() } }""",
}


def _office(origem, destino, formato):
    ext = origem.suffix.lower().lstrip(".")
    progid = next(p for p, t in OFFICE.items() if ext in t["entra"])
    env = {**os.environ, "J_ORIGEM": str(origem.resolve()), "J_DESTINO": str(destino.resolve()),
           "J_FORMATO": str(OFFICE[progid]["sai"][formato])}
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS[progid]], env=env,
                       capture_output=True, text=True, timeout=300, creationflags=SEM_JANELA)
    if formato in ("png", "jpg") and destino.is_dir():  # PowerPoint salva uma imagem por slide numa pasta
        return
    if r.returncode or not destino.exists():
        erro = (r.stderr.strip().splitlines() or ["sem detalhes"])[0][:200]
        if "80080005" in r.stderr or "CLSID" in erro:
            erro = "o Office não abriu: confira se ele está ativado e se o antivírus não bloqueou"
        raise ValueError(f"o Office não conseguiu converter ({erro})")
