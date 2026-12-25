"""Guarda chaves e dados pessoais criptografados no disco com a DPAPI do Windows.

Só esta conta do Windows, neste PC, consegue abrir: uma cópia da pasta (backup, nuvem, outro usuário) não serve para nada.
Não protege contra um programa rodando na sua própria conta. Arquivo em texto puro (chave recém-colada no Bloco de Notas)
é criptografado na primeira leitura; para trocar uma chave, apague o conteúdo e cole a nova.
"""
import base64, ctypes, os, sys
from pathlib import Path

MARCA = "JARVIS-DPAPI1:"
MARCA_HELLO = "JARVIS-DPAPI2:"  # precisa também do segredo do Windows Hello (hello.py)
segredo = None  # só na memória, depois do Hello


class _Blob(ctypes.Structure):
    _fields_ = [("tam", ctypes.c_uint32), ("dados", ctypes.c_void_p)]


def _dpapi(funcao, dados, extra=None):
    buf = ctypes.create_string_buffer(dados, len(dados))
    entra, sai = _Blob(len(dados), ctypes.cast(buf, ctypes.c_void_p)), _Blob()
    b2 = ctypes.create_string_buffer(extra, len(extra)) if extra else None
    ent = ctypes.byref(_Blob(len(extra), ctypes.cast(b2, ctypes.c_void_p))) if extra else None
    # 1 = CRYPTPROTECT_UI_FORBIDDEN: nunca abre janela
    if not getattr(ctypes.windll.crypt32, funcao)(ctypes.byref(entra), None, ent, None, None, 1, ctypes.byref(sai)):
        raise OSError("o Windows não conseguiu abrir este arquivo (foi criado em outra conta ou outro PC?)")
    try:
        return ctypes.string_at(sai.dados, sai.tam)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(sai.dados))


def fechar(texto, hello=False):
    marca, extra = (MARCA_HELLO, segredo) if hello and segredo else (MARCA, None)
    return marca + base64.b64encode(_dpapi("CryptProtectData", texto.encode("utf-8"), extra)).decode()


def abrir(texto):
    hello = texto.startswith(MARCA_HELLO)
    if hello and not segredo:
        raise OSError("trancado pelo Windows Hello")
    return _dpapi("CryptUnprotectData", base64.b64decode(texto[len(MARCA):]), segredo if hello else None).decode("utf-8")


def com_hello(arq):
    try:
        with open(arq, encoding="utf-8", errors="replace") as f:
            return f.read(len(MARCA_HELLO)) == MARCA_HELLO
    except OSError:
        return False


def gravar(arq, texto):
    """Grava criptografado, sem nunca deixar o arquivo pela metade."""
    if sys.platform == "win32":
        # só as chaves: lembretes, contatos e memória têm de abrir mesmo se a pessoa recusar o Hello
        fechado = fechar(texto, hello=Path(arq).name.startswith(("chave_", "integridade")))
        if abrir(fechado) != texto:
            raise OSError("a criptografia não conferiu; nada foi gravado")
        texto = fechado
    tmp = Path(str(arq) + ".tmp")
    tmp.write_text(texto, encoding="utf-8")
    os.replace(tmp, arq)


def ler(arq):
    """Texto do arquivo ("" se não existir). Levanta OSError se estiver criptografado para outra conta ou PC."""
    arq = Path(arq)
    if not arq.exists():
        return ""
    texto = arq.read_text(encoding="utf-8-sig").strip()  # -sig: o Bloco de Notas e o PowerShell podem pôr BOM
    if texto.startswith((MARCA, MARCA_HELLO)):
        return abrir(texto)
    if texto and sys.platform == "win32":
        try:
            gravar(arq, texto)
        except OSError as e:
            print(f"   Cofre: {arq.name} continua sem criptografia ({e}).")
    return texto


def chave(arq):
    """Igual a ler(), mas uma chave ilegível só desliga aquele serviço."""
    try:
        return ler(arq).strip()
    except (OSError, ValueError) as e:
        print(f"   Cofre: não abri {Path(arq).name} ({e})." + ("" if com_hello(arq) else " Preencha de novo."))
        return ""


def anexar(arq, linha):
    """Acrescenta uma linha criptografada a um histórico; o que já estava em texto puro é convertido junto."""
    arq = Path(arq)
    if sys.platform != "win32":
        texto = linha
    else:
        if arq.exists():
            with open(arq, encoding="utf-8", errors="replace") as f:
                antigo = not f.readline().startswith(MARCA)
            if antigo:
                tmp = Path(str(arq) + ".tmp")
                tmp.write_text("".join(fechar(l) + "\n" for l in ler_linhas(arq)), encoding="utf-8")
                os.replace(tmp, arq)
        texto = fechar(linha)
    with open(arq, "a", encoding="utf-8") as f:
        f.write(texto + "\n")


def ler_linhas(arq, ultimas=None):
    linhas = Path(arq).read_text(encoding="utf-8", errors="replace").splitlines()
    return [abrir(l) if l.startswith(MARCA) else l for l in linhas[-ultimas if ultimas else 0:] if l.strip()]
