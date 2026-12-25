"""Central de controle da Ilha: mídia que está tocando no Windows, volume, mudo e rede (só leitura).
Tudo local. Títulos, artistas e nomes de rede são dados: a Ilha mostra como texto, nunca como comando."""
import asyncio, base64, ctypes, json, re, subprocess, threading, time, uuid
from pathlib import Path

import psutil

from voz import _com

SEM_JANELA = 0x08000000
TECLAS = {"anterior": 0xB1, "tocar_pausar": 0xB3, "proxima": 0xB0}
_capa = {"chave": None, "url": None}
_rede = {"t": 0, "dados": None}
APPS = {"308046b0af4a39cb": "Firefox", "msedge": "Edge", "chrome": "Chrome", "spotify": "Spotify",
        "microsoft.zunemusic": "Media Player", "opera": "Opera", "brave": "Brave", "vlc": "VLC"}


# ---------- mídia (Windows.Media.Control; sem o pacote, só as teclas de mídia) ----------
async def _midia():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
    s = (await M.request_async()).get_current_session()
    if not s:
        return None
    p = await s.try_get_media_properties_async()
    tl, info = s.get_timeline_properties(), s.get_playback_info()
    chave = (p.title, p.artist)
    if chave != _capa["chave"]:  # a capa só é lida quando a música muda
        _capa["chave"], _capa["url"] = chave, None
        if p.thumbnail:
            from winrt.windows.storage.streams import Buffer, InputStreamOptions
            st = await p.thumbnail.open_read_async()
            if 0 < st.size < 3_000_000:
                r = await st.read_async(Buffer(st.size), st.size, InputStreamOptions.READ_AHEAD)
                dado = bytes(r)
                tipo = "png" if dado[:4] == b"\x89PNG" else "jpeg"
                _capa["url"] = f"data:image/{tipo};base64,{base64.b64encode(dado).decode()}"
    app = s.source_app_user_model_id or ""
    app = re.sub(r"\.exe$", "", app.split("!")[0].split("\\")[-1].split("_")[0], flags=re.I)
    app = APPS.get(app.lower(), "" if re.fullmatch(r"[0-9A-Fa-f]{12,}", app) else app)  # código sem nome: não mostra
    return {"titulo": p.title or "", "artista": p.artist or p.album_title or "", "tocando": info.playback_status == 4,
            "pos": tl.position.total_seconds(), "fim": tl.end_time.total_seconds(), "app": app[:40], "capa": _capa["url"]}


def midia():
    """O que está tocando agora, ou None. {"erro": ...} se o leitor de mídia não estiver instalado."""
    try:
        return asyncio.run(_midia())
    except ImportError:
        return {"erro": "sem_pacote"}
    except Exception:
        return None


def midia_comando(acao):
    """Anterior, tocar/pausar e próxima pelas teclas de mídia: valem para o app que o Windows considera ativo."""
    if acao in TECLAS:
        ctypes.windll.user32.keybd_event(TECLAS[acao], 0, 0, 0)
        ctypes.windll.user32.keybd_event(TECLAS[acao], 0, 2, 0)


# ---------- volume (Core Audio por ctypes, como o dispositivos_padrao da voz) ----------
def guid(s):
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(s).bytes_le)


def _volume_do_padrao(interface="5CDF2C82-841E-4546-9722-0CF74078229A"):  # IAudioEndpointVolume
    ole = ctypes.windll.ole32
    ole.CoInitializeEx(None, 0)
    enum, dev, vol = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    if ole.CoCreateInstance(guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 23,
                            guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), ctypes.byref(enum)) or not enum:
        return None
    try:
        if _com(enum, 4, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)(enum, 0, 0, ctypes.byref(dev)) or not dev:
            return None  # sem alto-falante
        # IMMDevice::Activate(interface, CLSCTX_ALL)
        r = _com(dev, 3, ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p)(
            dev, guid(interface), 23, None, ctypes.byref(vol))
        _com(dev, 2)(dev)
        return vol if r == 0 and vol else None
    finally:
        _com(enum, 2)(enum)


