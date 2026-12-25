"""Segunda tranca das chaves: o Windows Hello (rosto, digital ou PIN) e o registro dos arquivos do Jarvis.

O Hello assina um desafio fixo com uma chave que não sai do Windows; o resumo da assinatura vira o segredo extra do cofre.
Sem o gesto da pessoa não há assinatura, e o chave_*.txt não abre nem para um programa rodando na mesma conta.
Limites: com o Jarvis aberto o segredo está na memória, e quem altera o código do Jarvis pode alterar também esta conferência.
"""
import base64, ctypes, hashlib, json, os, re, secrets, subprocess, sys, threading
from pathlib import Path

import cofre

PASTA = Path(__file__).resolve().parent
NOME = "JarvisCofre"
# pelo PowerShell do Windows: o pacote winrt de credenciais seria mais uma dependência só para três chamadas
PS = r"""
$ErrorActionPreference = 'Stop'
trap { $e = $_.Exception.GetBaseException(); 'Falha 0x{0:X8} {1}' -f $e.HResult, ($e.Message -replace '\s+', ' '); exit }
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Security.Credentials.KeyCredentialManager,Windows.Security.Credentials,ContentType=WindowsRuntime]
[void][Windows.Storage.Streams.IBuffer,Windows.Storage.Streams,ContentType=WindowsRuntime]
$m = [WindowsRuntimeSystemExtensions].GetMethods() | ? { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Aguardar($op, $tipo) { $t = $m.MakeGenericMethod($tipo).Invoke($null, @($op)); $t.Wait(); $t.Result }
$K = [Windows.Security.Credentials.KeyCredentialManager]
$tr = [Windows.Security.Credentials.KeyCredentialRetrievalResult]
$ts = [Windows.Security.Credentials.KeyCredentialOperationResult]
if (-not (Aguardar ($K::IsSupportedAsync()) ([bool]))) { 'SemHello'; exit }
if (%CRIAR%) { $r = Aguardar ($K::RequestCreateAsync('%NOME%', 'ReplaceExisting')) $tr } else { $r = Aguardar ($K::OpenAsync('%NOME%')) $tr }
if ([string]$r.Status -ne 'Success') { [string]$r.Status; exit }
# o PowerShell não converte sozinho um objeto do WinRT em IBuffer: a ida usa um buffer do .NET e a volta, reflexão
$X = [System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions]
$ler = $X.GetMethod('ToArray', [type[]]@([Windows.Storage.Streams.IBuffer]))
$b = $X::AsBuffer([Convert]::FromBase64String('%DESAFIO%'))
foreach ($i in 1..%VEZES%) {
  $s = Aguardar ($r.Credential.RequestSignAsync($b)) $ts
  if ([string]$s.Status -ne 'Success') { [string]$s.Status; exit }
  'OK ' + [Convert]::ToBase64String($ler.Invoke($null, [object[]]@($s.Result.PSObject.BaseObject)))
}
"""


def _na_frente(parar):
    """A janela do Hello pedida por um programa sem janela costuma nascer atrás das outras."""
    u32 = ctypes.windll.user32
    while not parar.wait(0.4):
        h = u32.FindWindowW("Credential Dialog Xaml Host", None)
        if h and u32.GetForegroundWindow() != h:
            u32.SetForegroundWindow(h)


def _assinar(desafio, criar=False, vezes=1):
    """(assinaturas, None) ou (None, motivo)."""
    if not re.fullmatch(r"[A-Za-z0-9+/=]{20,100}", desafio):
        return None, "desafio inválido"
    cmd = (PS.replace("%CRIAR%", "$true" if criar else "$false").replace("%NOME%", NOME)
           .replace("%DESAFIO%", desafio).replace("%VEZES%", str(vezes)))
    parar = threading.Event()
    threading.Thread(target=_na_frente, args=(parar,), daemon=True).start()
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True, text=True,
                           timeout=60 * (vezes + criar) + 30, stdin=subprocess.DEVNULL, creationflags=0x08000000)
    except (OSError, subprocess.SubprocessError) as e:  # o texto do erro traria o comando inteiro
        return None, type(e).__name__
    finally:
        parar.set()
    linhas = [l.strip() for l in r.stdout.splitlines() if l.strip()]
    certas = [base64.b64decode(l[3:]) for l in linhas if l.startswith("OK ")]
    return (certas, None) if len(certas) == vezes else (None, linhas[-1] if linhas else "o Windows não respondeu")


def _segredo(assinatura):
    return hashlib.sha256(b"jarvis-cofre" + assinatura).digest()


