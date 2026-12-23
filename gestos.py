"""Gestos com a mão na webcam: a mão move o cursor como um touchpad (a partir de onde ele está), a pinça clica/arrasta, a mão aberta parada é "voltar"
(Esc, só nas janelas do Jarvis) e o punho fechado pausa. MediaPipe Hand Landmarker roda no processador; nenhuma imagem é gravada ou enviada.

O cursor e os cliques são os do Windows (SetCursorPos/mouse_event): o Holodesk recebe os mesmos Pointer Events
do mouse, e os gestos funcionam em qualquer janela enquanto estiverem ligados.
"""
import ctypes, ctypes.wintypes, math, os, sys, threading, time, types, urllib.request
from pathlib import Path

PASTA = Path(__file__).resolve().parent
MODELO = PASTA / "modelos" / "hand_landmarker.task"
URL_MODELO = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/"
              "hand_landmarker.task")
u32 = ctypes.windll.user32
# movimento relativo, como touchpad: o cursor parte de onde está (antes a posição da mão na imagem era a posição na
# tela, e a mão, que entra pela parte de baixo da câmera, sempre o jogava lá embaixo). Para cruzar a tela inteira a mão
# anda esta fração da imagem; o punho pausa para reposicionar a mão, como levantar o dedo do touchpad.
ALCANCE_X, ALCANCE_Y = 0.45, 0.35
ESTABILIZAR_S = 0.25  # a mão que acabou de aparecer ainda está subindo para a frente da câmera: não move o cursor
PINCA_FECHA, PINCA_ABRE = 0.30, 0.45  # distância polegar-indicador / tamanho da mão (histerese: não pisca)
MAO_ABERTA_S, ESPERA_ESC_S, MAO_PARADA = 1.0, 1.5, 0.035  # parada = anda menos que isso (fração da imagem)
# fechar e abrir a pinça mexe a mão: sem travar, o cursor andava mais que os 4 px que o Windows tolera e todo clique
# virava arrasto (e o duplo clique, que abre os ícones da área de trabalho, nunca caía no mesmo lugar).
# Ao apertar, o cursor fica parado até a mão andar LIVRA_PX de verdade (aí é arrasto); ao soltar, fica parado um instante.
TRAVA_APERTO_S, TRAVA_SOLTA_S, LIVRA_PX = 0.6, 0.25, 45


def _mediapipe():
    # shortcut: o mediapipe importa o matplotlib só para um gráfico 3D que não usamos; um módulo vazio evita
    # instalar ~15 MB. Se um dia precisar dos desenhos do mediapipe, instale o matplotlib.
    for n in ("matplotlib", "matplotlib.pyplot"):
        sys.modules.setdefault(n, types.ModuleType(n))
    import mediapipe as mp
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision
    if not MODELO.exists():  # baixa uma vez (7,5 MB), do servidor oficial do MediaPipe
        MODELO.parent.mkdir(exist_ok=True)
        tmp = MODELO.with_suffix(".baixando")
        urllib.request.urlretrieve(URL_MODELO, tmp)
        tmp.replace(MODELO)
    op = vision.HandLandmarkerOptions(base_options=mp_python.BaseOptions(model_asset_path=str(MODELO)),
                                      running_mode=vision.RunningMode.VIDEO, num_hands=1,
                                      min_hand_detection_confidence=0.6, min_tracking_confidence=0.5)
    return mp, vision.HandLandmarker.create_from_options(op)


class _UmEuro:
    """Filtro One Euro: segura o tremor com a mão parada e acompanha rápido quando ela se move."""

    def __init__(self, corte=1.0, beta=3.0):  # ajustado em teste: tremor parado ~10 px, segue a mão em ~3 quadros
        self.corte, self.beta, self.x, self.dx, self.t = corte, beta, None, 0.0, None

    def __call__(self, x, t):
        if self.x is None:
            self.x, self.t = x, t
            return x
        dt = max(t - self.t, 1e-3)
        a = lambda c: 1 / (1 + 1 / (2 * math.pi * c * dt))
        self.dx += a(1.0) * ((x - self.x) / dt - self.dx)
        self.x += a(self.corte + self.beta * abs(self.dx)) * (x - self.x)
        self.t = t
        return self.x