def volume(nivel=None, mudo=None):
    """Lê (e, se pedido, muda) o volume do alto-falante padrão: {"nivel": 0-100, "mudo": bool} ou None."""
    vol = _volume_do_padrao()
    if not vol:
        return None
    try:
        if nivel is not None:  # SetMasterVolumeLevelScalar
            _com(vol, 7, ctypes.c_float, ctypes.c_void_p)(vol, max(0.0, min(1.0, float(nivel) / 100)), None)
        if mudo is not None:  # SetMute
            _com(vol, 14, ctypes.c_int, ctypes.c_void_p)(vol, 1 if mudo else 0, None)
        v, m = ctypes.c_float(), ctypes.c_int()
        _com(vol, 9, ctypes.c_void_p)(vol, ctypes.byref(v))
        _com(vol, 15, ctypes.c_void_p)(vol, ctypes.byref(m))
        return {"nivel": round(v.value * 100), "mudo": bool(m.value)}
    finally:
        _com(vol, 2)(vol)


# ---------- volume por programa (as "sessões" do misturador de volume do Windows) ----------
def _sessoes(cada):
    """Chama cada(id, programa, volume, tocando, mudar) para cada sessão de áudio; mudar(0-1) troca o volume dela.
    shortcut: só o alto-falante padrão; um programa tocando em outra saída não aparece."""
    ger = _volume_do_padrao("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")  # IAudioSessionManager2
    if not ger:
        return
    lista, n = ctypes.c_void_p(), ctypes.c_int()
    try:
        if _com(ger, 5, ctypes.c_void_p)(ger, ctypes.byref(lista)) or not lista:
            return
        _com(lista, 3, ctypes.c_void_p)(lista, ctypes.byref(n))
        for i in range(n.value):
            ses, s2, vol = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
            if _com(lista, 4, ctypes.c_int, ctypes.c_void_p)(lista, i, ctypes.byref(ses)) or not ses:
                continue
            try:
                pedir = _com(ses, 0, ctypes.c_void_p, ctypes.c_void_p)  # QueryInterface
                pedir(ses, guid("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D"), ctypes.byref(s2))    # IAudioSessionControl2
                pedir(ses, guid("87CE5498-68D6-44E5-9215-6DA47EF883D8"), ctypes.byref(vol))   # ISimpleAudioVolume
                if not s2 or not vol:
                    continue
                pid, estado, nivel, chave = ctypes.c_uint(), ctypes.c_int(), ctypes.c_float(), ctypes.c_wchar_p()
                _com(s2, 14, ctypes.c_void_p)(s2, ctypes.byref(pid))
                _com(ses, 3, ctypes.c_void_p)(ses, ctypes.byref(estado))
                _com(vol, 4, ctypes.c_void_p)(vol, ctypes.byref(nivel))
                _com(s2, 13, ctypes.c_void_p)(s2, ctypes.byref(chave))  # identificador da sessão (some com o programa)
                ident = chave.value or ""
                ctypes.windll.ole32.CoTaskMemFree(chave)
                try:
                    nome = re.sub(r"\.exe$", "", psutil.Process(pid.value).name(), flags=re.I) if pid.value else ""
                except psutil.Error:
                    nome = ""
                if nome:
                    cada(ident, nome, nivel.value, estado.value == 1,
                         lambda v, vol=vol: _com(vol, 3, ctypes.c_float, ctypes.c_void_p)(vol, max(0.0, min(1.0, v)), None))
            finally:
                for o in (vol, s2, ses):
                    if o:
                        _com(o, 2)(o)
    finally:
        if lista:
            _com(lista, 2)(lista)
        _com(ger, 2)(ger)


