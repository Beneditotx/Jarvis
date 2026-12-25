"""Ler o texto da tela (OCR do próprio Windows, offline) e digitar na janela ativa."""
import asyncio, ctypes, ctypes.wintypes as w, os, tempfile, time

user32 = ctypes.windll.user32


def janela_ativa():
    """(título, retângulo) da janela em primeiro plano."""
    h = user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(h, buf, 512)
    r = w.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    return buf.value, (r.left, r.top, r.right, r.bottom)


# digitar num terminal ou no "Executar" (Win+R) é rodar comandos: um texto vindo de site, tela ou notificação
# poderia virar um comando. O Jarvis nunca digita nessas janelas.
TERMINAIS = {"cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "conhost.exe", "openconsole.exe",
             "wsl.exe", "bash.exe", "wt.exe", "mintty.exe", "powershell_ise.exe", "putty.exe"}


def janela_perigosa():
    """Nome do programa se a janela ativa for um terminal ou a caixa Executar; senão None."""
    import psutil
    h = user32.GetForegroundWindow()
    classe = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(h, classe, 64)
    titulo = janela_ativa()[0]
    if classe.value == "#32770" and titulo in ("Executar", "Run"):
        return "Executar"
    if classe.value in ("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS"):
        return "terminal"
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    try:
        nome = psutil.Process(pid.value).name().lower()
    except Exception:
        return None
    return nome if nome in TERMINAIS else None


async def _ocr(caminho):
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage import FileAccessMode, StorageFile
    arquivo = await StorageFile.get_file_from_path_async(caminho)
    fluxo = await arquivo.open_async(FileAccessMode.READ)
    bitmap = await (await BitmapDecoder.create_async(fluxo)).get_software_bitmap_async()
    motor = OcrEngine.try_create_from_language(Language("pt-BR")) or OcrEngine.try_create_from_user_profile_languages()
    resultado = await motor.recognize_async(bitmap)
    return [linha.text for linha in resultado.lines]


