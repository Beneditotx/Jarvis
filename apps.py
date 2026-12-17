"""Apps do menu Iniciar para o Launchpad da Ilha: nome, categoria e ícone (tirado do próprio Windows; cache em icones/).
A página só recebe números (posição na lista); quem conhece o AppID e abre o app é o Python."""
import base64, ctypes, ctypes.wintypes as wt, hashlib, io, re, subprocess
from pathlib import Path

from voz import _com

CATEGORIAS = [  # a primeira que casar com o nome
    ("Navegadores", r"chrome|edge|firefox|opera|brave|vivaldi|navegador|browser|tor\b"),
    ("Dev & IA", r"code|studio|terminal|powershell|prompt|python|git|node|docker|claude|ollama|chatgpt|codex|cursor|"
                 r"jetbrains|pycharm|android|wsl|ubuntu|sql|postman|notepad\+\+|sublime"),
    ("Social", r"whatsapp|telegram|discord|instagram|messenger|teams|outlook|mail|e-mail|slack|zoom|skype|signal"),
    ("Jogos", r"steam|epic|xbox|riot|valorant|league|battle\.net|ubisoft|ea app|gog|minecraft|roblox|game|jogo|"
              r"forza|gta|fortnite|counter|racing|simulator"),
    ("Mídia", r"spotify|vlc|music|música|media|player|foto|photo|vídeo|video|obs|netflix|prime|disney|youtube|"
              r"audacity|davinci|premiere|capcut|clipchamp|paint|gimp|photoshop"),
]


LIXO = re.compile(r"uninstall|desinstal|remover|readme|leia-?me|help|ajuda|manual|documenta|website|site da web|"
                  r"release notes|license|licen[çc]a|changelog|reference|tutorial|\.url$", re.I)
CACHE = Path(__file__).with_name("icones")  # ícones já tirados do Windows (fora do Git)


def listar(apps_do_menu):
    """{nome: AppID} do Get-StartApps -> [(nome, AppID)] sem desinstaladores, manuais e links, em ordem alfabética."""
    return sorted(((n, a) for n, a in apps_do_menu.items() if not LIXO.search(n)), key=lambda x: x[0].lower())


def icone_cache(appid):
    arq = CACHE / (hashlib.sha1(appid.encode("utf-8")).hexdigest()[:20] + ".png")
    if arq.exists():
        return "data:image/png;base64," + base64.b64encode(arq.read_bytes()).decode()
    url = icone(appid)
    if url:
        CACHE.mkdir(exist_ok=True)
        arq.write_bytes(base64.b64decode(url.split(",", 1)[1]))
    return url


def categoria(nome):
    n = nome.lower()
    return next((c for c, rx in CATEGORIAS if re.search(rx, n)), "Ferramentas")


def abrir(appid):
    subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + appid])


# ---------- ícone pelo IShellItemImageFactory (o mesmo que o Explorador usa) ----------
class _BITMAP(ctypes.Structure):
    _fields_ = [("tipo", ctypes.c_long), ("w", ctypes.c_long), ("h", ctypes.c_long), ("linha", ctypes.c_long),
                ("planos", wt.WORD), ("bits", wt.WORD), ("ptr", ctypes.c_void_p)]


def icone(appid, lado=128):
    """PNG em data URL do ícone do app, ou None. Chame de uma thread que pode iniciar o COM."""
    import uuid
    from PIL import Image
    ctypes.windll.ole32.CoInitializeEx(None, 2)
    iid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("bcc18b79-ba16-442f-80c4-8a59c30c463b").bytes_le)
    fab, hbmp = ctypes.c_void_p(), ctypes.c_void_p()
    sh = ctypes.windll.shell32.SHCreateItemFromParsingName
    sh.argtypes = [wt.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    if sh("shell:AppsFolder\\" + appid, None, iid, ctypes.byref(fab)) or not fab:
        return None
    try:  # GetImage(SIZE, SIIGBF_BIGGERSIZEOK | SIIGBF_ICONONLY)
        if _com(fab, 3, wt.SIZE, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(fab, wt.SIZE(lado, lado), 0x1 | 0x4, ctypes.byref(hbmp)):
            return None
    finally:
        _com(fab, 2)(fab)
    gdi = ctypes.windll.gdi32
    gdi.GetObjectW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    gdi.DeleteObject.argtypes = [ctypes.c_void_p]
    try:
        b = _BITMAP()
        gdi.GetObjectW(hbmp, ctypes.sizeof(b), ctypes.byref(b))
        if b.bits != 32 or not b.ptr:
            return None
        img = Image.frombuffer("RGBA", (b.w, abs(b.h)), ctypes.string_at(b.ptr, b.linha * abs(b.h)), "raw", "BGRA", b.linha, 1)
        if b.h > 0:  # DIB de baixo para cima
            img = img.transpose(Image.FLIP_TOP_BOTTOM)
        if img.getextrema()[3][1] == 0:  # sem alfa nenhum (ícone antigo): opaco
            img.putalpha(255)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    finally:
        gdi.DeleteObject(hbmp)