def volume_programa(nome, nivel=None, mudar=None, melhor=None):
    """Volume de um programa em 0-100. Devolve (programa, nível) ou (None, programas que têm som)."""
    vistos = {}
    _sessoes(lambda ident, prog, vol, toca, troca: vistos.setdefault(prog, vol))
    alvo = melhor(nome, vistos)
    if not alvo:
        return None, sorted(vistos)
    com_som = Abaixador.guardados  # abaixado enquanto o Jarvis fala: a conta parte do volume de verdade
    novo = []

    def cada(ident, prog, vol, toca, troca):
        if prog == alvo:
            base = com_som[ident][0] if ident in com_som else vol
            v = nivel / 100 if nivel is not None else base + (mudar or 0) / 100
            v = max(0.0, min(1.0, v))
            if nivel is not None or mudar:
                com_som.pop(ident, None)
                troca(v)
            novo.append(round((v if nivel is not None or mudar else base) * 100))
    _sessoes(cada)
    return alvo, novo[0] if novo else None


class Abaixador:
    """Abaixa a música enquanto o Jarvis ouve ou fala e devolve depois. Só tocadores e navegadores: chamada (Discord) e
    jogo não mudam. O volume original vai para um arquivo: se o Jarvis fechar no meio, ele devolve ao abrir."""
    MUSICA = {"spotify", "chrome", "msedge", "firefox", "opera", "brave", "vivaldi", "vlc", "wmplayer", "music.ui",
              "microsoft.media.player", "itunes", "applemusic", "deezer", "tidal", "youtube music"}
    ARQ = Path(__file__).resolve().parent / "volumes.json"
    guardados = {}  # sessão -> [volume original, volume abaixado]

    def __init__(self):
        self.quer, self.ultimo = False, 0.0
        try:
            Abaixador.guardados = json.loads(self.ARQ.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        self.acorda = threading.Event()
        threading.Thread(target=self._rodar, daemon=True, name="abaixador").start()

    def pedir(self, baixo):
        """Chamado a cada bloco do microfone: barato, quem mexe no volume é a outra thread."""
        if baixo:
            self.ultimo = time.time()
        quer = baixo or time.time() - self.ultimo < 0.8  # entre uma frase e outra não fica subindo e descendo
        if quer != self.quer:
            self.quer = quer
            self.acorda.set()

    def _rodar(self):
        self.aplicar(False)
        while True:
            self.acorda.wait()
            self.acorda.clear()
            try:
                self.aplicar(self.quer)
            except Exception as e:
                print(f"   Música: não mexi no volume ({type(e).__name__}).")

    def aplicar(self, baixar):
        g = Abaixador.guardados
        if baixar:
            def cada(ident, prog, vol, toca, troca):
                if toca and prog.lower() in self.MUSICA and ident not in g and vol > 0.05:
                    g[ident] = [vol, vol * 0.3]
                    self.ARQ.write_text(json.dumps(g), encoding="utf-8")  # antes de mexer: se cair aqui, dá para devolver
                    troca(vol * 0.3)
            _sessoes(cada)
        elif g:
            def cada(ident, prog, vol, toca, troca):
                if ident in g:
                    antes, abaixado = g.pop(ident)
                    if abs(vol - abaixado) < 0.02:  # o usuário mexeu no meio: vale o dele
                        troca(antes)
            _sessoes(cada)
            g.clear()
            self.ARQ.unlink(missing_ok=True)


# ---------- rede (só leitura; o netsh é lento, então no máximo a cada 10 s) ----------
def rede():
    if time.time() - _rede["t"] < 10:
        return _rede["dados"]
    wifi = None
    try:
        saida = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, timeout=5,
                               creationflags=SEM_JANELA).stdout.decode("cp850", "replace")
        ssid = re.search(r"^\s*SSID\s*:\s*(.+)$", saida, re.M)
        sinal = re.search(r"^\s*(?:Sinal|Signal)\s*:\s*(\d+)%", saida, re.M)
        if "interface" in saida:  # há placa Wi-Fi (sem SSID = desconectado)
            wifi = {"rede": ssid.group(1).strip()[:40] if ssid else None, "sinal": int(sinal.group(1)) if sinal else None}
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        bt = psutil.win_service_get("bthserv").status() == "running"
    except Exception:
        bt = None
    cabo = any(s.isup and "ethernet" in n.lower() for n, s in psutil.net_if_stats().items())
    _rede.update(t=time.time(), dados={"wifi": wifi, "bluetooth": bt, "cabo": cabo})
    return _rede["dados"]