def ler_tela(onde="janela", limite=1500):
    """Tira um print (da janela ativa ou da tela inteira) e devolve o texto encontrado."""
    from PIL import ImageGrab
    titulo, ret = janela_ativa()
    caixa = ret if onde == "janela" and ret[2] - ret[0] > 50 and ret[3] - ret[1] > 50 else None
    img = ImageGrab.grab(bbox=caixa, all_screens=caixa is not None)
    lado = max(img.size)
    if lado > 4000:  # o OCR do Windows tem limite de tamanho
        img = img.resize((img.width * 4000 // lado, img.height * 4000 // lado))
    fd, caminho = tempfile.mkstemp(suffix=".png", prefix="jarvis_tela_")
    os.close(fd)
    try:
        img.save(caminho)
        linhas = asyncio.run(_ocr(caminho))
    finally:
        os.remove(caminho)
    texto = " / ".join(l for l in linhas if l.strip())
    if not texto:
        return f"Não encontrei texto legível na {'janela ' + titulo if caixa else 'tela'}."
    if len(texto) > limite:
        texto = texto[:limite] + " [...]"
    return f"Texto na {'janela ' + repr(titulo) if caixa else 'tela inteira'}: {texto}"



# ---------- ferramentas rápidas da Ilha ----------
def recorte(espera=30):
    """Abre o recorte do Windows (Win+Shift+S) e espera a imagem chegar na área de transferência. Imagem PIL ou None."""
    from PIL import ImageGrab
    marca = user32.GetClipboardSequenceNumber()
    os.startfile("ms-screenclip:")
    fim = time.time() + espera
    while time.time() < fim:
        time.sleep(0.3)
        if user32.GetClipboardSequenceNumber() != marca:
            img = ImageGrab.grabclipboard()
            if hasattr(img, "size"):
                return img
            marca = user32.GetClipboardSequenceNumber()
    return None


def ocr_imagem(img):
    """Texto de uma imagem PIL pelo OCR do Windows, linha por linha."""
    lado = max(img.size)
    if lado > 4000:
        img = img.resize((img.width * 4000 // lado, img.height * 4000 // lado))
    fd, caminho = tempfile.mkstemp(suffix=".png", prefix="jarvis_ocr_")
    os.close(fd)
    try:
        img.save(caminho)
        linhas = asyncio.run(_ocr(caminho))
    finally:
        os.remove(caminho)
    return "\n".join(l for l in linhas if l.strip())


def cor_no_cursor(espera=15):
    """Espera o usuário apertar Ctrl (tecla que não faz nada sozinha) e devolve a cor sob o mouse em "#rrggbb"."""
    fim = time.time() + espera
    while user32.GetAsyncKeyState(0x11) & 0x8000 and time.time() < fim:  # Ctrl ainda apertado de antes
        time.sleep(0.03)
    while time.time() < fim:
        if user32.GetAsyncKeyState(0x11) & 0x8000:
            p = w.POINT()
            user32.GetCursorPos(ctypes.byref(p))
            dc = user32.GetDC(0)
            c = ctypes.windll.gdi32.GetPixel(dc, p.x, p.y)
            user32.ReleaseDC(0, dc)
            return None if c == 0xFFFFFFFF else f"#{c & 0xFF:02x}{c >> 8 & 0xFF:02x}{c >> 16 & 0xFF:02x}"
        time.sleep(0.03)
    return None

# ---------- digitar ----------
class _TECLADO(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD), ("time", w.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _ENTRADA(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _TECLADO), ("_tamanho", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", w.DWORD), ("u", _U)]


def _enviar(vk=0, scan=0, flags=0):
    e = _ENTRADA(type=1)
    e.ki = _TECLADO(vk, scan, flags, 0, 0)
    user32.SendInput(1, ctypes.byref(e), ctypes.sizeof(e))


def tecla(vk):
    _enviar(vk=vk)
    _enviar(vk=vk, flags=2)


def digitar(texto, enviar=False):
    """Digita o texto na janela que está em primeiro plano (aceita acentos e emojis)."""
    titulo, _ = janela_ativa()
    if "JARVIS" in titulo.upper():
        return "ERRO: a janela ativa é a do próprio Jarvis. Peça para o usuário clicar onde quer digitar."
    if (perigo := janela_perigosa()):
        return f"ERRO: por segurança o Jarvis não digita em terminais nem na caixa Executar ({perigo})."
    for ch in texto:
        if ch == "\n":
            tecla(0x0D)
            continue
        for unidade in ch.encode("utf-16-le").hex(" ", 2).split():  # pares substitutos para emojis
            codigo = int.from_bytes(bytes.fromhex(unidade), "little")
            _enviar(scan=codigo, flags=0x0004)
            _enviar(scan=codigo, flags=0x0004 | 0x0002)
        time.sleep(0.004)
    if enviar:
        time.sleep(0.1)
        tecla(0x0D)
    return f"Digitei em {titulo or 'janela ativa'}" + (" e apertei Enter." if enviar else ".")


TECLAS_NOME = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "espaco": 0x20, "tab": 0x09, "esc": 0x1B, "home": 0x24,
               "end": 0x23, "insert": 0x2D, "delete": 0x2E, "pageup": 0x21, "pagedown": 0x22, "cima": 0x26, "baixo": 0x28,
               "esquerda": 0x25, "direita": 0x27, "printscreen": 0x2C, "pause": 0x13,
               **{f"f{i}": 0x6F + i for i in range(1, 25)}, **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}
ESTENDIDAS = {0x5B, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x2C}  # sem a marca viram o teclado numérico
# abrem o Executar, o menu de administrador e a lista de programas: por ali um atalho viraria comando
PROIBIDAS = {frozenset(c) for c in (("win", "r"), ("win", "x"), ("win", "s"), ("win", "q"))}


def combinacao(teclas):
    """Aperta um atalho como "ctrl+shift+m"."""
    nomes = [t.strip() for t in str(teclas).lower().replace("ç", "c").split("+")]
    if not nomes or len(nomes) > 4 or any(t not in TECLAS_NOME for t in nomes):
        return f"ERRO: não conheço o atalho {teclas}."
    if any(p <= set(nomes) for p in PROIBIDAS) or set(nomes) == {"win"}:
        return "ERRO: por segurança esse atalho é bloqueado."
    if (perigo := janela_perigosa()):
        return f"ERRO: por segurança o Jarvis não aperta teclas em terminais nem na caixa Executar ({perigo})."
    for t in nomes:
        _enviar(vk=TECLAS_NOME[t], scan=user32.MapVirtualKeyW(TECLAS_NOME[t], 0),
                flags=int(TECLAS_NOME[t] in ESTENDIDAS))  # jogos e o OBS olham o scan code
        time.sleep(0.03)
    for t in reversed(nomes):
        _enviar(vk=TECLAS_NOME[t], scan=user32.MapVirtualKeyW(TECLAS_NOME[t], 0), flags=2 | (TECLAS_NOME[t] in ESTENDIDAS))
    return "Atalho apertado."


# ---------- print para a IA ver ou para o celular ----------
def print_jpeg(onde="tela", lado_max=1568):
    """JPEG da tela principal (ou da janela ativa). 1568 px é o maior lado que o Claude usa sem reduzir."""
    import io
    from PIL import ImageGrab
    _, ret = janela_ativa()
    caixa = ret if onde == "janela" and ret[2] - ret[0] > 50 and ret[3] - ret[1] > 50 else None
    img = ImageGrab.grab(bbox=caixa, all_screens=caixa is not None).convert("RGB")
    img.thumbnail((lado_max, lado_max))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return buf.getvalue()


# ---------- área de transferência (Ctrl+C / Ctrl+V) ----------
def _ps(cmd, entrada=None):
    import subprocess
    r = subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
                        "[Console]::InputEncoding=[Text.Encoding]::UTF8;" + cmd],
                       input=entrada.encode("utf-8") if entrada is not None else None, capture_output=True,
                       timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.stdout.decode("utf-8", "replace")


def ler_clipboard():
    return _ps("Get-Clipboard -Raw").strip()


def copiar_clipboard(texto):
    _ps("Set-Clipboard -Value ([Console]::In.ReadToEnd())", texto)