def _dist(a, b):
    return math.hypot(a.x - b.x, a.y - b.y)


def ler_pose(p):
    """Da lista de 21 pontos da mão: (x, y) do cursor, pinça (0 = encostado), dedos esticados (4 bools), punho."""
    tam = _dist(p[0], p[9]) or 1e-6  # pulso até a base do dedo médio
    esticados = [_dist(p[0], p[ponta]) > _dist(p[0], p[junta]) * 1.1 for ponta, junta in ((8, 6), (12, 10), (16, 14), (20, 18))]
    # punho: dedos dobrados e a ponta do indicador perto do pulso (na pinça ela fica longe, mesmo com os outros dobrados)
    punho = not any(esticados) and _dist(p[0], p[8]) < tam * 1.15
    # o cursor segue a base do indicador: a ponta anda quando os dedos fecham a pinça e o clique saía do lugar
    return (p[5].x, p[5].y), _dist(p[4], p[8]) / tam, esticados, punho


class Gestos:
    def __init__(self, camera=0):
        self.camera = camera
        self.estado = {"ligado": False, "mao": False, "pinca": False, "modo": "desligado", "erro": None}
        self._parar, self._thread = threading.Event(), None
        self._apertado = False

    @property
    def ligado(self):
        return bool(self._thread and self._thread.is_alive())

    def ligar(self, camera=None):
        if camera is not None:
            self.camera = camera
        if self.ligado:
            return
        self._parar.clear()
        self.estado.update(ligado=True, modo="iniciando", erro=None)
        self._thread = threading.Thread(target=self._rodar, daemon=True)
        self._thread.start()

    def desligar(self):
        self._parar.set()
        self._soltar()

    # ---------- mouse e teclado do Windows ----------
    def _apertar(self):
        if not self._apertado:
            u32.mouse_event(0x0002, 0, 0, 0, 0)  # LEFTDOWN
            self._apertado = True

    def _soltar(self):  # nunca deixa o botão preso (mão sumiu, punho, desligou)
        if self._apertado:
            u32.mouse_event(0x0004, 0, 0, 0, 0)  # LEFTUP
            self._apertado = False

    @staticmethod
    def _esc():
        # só nas janelas do Jarvis (fecha o Holodesk): em outro app a mão aberta parada tiraria vídeo da tela cheia etc.
        pid = ctypes.wintypes.DWORD()
        u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), ctypes.byref(pid))
        if pid.value != os.getpid():
            return
        u32.keybd_event(0x1B, 0, 0, 0)
        u32.keybd_event(0x1B, 0, 2, 0)

    # ---------- laço da câmera ----------
    def _rodar(self):
        import cv2
        cap = None
        try:
            mp, det = _mediapipe()
            cap = cv2.VideoCapture(self.camera, cv2.CAP_DSHOW)
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            if not cap.isOpened():
                raise RuntimeError(f"não consegui abrir a câmera {self.camera + 1}")
            fx, fy = _UmEuro(), _UmEuro()
            anterior, cur, ponto_c = None, [0.0, 0.0], ctypes.wintypes.POINT()
            # a velocidade segue a tela principal; o limite é a área de todos os monitores (monitor à esquerda do principal fica em x negativo)
            largura, altura = u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)
            vx, vy, vw, vh = (u32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
            aberta_desde, ultimo_esc, falhas, t0, ms = None, -math.inf, 0, time.monotonic(), -1
            trava_ate, andou = 0.0, 0.0
            while not self._parar.is_set():
                ok, quadro = cap.read()
                if not ok:
                    falhas += 1
                    if falhas > 30:
                        raise RuntimeError("a câmera parou de mandar imagem")
                    time.sleep(0.03)
                    continue
                falhas = 0
                if quadro.shape[1] > 640:  # algumas câmeras ignoram o tamanho pedido e mandam 1080p
                    quadro = cv2.resize(quadro, (640, round(640 * quadro.shape[0] / quadro.shape[1])), interpolation=cv2.INTER_AREA)
                rgb = cv2.cvtColor(cv2.flip(quadro, 1), cv2.COLOR_BGR2RGB)  # espelho: a mão vai para o lado certo
                agora = time.monotonic()
                # o MediaPipe exige ms sempre crescente; quadros que a câmera entrega juntos caíam no mesmo ms
                ms = max(int((agora - t0) * 1000), ms + 1)
                r = det.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ms)
                if not r.hand_landmarks:
                    self._soltar()
                    fx.x = fy.x = anterior = None  # ao voltar, recomeça do ponto onde o cursor está
                    aberta_desde = None
                    self.estado.update(mao=False, pinca=False, modo="procurando a mão")
                    continue
                (x, y), pinca, dedos, punho = ler_pose(r.hand_landmarks[0])
                if punho:  # punho: pausa (reposicionar a mão sem mexer o cursor)
                    self._soltar()
                    fx.x = fy.x = anterior = None
                    aberta_desde = None
                    self.estado.update(mao=True, pinca=False, modo="pausa")
                    continue
                fechada = pinca < (PINCA_ABRE if self._apertado else PINCA_FECHA)
                if fechada != self._apertado:  # a pinça acabou de fechar ou abrir: segura o cursor no lugar
                    trava_ate, andou = agora + (TRAVA_APERTO_S if fechada else TRAVA_SOLTA_S), 0.0
                # move antes de apertar: o clique sai onde o cursor está
                hx, hy = fx(x, agora), fy(y, agora)
                u32.GetCursorPos(ctypes.byref(ponto_c))
                if anterior is None:  # mão (re)apareceu: parte do cursor atual
                    visto_desde, cur = agora, [float(ponto_c.x), float(ponto_c.y)]
                else:
                    if abs(ponto_c.x - round(cur[0])) > 2 or abs(ponto_c.y - round(cur[1])) > 2:
                        cur = [float(ponto_c.x), float(ponto_c.y)]  # o mouse de verdade mexeu: segue dali
                    if agora - visto_desde > ESTABILIZAR_S:
                        # float: movimentos lentos de menos de 1 px por quadro se somam em vez de sumir no arredondamento
                        dx, dy = (hx - anterior[0]) / ALCANCE_X * largura, (hy - anterior[1]) / ALCANCE_Y * altura
                        if agora < trava_ate and fechada == self._apertado:  # travado: o tremor da pinça não move
                            andou += math.hypot(dx, dy)
                            if andou > LIVRA_PX and fechada:  # andou de verdade com a pinça fechada: é arrasto
                                trava_ate = 0.0
                        if agora >= trava_ate:
                            cur[0] = min(max(cur[0] + dx, vx), vx + vw - 1)
                            cur[1] = min(max(cur[1] + dy, vy), vy + vh - 1)
                            u32.SetCursorPos(round(cur[0]), round(cur[1]))
                anterior = (hx, hy)
                self._apertar() if fechada else self._soltar()
                # mão aberta (4 dedos esticados, sem pinça) PARADA por 1 s = Esc; mexer a mão aberta só move o cursor
                if all(dedos) and not fechada:
                    if aberta_desde is None or math.hypot(x - ponto[0], y - ponto[1]) > MAO_PARADA:
                        aberta_desde, ponto = agora, (x, y)
                    elif agora - aberta_desde > MAO_ABERTA_S and agora - ultimo_esc > ESPERA_ESC_S:
                        self._esc()
                        ultimo_esc, aberta_desde = agora, None
                else:
                    aberta_desde = None
                self.estado.update(mao=True, pinca=fechada, modo="arrastando" if fechada else "cursor")
        except Exception as e:
            self.estado["erro"] = str(e)
            print("   Gestos:", e)
        finally:
            self._soltar()
            if cap is not None:
                cap.release()
            self.estado.update(ligado=False, mao=False, pinca=False, modo="desligado")