def _prova(segredo):  # confere o segredo sem guardá-lo
    return hashlib.sha256(b"prova" + segredo).hexdigest()


def _chaves(pasta):
    return [*Path(pasta).glob("chave_*.txt"), *Path(pasta).glob("integridade.dat")]


def destrancar(quer, pasta=PASTA, assinar=_assinar):
    """Chamar antes de ler qualquer chave. quer = "cofre_hello" dos Ajustes. Devolve um aviso para falar, ou None."""
    if sys.platform != "win32":
        return None
    arq = Path(pasta) / "cofre.json"
    try:
        reg = json.loads(arq.read_text(encoding="utf-8"))
        desafio, prova = reg["desafio"], reg["prova"]
    except (OSError, ValueError, KeyError, TypeError):
        reg = None
    trancadas = any(cofre.com_hello(a) for a in _chaves(pasta))
    if reg:
        print("   Cofre: esperando o Windows Hello...")
        certas, erro = assinar(desafio)
        if erro:
            if erro == "NotFound":  # PIN ou Hello refeito no Windows: a chave antiga não existe mais
                arq.unlink()
                (Path(pasta) / "integridade.dat").unlink(missing_ok=True)  # não abriria mais: refaz
                return "O Windows Hello foi refeito. Será preciso colar as chaves de novo nos arquivos e me reiniciar."
            print(f"   Cofre: continua trancado ({erro}).")
            return "O cofre continua trancado. Estou sem as contas e a IA online; para tentar de novo, me reinicie."
        segredo = _segredo(certas[0])
        if not secrets.compare_digest(_prova(segredo), str(prova)):
            return "O Windows Hello não abriu o cofre. As chaves continuam trancadas."
        cofre.segredo = segredo
        if not quer:  # desligado nos Ajustes: volta à tranca simples, e avisa, para ninguém desligar em silêncio
            textos = {a: cofre.ler(a) for a in _chaves(pasta) if cofre.com_hello(a)}
            cofre.segredo = None
            for a, t in textos.items():
                cofre.gravar(a, t)
            arq.unlink()
            return "A tranca do Windows Hello foi desligada."
    elif quer:
        print("   Cofre: criando a tranca com o Windows Hello (só desta vez ele pede mais de uma confirmação)...")
        desafio = base64.b64encode(secrets.token_bytes(32)).decode()
        certas, erro = assinar(desafio, criar=True, vezes=2)
        if erro or certas[0] != certas[1]:  # se a assinatura mudasse a cada vez, as chaves não abririam nunca mais
            print(f"   Cofre: sem Windows Hello ({erro or 'assinatura variável'}); as chaves seguem com a tranca simples.")
            return "Não consegui ligar a tranca do Windows Hello. As chaves seguem com a proteção de antes."
        segredo = _segredo(certas[0])
        tmp = Path(str(arq) + ".tmp")
        tmp.write_text(json.dumps({"desafio": desafio, "prova": _prova(segredo)}), encoding="utf-8")
        os.replace(tmp, arq)  # antes de trancar: sem este arquivo as chaves não abririam
        cofre.segredo = segredo
    elif trancadas:
        return "Há chaves trancadas, mas o registro do cofre sumiu. Será preciso colar as chaves de novo."
    for a in _chaves(pasta) if cofre.segredo else ():
        if not cofre.com_hello(a) and (t := cofre.chave(a)):
            cofre.gravar(a, t)
    if trancadas and not reg:
        (Path(pasta) / "integridade.dat").unlink(missing_ok=True)
        return "O registro do cofre tinha sumido e fiz outro. As chaves antigas não abrem mais: cole de novo."
    return None


# ---------- registro dos arquivos ----------
def _resumos(pasta):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(pasta).iterdir())
            if p.suffix.lower() in (".py", ".html", ".js", ".bat", ".exe", ".cs", ".pyd", ".dll", ".pth") and p.is_file()}


def confiar(pasta=PASTA):
    cofre.gravar(Path(pasta) / "integridade.dat", json.dumps(_resumos(pasta)))


def conferir(pasta=PASTA):
    """Arquivos do Jarvis que mudaram desde o último "confio": lista de nomes. None = não deu para conferir.
    shortcut: só a pasta principal; as bibliotecas do venv ficam de fora (milhares de arquivos)."""
    arq = Path(pasta) / "integridade.dat"
    if not arq.exists():
        confiar(pasta)
        return ["(primeiro registro)"]
    try:
        antes = json.loads(cofre.ler(arq))
    except (OSError, ValueError):
        return None
    agora = _resumos(pasta)
    return sorted(n for n in antes.keys() | agora.keys() if antes.get(n) != agora.get(n))