def foto(camera):
    """Um quadro da câmera em JPEG (base64), para a prévia dos Ajustes. Liga e desliga a câmera na hora."""
    import base64, cv2
    cap = cv2.VideoCapture(camera, cv2.CAP_DSHOW)
    try:
        if not cap.isOpened():
            return None
        for _ in range(8):  # os primeiros quadros saem escuros enquanto a câmera ajusta a exposição
            ok, q = cap.read()
        if not ok:
            return None
        if q.mean() < 4:  # ex.: a câmera virtual do NVIDIA Broadcast só manda preto para o OpenCV
            return "preta"
        q = cv2.resize(cv2.flip(q, 1), (320, round(320 * q.shape[0] / q.shape[1])))
        return "data:image/jpeg;base64," + base64.b64encode(cv2.imencode(".jpg", q)[1]).decode()
    finally:
        cap.release()


def cameras():
    """Nomes das câmeras na ordem do DirectShow, a mesma em que o OpenCV (CAP_DSHOW) numera: o nome da posição i
    é a câmera i. (O Gerenciador de Dispositivos lista em outra ordem e inclui câmeras infravermelhas que o
    DirectShow não abre: a lista antiga trocava os nomes.)"""
    import ctypes
    from ctypes import POINTER, byref, c_void_p, c_ulong, c_wchar_p, c_long, WINFUNCTYPE
    ole, aut = ctypes.OleDLL("ole32"), ctypes.WinDLL("oleaut32")

    class GUID(ctypes.Structure):
        _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort), ("d", ctypes.c_ubyte * 8)]

    def guid(t):
        g = GUID()
        ole.CLSIDFromString(c_wchar_p(t), byref(g))
        return g

    def chamar(obj, i, *args, tipos=()):  # método i da vtable de um objeto COM
        vt = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
        return WINFUNCTYPE(c_long, c_void_p, *tipos)(vt[i])(obj, *args)

    iniciou = ctypes.windll.ole32.CoInitializeEx(None, 0) in (0, 1)  # a thread pode já ter COM (pywebview): segue
    nomes = []
    try:
        dev, enum = c_void_p(), c_void_p()
        ole.CoCreateInstance(byref(guid("{62BE5D10-60EB-11d0-BD3B-00A0C911CE86}")), None, 1,
                             byref(guid("{29840822-5B84-11D0-BD3B-00A0C911CE86}")), byref(dev))
        hr = chamar(dev, 3, byref(guid("{860BB310-5D01-11d0-BD3B-00A0C911CE86}")), byref(enum), 0,
                    tipos=(c_void_p, c_void_p, c_ulong))  # CreateClassEnumerator(câmeras)
        if hr == 0 and enum.value:
            iid_bag = guid("{55272A00-42CB-11CE-8135-00AA004BB851}")
            while True:
                mon, n = c_void_p(), c_ulong()
                if chamar(enum, 3, 1, byref(mon), byref(n), tipos=(c_ulong, c_void_p, c_void_p)) != 0 or not n.value:
                    break
                bag, var = c_void_p(), (ctypes.c_byte * 24)()
                nome = "Câmera sem nome"
                if chamar(mon, 9, None, None, byref(iid_bag), byref(bag), tipos=(c_void_p, c_void_p, c_void_p, c_void_p)) == 0:
                    if chamar(bag, 3, c_wchar_p("FriendlyName"), var, None, tipos=(c_wchar_p, c_void_p, c_void_p)) == 0:
                        nome = c_wchar_p.from_buffer(var, 8).value or nome  # VARIANT com BSTR no deslocamento 8
                        aut.VariantClear(var)
                    chamar(bag, 2)  # Release
                nomes.append(nome)
                chamar(mon, 2)
            chamar(enum, 2)
        chamar(dev, 2)
    except OSError:
        pass
    finally:
        if iniciou:
            ctypes.windll.ole32.CoUninitialize()
    return nomes
