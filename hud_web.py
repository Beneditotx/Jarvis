"""HUD em HTML/CSS (Edge WebView2): animações a 60 quadros/s feitas pela placa de vídeo, quase sem CPU.

Janela sólida (sem transparência) recortada no formato do que está à mostra: só o orbe; orbe + roda de
comandos (mouse no orbe); + painel de hardware (opção Monitoramento). Fora do recorte não existe janela,
então os cliques vão direto para o que estiver atrás. O visual fica em hud_web.html.
O pywebview exige a thread principal: o jarvis.py roda a voz numa thread e chama rodar_janelas().
Mesma interface do hud.HUD (estado, cerebro, sens, mostrar/esconder/alternar, atalho global).
"""
import collections, ctypes, ctypes.wintypes as wt, json, math, os, queue, re, threading, time
from pathlib import Path

import webview

import hud

# identidade própria na barra de tarefas (senão o Windows agrupa e mostra o ícone do Python)
ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Jarvis.AssistenteDeVoz")


def _por_icone(titulo):
    """Troca o ícone genérico da janela pelo jarvis.ico (barra de título, barra de tarefas e Alt+Tab)."""
    hwnd = ctypes.windll.user32.FindWindowW(None, titulo)
    arq = Path(__file__).resolve().parent / "jarvis.ico"
    if not hwnd or not arq.exists():
        return
    for tipo, tam in ((1, 32), (0, 16)):  # ICON_BIG, ICON_SMALL
        h = ctypes.windll.user32.LoadImageW(None, str(arq), 1, tam, tam, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
        ctypes.windll.user32.SendMessageW(hwnd, 0x80, tipo, h)  # WM_SETICON

def _trazer_para_frente(titulo, espera=0.3):
    """Põe a janela acima das outras e com o foco (Esc funciona). Aberta por voz, o Windows não deixa o Jarvis
    roubar o foco e ela nascia atrás do app da frente: o truque do 'sempre no topo' liga e desliga só para subir,
    e prender a fila de entrada à do app da frente libera o SetForegroundWindow."""
    time.sleep(espera)  # o pywebview ainda está pondo a janela em tela cheia
    u32 = ctypes.windll.user32
    h = u32.FindWindowW(None, titulo)
    if not h:
        return
    u32.SetWindowPos(h, -1, 0, 0, 0, 0, 0x0001 | 0x0002)  # HWND_TOPMOST, NOSIZE | NOMOVE
    u32.SetWindowPos(h, -2, 0, 0, 0, 0, 0x0001 | 0x0002)  # HWND_NOTOPMOST: continua acima, sem ficar preso no topo
    frente = u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), None)
    minha = ctypes.windll.kernel32.GetCurrentThreadId()
    ligou = frente != minha and u32.AttachThreadInput(minha, frente, True)
    u32.SetForegroundWindow(h)
    u32.BringWindowToTop(h)
    if ligou:
        u32.AttachThreadInput(minha, frente, False)


PASTA = Path(__file__).resolve().parent
HTML = PASTA / "hud_web.html"
TITULO, TITULO_FPS = "Jarvis HUD", "Jarvis FPS"
PRONTO = threading.Event()  # avisa a thread principal que já existe janela para abrir
BASE_W, BASE_H = 640, 340   # área do desenho: orbe/roda (340x340) + painel à direita
ORBE, R_ORBE, R_RODA = (170, 170), 74, 163
PAINEL = (330, 22, 634, 318)  # retângulo do painel de hardware
FRASES = {  # botões da roda que viram um pedido para a IA, como se fossem falados
    "diagnostico": "Como está o meu PC agora?", "clima": "Como está o clima hoje?",
    "noticias": "Quais são as principais notícias de hoje?", "lembretes": "Quais são os meus lembretes?",
    "jogo": "Ative o modo jogo."}
FUNDO = "#06080c"  # preto vidro (roda, pílula e dock)
OVERLAY_W, OVERLAY_H = 256, 156  # hud_overlay.html (overlay do jogo)
u32, gdi = ctypes.windll.user32, ctypes.windll.gdi32
u32.MonitorFromWindow.restype = u32.MonitorFromPoint.restype = ctypes.c_void_p  # HMONITOR (64 bits)
u32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
u32.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
u32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
# sem isto o -1/-2 (HWND_TOPMOST/NOTOPMOST) ia como inteiro de 32 bits e o Windows ignorava: a janela não subia
u32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
ICONE = PASTA / "jarvis.ico"
ATIVOS = {"ouvindo", "pensando", "falando", "carregando", "iniciando"}  # estados que trazem o HUD à frente
TITULO_NOTCH, TITULO_AJ = "Jarvis Notch", "Ajustes do Jarvis"
TITULO_LAUNCH, TITULO_DOCK = "Apps do Jarvis", "Dock do Jarvis"
TITULOS_HW = {"sensores": "Sensores do Jarvis", "bench": "Benchmark do Jarvis"}
TITULO_WA = "WhatsApp do Jarvis"
# o que a página do WhatsApp Web mostra agora; os seletores seguem os ícones dela (mudam às vezes: vale rever se falhar)
WA_ESTADO = """(() => {
  if (document.querySelector('canvas[aria-label]')) return 'qr';
  const d = document.querySelector('div[role="dialog"]');
  if (d && /inv[aá]lido|invalid/i.test(d.innerText)) return 'invalido';
  if (document.querySelector('span[data-icon="send"], span[data-icon="wds-ic-send-filled"], button[aria-label="Enviar"], button[aria-label="Send"]')) return 'pronto';
  return 'carregando';
})()"""
WA_ENVIAR = """(() => {
  const b = document.querySelector('span[data-icon="send"], span[data-icon="wds-ic-send-filled"], button[aria-label="Enviar"], button[aria-label="Send"]');
  if (!b) return false;
  (b.closest('button') || b).click();
  return true;
})()"""
WA_SAIU = """(() => {
  const caixa = document.querySelector('footer [contenteditable="true"]');
  return !!caixa && !caixa.innerText.trim() && !document.querySelector('#main span[data-icon="msg-time"]');
})()"""
TITULO_HOLO = "Jarvis Holodesk"
TITULO_CENTRO = "Jarvis Centro {}"  # uma janela por monitor além do principal


def _monitores():
    """[(esquerda, topo, direita, baixo, principal)] de cada monitor, em pixels de tela."""
    lista = []

    @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
    def cada(h, _dc, _r, _p):
        info = (ctypes.c_long * 10)(40)  # MONITORINFO: cbSize, rcMonitor(4), rcWork(4), dwFlags
        u32.GetMonitorInfoW(h, info)
        lista.append((info[1], info[2], info[3], info[4], bool(info[9] & 1)))
        return 1
    u32.EnumDisplayMonitors(None, None, cada, None)
    return lista


def _fator_tela():
    """(escala do Windows, aumento pelo tamanho do monitor principal): 1080p = 1, 1440p = 1,33, 4K a 100% = 2.
    Sem o segundo, a pílula e os ajustes ficavam minúsculos e serrilhados em monitores grandes (ex.: ultrawide)."""
    dpi = u32.GetDpiForSystem() / 96
    return dpi, max(1.0, u32.GetSystemMetrics(1) / dpi / 1080)  # altura física / escala = altura lógica


def _fator_pilula(ajuste=1.0):
    """Pixels de tela por pixel do desenho da pílula, pelo monitor principal: acompanha a altura em pixels
    (resolução e escala do Windows) e corrige pelo tamanho físico. Tela pequena (notebook, vista de perto) fica
    um pouco maior para dar para ler; tela grande (vista de longe) um pouco menor."""
    dc = u32.GetDC(0)
    mm = gdi.GetDeviceCaps(dc, 6)  # VERTSIZE: altura física em mm (vem do EDID do monitor)
    u32.ReleaseDC(0, dc)
    fisico = min(1.3, max(0.85, (300 / mm) ** 0.5)) if mm > 50 else 1.0  # sem EDID o driver devolve 0
    return max(0.5, u32.GetSystemMetrics(1) / 1080 * 0.75 * fisico * float(ajuste))


def _sem_mica(hwnd):
    """O pywebview liga o fundo Mica no tema escuro; o Windows o pinta cinza no retângulo todo, ignorando o recorte."""
    if not hwnd:
        return
    v = ctypes.c_int()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 38, ctypes.byref(v), 4)  # DWMWA_SYSTEMBACKDROP_TYPE
    if v.value != 1:
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 38, ctypes.byref(ctypes.c_int(1)), 4)  # 1 = nenhum
NOTCH_W, NOTCH_H = 920, 40                  # janela da pílula (pixels do desenho); o recorte mostra só a pílula
PILULA = {False: (150, 30), True: (372, 38), "wa": (900, 38)}  # "wa": esticada, com o WhatsApp embaixo
PILULA["ilha"] = (780, 450)  # Ilha do Jarvis aberta (abas)
ILHA_JANELA_H = 484  # no modo Ilha a janela da pílula já nasce alta: o recorte mostra só o estado atual
MARGEM_ILHA, RAIO_ILHA = 12, 24  # a Ilha aberta flutua 12 px abaixo do topo, com os 4 cantos redondos (sobra embaixo: sombra)
COR_PILULA = (6, 8, 12)  # preto vidro da pílula (o mesmo #06080c da página): o anel suave da borda usa esta cor
BORDA_VIDRO = (255, 255, 255, 0.08)  # a linha fina e clara da borda (pílula, dock e Ilha no tema escuro)
DOCK_W, DOCK_RAIO, COR_DOCK = {False: 76, True: 196}, 18, COR_PILULA  # dock: só ícones / com os nomes; o mesmo preto vidro
WA_H = 720  # altura do WhatsApp embaixo da pílula (pixels do desenho)
# logado, o WhatsApp Web põe lista e conversa lado a lado e precisa de ~880 px: com menos, o chat saía cortado.
# Onde a janela for mais estreita (tela pequena), diminui o zoom da página até caber
WA_CABER = "document.documentElement.style.zoom = Math.min(1, innerWidth / 880)"  # (largura, altura): fechada / aberta
CAMPOS_AJ = {"como_te_chamar", "cidade", "modo", "cerebro_online", "modelo_ia", "voz_elevenlabs", "voz_online", "velocidade_da_voz",
             "microfone", "alto_falante", "sensibilidade_hey_jarvis", "sensibilidade_interromper",
             "silencio_para_terminar", "interromper_falando", "telegram_responder_em_audio", "telegram_lembretes", "segundos_de_conversa_aberta", "usar_gpu_na_fala", "hud_notch", "hud_escala", "hud_pilula",
             "hud_posicao", "hud_atalho", "modo_jogo_automatico", "modo_jogo_tela_cheia", "overlay_fps", "jogos",
             "rotinas", "bom_dia", "avisos_bateria", "avisos_temperatura", "limite_temp_cpu", "limite_temp_gpu",
             "acoes_bloqueadas", "acoes_confirmar", "camera_gestos", "interface_nova", "abaixar_musica", "falas_no_log", "cofre_hello"}
SEGURANCA = {"acoes_bloqueadas", "acoes_confirmar"}
NOMES_IA = {"qwen3:4b-instruct": "Qwen 3 4B (recomendado)", "qwen3.5:9b": "Qwen 3.5 9B (mais lento)",
            "nemotron-3-nano:4b": "NVIDIA Nemotron 3 Nano 4B (erra mais ferramentas)"}  # valem na hora, sem reiniciar


# ações rápidas da interface nova: o pedido vai para a IA com a instrução do modo (pesquisar usa a web, analisar a tela)
MODOS_ACAO = {"imagem": "Crie uma imagem: {t}", "video": "Crie um vídeo: {t}", "pesquisar": "Pesquise na internet e me responda: {t}", "analisar": "Olhe a minha tela e analise: {t}",
              "escrever": "Escreva este texto, pronto para usar: {t}", "resumir": "Resuma de forma curta e clara: {t}",
              "traduzir": "Traduza: {t}", "programar": "Me ajude com programação, direto ao ponto: {t}",
              "aprender": "Me explique passo a passo, como um professor: {t}", "ideias": "Me dê ideias práticas sobre: {t}"}


class _ApiHolo:  # holodesk.html e interface.html
    def __init__(self, hud_):
        self._hud = hud_

    def enviar(self, texto, modo=None):  # chat digitado: entra como se tivesse sido falado
        texto = str(texto).strip()[:4000]
        if texto:
            molde = MODOS_ACAO.get(str(modo or ""))
            self._hud.comandos.put(molde.format(t=texto) if molde else texto)

    def ouvir(self):
        self._hud.pedido_ouvir = True

    def parar(self):  # Esc ou o microfone de novo: para de ouvir e de falar
        self._hud.pedido_parar = True

    def fechar(self):  # Esc ou mão aberta: com o Centro de Comando aberto, fecha os monitores extras também
        if self._hud._laterais:
            self._hud.centro("encerrar")
        else:
            self._hud.holodesk("desativar")

    def comando(self, nome):
        return self._hud._comando(str(nome))

    def abrir_midia(self, uri):  # clique numa imagem criada: só abre o que o gerador salvou (Imagens/Vídeos\Jarvis)
        from urllib.request import url2pathname
        p = Path(url2pathname(str(uri).removeprefix("file:")))
        if p.suffix.lower() in (".jpg", ".mp4") and p.parent.name == "Jarvis" and p.is_file():
            os.startfile(p)

    def ficha(self):
        return self._hud.sens.ficha()

    def lembretes(self):
        lem = getattr(self._hud, "lembretes", None)
        if not lem:
            return []
        with lem.trava:
            itens = sorted(lem.itens, key=lambda i: i["quando"])
        return [[i["quando"][8:10] + "/" + i["quando"][5:7] + " " + i["quando"][11:16], i["texto"]] for i in itens]


POSICOES = PASTA / "janelas.json"  # onde o usuário deixou cada janela (local, fora do Git)


def _posicao(titulo, w, h, padrao="centro"):
    """(x, y) em que a janela abre: onde foi deixada da última vez, se ainda cai numa tela; senão o padrão
    ("esquerda"/"direita" do meio da tela principal, para Sensores e Benchmark não abrirem um em cima do outro)."""
    try:
        x, y = json.loads(POSICOES.read_text(encoding="utf-8"))[titulo]
        if u32.MonitorFromPoint(wt.POINT(x + w // 2, y + 20), 0):  # MONITOR_DEFAULTTONULL: monitor desligado = None
            return x, y
    except (OSError, ValueError, KeyError, TypeError):
        pass
    lw, lh = u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)
    y = max(0, (lh - h) // 2)
    return {"esquerda": (max(0, lw // 2 - w - 8), y), "direita": (min(lw - w, lw // 2 + 8), y)}.get(
        padrao, ((lw - w) // 2, y))


def _guardar_posicao(titulo):
    h = u32.FindWindowW(None, titulo)
    r = wt.RECT()
    if not h or u32.IsIconic(h) or u32.IsZoomed(h) or not u32.GetWindowRect(h, ctypes.byref(r)):
        return  # minimizada/maximizada não é "onde ela fica"
    try:
        tudo = json.loads(POSICOES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        tudo = {}
    tudo[titulo] = [r.left, r.top]
    POSICOES.write_text(json.dumps(tudo, ensure_ascii=False), encoding="utf-8")


class _Api:  # o que o HTML pode chamar: window.pywebview.api.<método>
    def __init__(self, hud_):
        self._hud = hud_

    def comando(self, nome):
        return self._hud._comando(str(nome))

    def forma(self, roda, painel):
        self._hud._forma(bool(roda), bool(painel))

    def ficha(self):  # vista CPU/GPU/memória/placa do painel
        return self._hud.sens.ficha()

    def passou(self, sim):  # mouse sobre a pílula
        self._hud._mouse_notch = bool(sim)

    # ---------- conversor (roda do HUD e aba dos ajustes) ----------
    def _janela(self):
        return self._hud.janela

    def escolher_arquivos(self):
        import webview
        r = self._janela().create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True)
        import conversor
        return [[str(p), Path(p).name, conversor.formatos(p)] for p in (r or [])]

    def converter(self, caminho, formato):
        import conversor
        ultimo = [-1]

        def progresso(f):  # manda para a barra do HTML só quando muda 1%
            pct = int(f * 100)
            if pct != ultimo[0]:
                ultimo[0] = pct
                try:
                    self._janela().evaluate_js(f"window.progresso && progresso({pct})")  # a janela de ajustes não tem barra
                except Exception:
                    pass
        try:
            return {"ok": True, "msg": f"Pronto: {conversor.converter(caminho, formato, progresso).name}"}
        except Exception as e:  # ValueError explica o motivo; o resto é falha inesperada
            return {"ok": False, "msg": f"Não deu: {e}"}


def _contagem(agendada):
    """("desligar", instante) -> ["desligar", segundos que faltam] enquanto não chegou a hora."""
    if agendada and agendada[1] > time.time():
        return [agendada[0], round(agendada[1] - time.time())]
    return None


ENERGIA_ILHA = {"suspender", "bloquear", "reiniciar", "sair", "desligar"}


class _ApiIlha(_Api):
    """Ilha, Launchpad e Dock. Além do comando() de sempre (que só aceita os nomes conhecidos de _comando), só isto."""
    def _janela(self):  # o diálogo de arquivos do conversor nasce da Ilha (a janela do HUD pode estar escondida)
        return self._hud.notch

    def expandir(self, sim):
        self._hud.ilha_expandir(sim is True)

    def launchpad(self, abrir):
        threading.Thread(target=self._hud.abrir_launchpad, args=(abrir is True,), daemon=True).start()

    def dock(self):
        threading.Thread(target=self._hud.alternar_dock, daemon=True).start()

    def dock_rotulos(self, sim):
        self._hud.dock_rotulos(sim is True)

    def metricas(self):
        """Só leitura. Valores que o PC não dá ficam None (a página mostra "indisponível")."""
        import psutil
        l = self._hud.sens.leitura()
        g = l.get("gpu") or {}
        try:
            d = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
            disco = (d.used / 2 ** 30, d.total / 2 ** 30)
        except OSError:
            disco = (None, None)
        return {"cpu": l["cpu"], "cpu_temp": l["cpu_temp"], "ram": l["ram"], "ram_total": l["ram_total"],
                "gpu": g.get("uso"), "vram": g.get("vram"), "vram_total": g.get("vram_total"), "gpu_temp": g.get("temp"),
                "disco": disco[0], "disco_total": disco[1], "bateria": l["bateria"],
                "rede_d": l["rede_d"], "rede_u": l["rede_u"]}

    def enviar(self, texto):  # campo de texto: entra como o chat da interface nova (fila do jarvis.py)
        texto = str(texto).strip()[:4000]
        if texto:
            self._hud.comandos.put(texto)

    def responder_confirmacao(self, sim):
        """Sim/Não da confirmação: vira a mesma resposta que seria falada, e o resolver_pendente decide.
        Sem confirmação pendente não faz nada (um clique atrasado não vira um "sim" solto para a IA)."""
        fer = getattr(self._hud, "fer", None)
        if fer and fer.pendente and time.time() < fer.pendente[2]:
            self._hud.comandos.put("sim" if sim is True else "não")

    def atender_lembrete(self, minutos):
        """OK ou +5 min no lembrete que está apitando: direto, vale até no modo jogo (com a IA fora da memória)."""
        lem = getattr(self._hud, "lembretes", None)
        if lem:
            lem.atender(5 if minutos == 5 else 0)

    def ouvir(self):
        self._hud.pedido_ouvir = True

    def parar(self):  # para de ouvir e de falar (o mesmo Esc da interface nova)
        self._hud.pedido_parar = True

    def nova_conversa(self):
        cer = getattr(self._hud, "cer", None)
        for campo in ("hist", "historico"):
            if isinstance(getattr(cer, campo, None), list):
                setattr(cer, campo, [])
        self._hud.ultima_fala = self._hud.voce = None

    def ditado(self, ligar):
        fer = getattr(self._hud, "fer", None)
        if fer:
            fer.ditando = ligar is True
            if fer.ditando:
                self._hud.pedido_ouvir = True

    # ---------- Central e Mídia (Fase C) ----------
    def midia(self):
        import central
        return central.midia()

    def midia_comando(self, acao):
        import central
        central.midia_comando(str(acao))  # só anterior, tocar_pausar e próxima (lista em central.TECLAS)

    def central(self):
        import central
        return {"volume": central.volume(), "rede": central.rede()}

    def volume(self, nivel=None, mudo=None):
        import central
        return central.volume(nivel=float(nivel) if isinstance(nivel, (int, float)) else None,
                              mudo=mudo if isinstance(mudo, bool) else None)

    def energia(self, acao):
        """Só cria a pergunta: quem executa é o "sim" pelo resolver_pendente, como na voz. Nunca executa direto."""
        fer = getattr(self._hud, "fer", None)
        if acao not in ENERGIA_ILHA or not fer:
            return "Indisponível."
        if acao == "bloquear":  # bloquear_tela não costuma pedir confirmação; pela Ilha pede, como o resto da energia
            fer.pendente, fer.pergunta = ("bloquear_tela", {}, time.time() + 40), "Confirma que devo bloquear a tela?"
            return ""
        r = fer.executar("energia", {"acao": acao})
        return "" if r.startswith("CONFIRMAR") else r

    def tinta(self, cor, alfa):
        """Tema ou opacidade nova: o anel da borda usa a mesma tinta do vidro ("#rrggbb" e 0-1, conferidos)."""
        import re
        if isinstance(cor, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", cor) and isinstance(alfa, (int, float)):
            self._hud.tinta_ilha = (tuple(int(cor[i:i + 2], 16) for i in (1, 3, 5)), max(0.0, min(1.0, float(alfa))))

    def cancelar_energia(self):
        fer = getattr(self._hud, "fer", None)
        return fer.cancelar_desligamento() if fer else ""

    @staticmethod
    def _gravar_config(chave, valor):
        arq = PASTA / "config.json"
        cfg = json.loads(arq.read_text(encoding="utf-8"))
        cfg[chave] = valor
        tmp = arq.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, arq)  # troca de uma vez: nunca fica um config.json pela metade

    # ---------- Aparência (Fase E): salva no config.json, valores conferidos aqui ----------
    TEMAS = {"meia-noite", "aurora", "esmeralda", "claro", "ambar", "oceano"}

    def aparencia_salva(self):
        h = self._hud
        return {**h.cfg_vivo.get("ilha_aparencia", {}), "dock": h.cfg_vivo.get("ilha_dock_lado", "direita")}

    def aparencia(self, ap):
        if not isinstance(ap, dict):
            return False
        h, velho = self._hud, self._hud.cfg_vivo.get("ilha_dock_lado", "direita")
        opac = ap.get("opacidade")
        novo = {"tema": ap.get("tema") if ap.get("tema") in self.TEMAS else "meia-noite",
                "opacidade": int(opac) if isinstance(opac, (int, float)) and 40 <= opac <= 100 else 68,
                "movimento": ap.get("movimento") is not False, "vidro": ap.get("vidro") is not False,
                "dev": ap.get("dev") is True}
        dock = "esquerda" if ap.get("dock") == "esquerda" else "direita"
        h.cfg_vivo["ilha_aparencia"], h.cfg_vivo["ilha_dock_lado"] = novo, dock
        self._gravar_config("ilha_aparencia", novo)
        self._gravar_config("ilha_dock_lado", dock)
        if novo["vidro"] and h._ilha_aberta and not getattr(h, "_vidro_vivo", False):
            h.ilha_expandir(True)  # religa a foto do fundo
        if dock != velho and h.dock:
            def trocar_lado():
                h.alternar_dock()
                h.alternar_dock()
            threading.Thread(target=trocar_lado, daemon=True).start()
        return True

    def voltar_para_esfera(self):
        """Volta atrás: interface_modo = "esfera" no config; vale ao reiniciar."""
        self._gravar_config("interface_modo", "esfera")
        return "Pronto: reinicie o Jarvis para voltar à pílula de antes."

    # ---------- Launchpad (Fase D): a página só conhece números; o AppID fica aqui ----------
    JARVIS_APPS = {"j:ajustes": ("Ajustes do Jarvis", "ajustes"), "j:sensores": ("Hardware", "sensores"),
                   "j:holodesk": ("Holodesk", "holodesk"), "j:esfera": ("Esfera", "abrir"), "j:notas": ("Notas do Jarvis", None)}

    def apps(self):
        import apps
        fer, h = getattr(self._hud, "fer", None), self._hud
        if not fer:
            return []
        h.apps_lista = apps.listar(fer._lista_apps())
        fixos = set(h.cfg_vivo.get("launchpad_apps_fixados", []))
        lista = [{"id": i, "nome": n, "cat": apps.categoria(n), "fixo": n in fixos} for i, (n, _) in enumerate(h.apps_lista)]
        return lista + [{"id": k, "nome": n, "cat": "Projeto", "fixo": False} for k, (n, _) in self.JARVIS_APPS.items()]

    def _app(self, i):
        lista = getattr(self._hud, "apps_lista", [])
        return lista[i] if isinstance(i, int) and not isinstance(i, bool) and 0 <= i < len(lista) else None

    def icones(self, ids):
        import apps
        r = {}
        for i in list(ids)[:24]:
            app = self._app(i)
            if app:
                try:
                    r[i] = apps.icone_cache(app[1])
                except Exception:
                    r[i] = None
        return r

    def abrir_app(self, i):
        import apps
        if i in self.JARVIS_APPS:
            cmd = self.JARVIS_APPS[i][1]
            if cmd:
                self._hud._comando(cmd)
            else:
                pasta = getattr(getattr(self._hud, "fer", None), "notas", None)
                if pasta:
                    pasta.mkdir(parents=True, exist_ok=True)
                    os.startfile(pasta)
        elif self._app(i):
            apps.abrir(self._app(i)[1])
        else:
            return False
        threading.Thread(target=self._hud.abrir_launchpad, args=(False,), daemon=True).start()
        return True

    # ---------- Ferramentas rápidas (Fase D) ----------
    def ferramenta(self, nome):
        """Lista fechada. O texto do OCR e a área de transferência são dados: só aparecem ou vão para a IA como
        pedido de leitura (area_transferencia marca "leu de fora", e ações sensíveis passam a pedir confirmação)."""
        import tela
        if nome in ("ocr", "captura"):
            img = tela.recorte()
            if img is None:
                return {"erro": "Recorte cancelado."}
            if nome == "captura":
                return {"ok": "Recorte copiado: é só colar (Ctrl+V) onde quiser."}
            texto = tela.ocr_imagem(img)
            if not texto:
                return {"erro": "Não achei texto no recorte."}
            tela.copiar_clipboard(texto)
            return {"texto": texto[:4000]}
        if nome == "cor":
            cor = tela.cor_no_cursor()
            if not cor:
                return {"erro": "Não peguei a cor (aperte Ctrl com o mouse em cima dela)."}
            tela.copiar_clipboard(cor)
            return {"cor": cor}
        fer = getattr(self._hud, "fer", None)
        if nome == "pomodoro" and fer:
            return {"ok": fer._rodar("criar_lembrete", {"texto": "Pomodoro: hora de uma pausa", "em_minutos": 25})}
        if nome == "texto_copiado":
            self._hud.comandos.put("Leia a área de transferência e me diga em poucas frases do que se trata.")
            return {"ok": "Pedi ao Jarvis para ler o texto copiado."}
        return {"erro": "Indisponível."}

    def nota(self, texto):
        texto, fer = str(texto).strip()[:4000], getattr(self._hud, "fer", None)
        if not texto or not fer:
            return "Nada para salvar."
        return fer._rodar("escrever_nota", {"titulo": "Notas rápidas", "texto": time.strftime("[%d/%m %H:%M] ") + texto,
                                             "modo": "adicionar"})

    def fixar(self, i):
        app = self._app(i)
        if not app:
            return None
        fixos = list(self._hud.cfg_vivo.get("launchpad_apps_fixados", []))
        fixos.remove(app[0]) if app[0] in fixos else fixos.append(app[0])
        self._hud.cfg_vivo["launchpad_apps_fixados"] = fixos
        self._gravar_config("launchpad_apps_fixados", fixos)
        return app[0] in fixos


class _ApiAjustes(_Api):  # janela de ajustes
    TITULO = TITULO_AJ

    def _janela(self):
        return self._hud.ajustes

    def arrastar(self):
        """Barra de título própria: a janela segue o cursor até o botão ser solto. O arraste do pywebview
        (pywebview-drag-region) passava cada movimento pelo JS e pulava com o zoom da página; o WM_NCLBUTTONDOWN
        do Windows não funciona porque o WebView2 segura o mouse."""
        h = u32.FindWindowW(None, self.TITULO)
        if not h or u32.IsZoomed(h):
            return
        botao = 2 if u32.GetSystemMetrics(23) else 1  # SM_SWAPBUTTON: canhoto troca os botões
        p0, p, r = wt.POINT(), wt.POINT(), wt.RECT()
        u32.GetCursorPos(ctypes.byref(p0))
        u32.GetWindowRect(h, ctypes.byref(r))
        while u32.GetAsyncKeyState(botao) & 0x8000:
            u32.GetCursorPos(ctypes.byref(p))
            u32.SetWindowPos(h, 0, r.left + p.x - p0.x, r.top + p.y - p0.y, 0, 0, 0x0001 | 0x0004 | 0x0010)
            time.sleep(0.008)  # NOSIZE | NOZORDER | NOACTIVATE
        _guardar_posicao(self.TITULO)

    def janela(self, acao):  # barra de título própria: devolve se ficou maximizada
        j = self._janela()
        if acao == "minimizar":
            j.minimize()
        elif acao == "fechar":
            j.destroy()
        elif acao == "maximizar":
            self._max = not getattr(self, "_max", False)
            j.maximize() if self._max else j.restore()
        return getattr(self, "_max", False)

    def dados(self):
        import sounddevice as sd
        mme = [i for i, h in enumerate(sd.query_hostapis()) if h["name"] == "MME"]
        ent, sai = [[None, "Padrão do Windows"]], [[None, "Padrão do Windows"]]
        for d in sd.query_devices():
            if d["hostapi"] in mme and "Mapeador" not in d["name"]:
                nome = f"{d['name']} MME"
                (ent if d["max_input_channels"] else sai).append([nome, d["name"]])
        cfg = json.loads((PASTA / "config.json").read_text(encoding="utf-8"))
        for k, v in (("hud_notch", True), ("overlay_fps", True), ("interromper_falando", True), ("telegram_responder_em_audio", True), ("telegram_lembretes", True),
                     ("bom_dia", True), ("abaixar_musica", True), ("falas_no_log", False), ("cofre_hello", False), ("avisos_bateria", True), ("avisos_temperatura", True),
                     ("limite_temp_cpu", 95), ("limite_temp_gpu", 87), ("camera_gestos", 0), ("interface_nova", True)):
            cfg.setdefault(k, v)
        for lista, k in ((ent, "microfone"), (sai, "alto_falante")):  # mantém o atual mesmo se desconectado
            if cfg.get(k) and all(cfg[k] != n for n, _ in lista):
                lista.append([cfg[k], f"{cfg[k]} (desconectado)"])
        cfg.pop("contatos", None)
        try:  # os números ficam num arquivo próprio, criptografado; o config é texto puro
            from mensagens import _contatos
            cfg["contatos"] = [f"{n}: {t}" for n, t in _contatos(PASTA).items()]
        except (OSError, ValueError):
            pass  # ilegível: sem a lista na tela, salvar os Ajustes não apaga nada
        from ferramentas import ESQUEMAS
        acoes = [[e["function"]["name"], e["function"]["name"].replace("_", " ").capitalize(),
                  e["function"]["description"][:90]] for e in ESQUEMAS]
        cfg.setdefault("acoes_bloqueadas", [])
        cfg.setdefault("acoes_confirmar", [])
        import gestos
        nomes = gestos.cameras()
        cams = [[i, f"{i + 1}. {nomes[i]}" if i < len(nomes) else f"Câmera {i + 1}"]
                for i in range(max(len(nomes), cfg["camera_gestos"] + 1, 1))]
        ias = [[m, NOMES_IA.get(m, m)] for m in cfg.get("modelos_locais") or [cfg.get("modelo_ia")]]
        return {"cfg": cfg, "mics": ent, "saidas": sai, "acoes": acoes, "cameras": cams, "nomes_cameras": nomes,
                "ias": ias}

    def foto_camera(self, i):
        """Prévia de um quadro (não grava nada). Com os gestos ligados a câmera está ocupada."""
        g = self._hud.gestos
        if g and g.ligado:
            return {"erro": "Desligue os gestos para ver a prévia."}
        import gestos
        img = gestos.foto(int(i))
        if img == "preta":
            return {"erro": f"A câmera {int(i) + 1} só manda imagem preta para o Jarvis. Escolha outra."}
        return {"img": img} if img else {"erro": f"A câmera {int(i) + 1} não mandou imagem."}

    def salvar(self, novos, reiniciar):
        arq = PASTA / "config.json"
        cfg = json.loads(arq.read_text(encoding="utf-8"))
        contatos, novos = dict(novos).get("contatos"), {k: v for k, v in dict(novos).items() if k in CAMPOS_AJ}
        if isinstance(contatos, list):
            ruins = [l for l in contatos if not re.fullmatch(r"[^:]+:[\s\d()+-]{8,}", l)]
            if ruins:
                return f"Não salvei. Contato inválido: \"{ruins[0][:40]}\". Use Nome: +55 11 91234-5678."
            import cofre
            certos = {n.strip(): t.strip() for n, t in (l.split(":", 1) for l in contatos)}
            from mensagens import _contatos
            if certos != _contatos(PASTA):
                cofre.gravar(PASTA / "contatos.json", json.dumps(certos, ensure_ascii=False))
        cfg.update(novos)
        arq.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        self._hud.cfg_vivo.update({k: list(v) for k, v in novos.items() if k in SEGURANCA})
        for k in ("hud_pilula", "camera_gestos", "interface_nova"):  # a pílula muda de tamanho na hora; a câmera vale no próximo "ativar gestos"
            if k in novos:
                self._hud.cfg_vivo[k] = novos[k]
        if reiniciar:
            threading.Timer(0.3, self._hud._sair, kwargs={"reiniciar": True}).start()
            return "Salvo. Reiniciando o Jarvis..."
        return "Salvo. Reinicie o Jarvis para aplicar (a aba Segurança já vale agora)."

    def conferir_arquivos(self, confiar):
        import hello
        if confiar is True:
            hello.confiar()
            return "Registrado: estes arquivos passam a ser os certos."
        mudou = hello.conferir()
        return ("Não deu para conferir: o cofre está trancado." if mudou is None else
                "Mudaram: " + ", ".join(mudou) if mudou else "Nenhum arquivo mudou.")

    # ---------- histórico e conversor ----------
    def abrir_historico(self):
        arq = PASTA / "jarvis.acoes.log"
        if not arq.exists():
            return ""
        import cofre  # criptografado no disco: só aparece aqui, na janela
        try:
            return "\n".join(reversed(cofre.ler_linhas(arq, 300)))
        except OSError as e:
            return f"Não consegui abrir: {e}"


    def tabela_conversao(self):
        import conversor
        return conversor.tabela()

    def abrir_pasta(self, caminho):
        p = Path(caminho).parent
        if p.is_dir():
            os.startfile(p)


class _ApiHardware(_ApiAjustes):  # janelas de sensores e de benchmark (a mesma hardware.html; modo() escolhe a parte)
    def __init__(self, hud, aba):
        super().__init__(hud)
        self._aba, self.TITULO = aba, TITULOS_HW[aba]

    def _janela(self):
        return self._hud.hardware.get(self._aba)

    def modo(self):  # pela API e não pela URL: o pywebview estraga o "?" de endereços file://
        return self._aba

    def bench_vivo(self):
        """Temperaturas, clocks, uso e consumo da CPU e da GPU, para acompanhar o benchmark."""
        import psutil
        l, g = self._hud.sens.leitura(), self._hud.sens.gpu() or {}
        # uso medido aqui: o cpu_percent() do psutil é zerado por quem mais o chama (o HUD lê a cada 150 ms)
        t, a = psutil.cpu_times(), getattr(self, "_tempos", None)
        self._tempos = t
        total = sum(t) - sum(a) if a else 0
        uso = 100 * (1 - (t.idle - a.idle) / total) if total > 0 else None
        return {"cpu_temp": l["cpu_temp"], "cpu_mhz": l["mhz"] if l["lhm"] else None,  # sem o LHM: clock base, falso
                "cpu_uso": uso, "cpu_watts": l["cpu_watts"],
                "gpu_temp": g.get("temp") or l["gpu_temp_lhm"], "gpu_mhz": g.get("mhz"), "gpu_uso": g.get("uso"),
                "gpu_watts": g.get("watts"), "gpu_mem_mhz": g.get("mem_mhz")}

    def sensores(self):
        return self._hud.sens.todos()

    def bench_iniciar(self, tipo):
        return self._hud.benchmark(str(tipo))

    def bench_estado(self):
        import benchmark
        return {**self._hud.bench, "historico": benchmark.historico(),
                "meta": {"nomes": benchmark.NOMES, "unidades": benchmark.UNIDADES, "referencia": benchmark.REFERENCIA}}


class _Halo:
    """Borda suave do orbe/roda. O recorte da janela (SetWindowRgn) é pixel a pixel, sem suavização, e o pywebview
    não faz janela transparente de verdade no Windows. Esta janela fica por cima do HUD (é "dona" dele), não recebe
    cliques e desenha, com transparência por pixel (UpdateLayeredWindow), um anel fino da cor do fundo na borda do
    recorte: opaco sobre os degraus e sumindo 1 px para fora, o que vira uma borda lisa."""
    COR = (6, 8, 12)  # FUNDO #06080c
    FORA = 1.0        # px de tela que o anel passa da borda do recorte (mais a suavização)
    # quanto o anel entra no HUD, em px do desenho: opaco e da cor do fundo, não aparece, e cobre a junção mesmo com
    # 1-2 px de diferença entre as duas janelas (com 0,5 sobrava uma fresta clara). Roda: o enfeite vai até r 158,7
    # de 163; orbe: o aro vai até 73,6 de 74; painel: a moldura encosta na borda.
    DENTRO_RODA, DENTRO_JUSTO = 3.0, 0.3
    _u, _g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")  # protótipos próprios: não mexe nos de u32/gdi

    def __init__(self, dono):
        u, g, P = self._u, self._g, ctypes.c_void_p
        u.CreateWindowExW.restype = P
        u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_int, ctypes.c_int, P, P, P, P]
        u.GetDC.restype, u.GetDC.argtypes = P, [P]
        u.ReleaseDC.argtypes = [P, P]
        u.UpdateLayeredWindow.argtypes = [P, P, P, P, P, P, wt.DWORD, P, wt.DWORD]
        u.ShowWindow.argtypes, u.IsWindowVisible.argtypes = [P, ctypes.c_int], [P]
        u.GetWindowRect.argtypes = [P, P]
        g.CreateCompatibleDC.restype, g.CreateCompatibleDC.argtypes = P, [P]
        g.CreateDIBSection.restype = P
        g.CreateDIBSection.argtypes = [P, P, ctypes.c_uint, ctypes.POINTER(P), P, wt.DWORD]
        g.SelectObject.restype, g.SelectObject.argtypes = P, [P, P]
        g.DeleteObject.argtypes = g.DeleteDC.argtypes = [P]
        self.dono, self.hwnd, self.forma, self._cache = dono, None, None, {}
        self._pedido, self._pos = None, None  # última forma pedida (s, roda, painel) e onde o anel foi desenhado
        self._trava, pronto = threading.Lock(), threading.Event()
        threading.Thread(target=self._laco, args=(pronto,), daemon=True, name="halo").start()
        pronto.wait(3)

    def _laco(self, pronto):
        # LAYERED | TRANSPARENT (cliques passam) | TOOLWINDOW | NOACTIVATE | TOPMOST; WS_POPUP com o HUD de dono
        self.hwnd = self._u.CreateWindowExW(0x80000 | 0x20 | 0x80 | 0x08000000 | 0x8, "Static", None, 0x80000000,
                                            0, 0, 1, 1, self.dono, None, None, None)
        pronto.set()
        msg = wt.MSG()
        while self.hwnd:  # a thread dona da janela precisa atender mensagens, senão o Windows a dá por travada
            while self._u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                self._u.TranslateMessage(ctypes.byref(msg))
                self._u.DispatchMessageW(ctypes.byref(msg))
            ver = self.forma is not None and bool(self._u.IsWindowVisible(self.dono))
            if ver and self._pedido:  # o WinForms pode mexer o HUD ao mostrar: o anel vai junto
                r = wt.RECT()
                self._u.GetWindowRect(self.dono, ctypes.byref(r))
                if (r.left, r.top, r.right, r.bottom) != self._pos:
                    self.desenhar(*self._pedido)
            if ver != bool(self._u.IsWindowVisible(self.hwnd)):  # some e volta junto com o HUD
                self._u.ShowWindow(self.hwnd, 4 if ver else 0)  # SW_SHOWNOACTIVATE / SW_HIDE
            time.sleep(0.05)

    @classmethod
    def _imagem(cls, w, h, s, roda, painel):
        """BGRA pré-multiplicado do anel suave (desenhado 4x maior e reduzido = antisserrilhado)."""
        from PIL import Image, ImageChops, ImageDraw
        import numpy as np
        q = 4
        def mascara(fc, fp):  # forma (orbe/roda + painel) com a borda fc (círculo) e fp (painel) px para dentro
            m = Image.new("L", (w * q, h * q), 0)
            d = ImageDraw.Draw(m)
            r = (R_RODA if roda else R_ORBE) * s - fc
            cx, cy = ORBE[0] * s, ORBE[1] * s
            d.ellipse([(cx - r) * q, (cy - r) * q, (cx + r) * q, (cy + r) * q], fill=255)
            if painel:
                x0, y0, x1, y1 = (v * s for v in PAINEL)
                d.rounded_rectangle([(x0 + fp) * q, (y0 + fp) * q, (x1 - fp) * q, (y1 - fp) * q],
                                    radius=max(1, (16 * s - fp) * q), fill=255)
            return m.reduce(q)
        fora = mascara(-cls.FORA, -cls.FORA)  # borda de fora suave
        justo = cls.DENTRO_JUSTO * s
        # borda de dentro sem suavização (só o que está 100% dentro): meio-tom ali deixava a fresta aparecer
        dentro = mascara((cls.DENTRO_RODA if roda else cls.DENTRO_JUSTO) * s, justo).point(lambda v: 255 if v == 255 else 0)
        a = np.asarray(ImageChops.subtract(fora, dentro), dtype=np.uint16)
        bgra = np.empty((h, w, 4), np.uint8)
        for i, c in enumerate(reversed(cls.COR)):  # B, G, R pré-multiplicados pelo alfa
            bgra[..., i] = (a * c // 255).astype(np.uint8)
        bgra[..., 3] = a
        return bgra.tobytes()

    def desenhar(self, s, roda, painel):
        if not self.hwnd:
            return
        self._pedido = (s, roda, painel)
        r = wt.RECT()
        self._u.GetWindowRect(self.dono, ctypes.byref(r))
        w, h = r.right - r.left, r.bottom - r.top
        chave = (w, h, s, roda, painel)
        if not self._cache:  # as outras formas ficam prontas em segundo plano: abrir a roda não engasga
            def aquecer():
                for k in [(w, h, s, a, b) for a in (False, True) for b in (False, True)]:
                    with self._trava:
                        if k not in self._cache:
                            self._cache[k] = self._imagem(*k)
            threading.Thread(target=aquecer, daemon=True).start()
        with self._trava:
            if chave not in self._cache:
                self._cache[chave] = self._imagem(w, h, s, roda, painel)
            dados = self._cache[chave]

            class BMI(ctypes.Structure):
                _fields_ = [("tam", wt.DWORD), ("w", ctypes.c_long), ("h", ctypes.c_long), ("planos", wt.WORD),
                            ("bits", wt.WORD), ("comp", wt.DWORD), ("img", wt.DWORD), ("xp", ctypes.c_long),
                            ("yp", ctypes.c_long), ("usadas", wt.DWORD), ("imp", wt.DWORD)]
            bmi = BMI(40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)  # altura negativa: de cima para baixo
            tela = self._u.GetDC(None)
            dc = self._g.CreateCompatibleDC(tela)
            ptr = ctypes.c_void_p()
            bmp = self._g.CreateDIBSection(dc, ctypes.byref(bmi), 0, ctypes.byref(ptr), None, 0)
            ctypes.memmove(ptr, dados, len(dados))
            velho = self._g.SelectObject(dc, bmp)
            mistura = (ctypes.c_ubyte * 4)(0, 0, 255, 1)  # AC_SRC_OVER, opacidade 255, AC_SRC_ALPHA
            self._u.UpdateLayeredWindow(self.hwnd, tela, ctypes.byref(wt.POINT(r.left, r.top)),
                                        ctypes.byref(wt.SIZE(w, h)), dc, ctypes.byref(wt.POINT(0, 0)), 0,
                                        mistura, 2)  # ULW_ALPHA
            self._g.SelectObject(dc, velho)
            self._g.DeleteObject(bmp)
            self._g.DeleteDC(dc)
            self._u.ReleaseDC(None, tela)
            self.forma, self._pos = chave, (r.left, r.top, r.right, r.bottom)


class _HaloIlha(_Halo):
    """O mesmo anel suave do _Halo, na borda de uma janela recortada (pílula, Ilha aberta ou dock).
    cor = (rgb, diâmetro do canto, caixa (x0, y0, x1, y1) da forma na janela, borda (r, g, b, alfa) ou None, t).
    Com t (Ilha aberta), a cor de cada pixel vem de `fonte`: a foto desfocada com a tinta, igual ao vidro da página,
    então o anel não aparece como contorno. Forma flutuante (y0 >= 0) ganha uma sombra suave embaixo."""
    FORA, DENTRO = 1.5, 2.0  # px de tela: passa 1,5 da borda (suavizado) e entra 2 (cobre os degraus do recorte)

    def __init__(self, dono):
        super().__init__(dono)
        self._cache["_"] = None  # cache não vazio: pula o aquecimento do _Halo, que é das formas da roda
        self.fonte, self._sombras, self.sombra = None, {}, True

    def desenhar_vidro(self, diam, caixa, borda, fonte):
        for k in [k for k in list(self._cache) if k != "_" and k[4][4]]:  # uma imagem por segundo: só a atual fica
            self._cache.pop(k, None)
        self.fonte = fonte
        self.desenhar(0, 0, ((0, 0, 0), diam, caixa, borda, time.time()))

    def _imagem(self, w, h, _larg, _alt, cor):
        from PIL import Image, ImageChops, ImageDraw, ImageFilter
        import numpy as np
        rgb, diam, (x0, y0, x1, y1), borda, vidro = cor
        q, raio = 4, diam / 2

        def mascara(d):  # a forma do recorte, d px para fora (d < 0: para dentro)
            m = Image.new("L", (w * q, h * q), 0)
            ImageDraw.Draw(m).rounded_rectangle([(x0 - d) * q, (y0 - d) * q, (x1 + d) * q, (y1 + d) * q],
                                                radius=max(1, (raio + d) * q), fill=255)
            return m.reduce(q)
        dentro = mascara(-self.DENTRO).point(lambda v: 255 if v == 255 else 0)
        a = np.asarray(ImageChops.subtract(mascara(self.FORA), dentro), np.float32) / 255
        base = np.empty((h, w, 3), np.float32)
        base[:] = rgb
        if vidro and self.fonte is not None:  # o vidro, com as beiradas estendidas 4 px para fora da forma
            f = np.pad(self.fonte, ((4, 4), (4, 4), (0, 0)), mode="edge").astype(np.float32)
            bx, by = round(x0) - 4, round(y0) - 4
            fx, fy = max(0, -bx), max(0, -by)
            bx, by = max(0, bx), max(0, by)
            pedaco = f[fy:fy + h - by, fx:fx + w - bx]
            base[by:by + pedaco.shape[0], bx:bx + pedaco.shape[1]] = pedaco
        if borda:  # linha fina da borda (clara no escuro, escura no tema claro)
            base = base * (1 - borda[3]) + np.array(borda[:3], np.float32) * borda[3]
        alfa = a
        if y0 >= 0 and self.sombra:  # flutuante: sombra suave fora da forma (dentro, a própria janela cobre)
            chave = (w, h, x0, y0, x1, y1, diam)
            if chave not in self._sombras:
                s = Image.new("L", (w, h), 0)
                ImageDraw.Draw(s).rounded_rectangle([x0 + 4, y0 + 6, x1 - 4, y1 + 4], radius=raio, fill=255)
                s = np.asarray(s.filter(ImageFilter.GaussianBlur(7)), np.float32) / 255 * 0.32
                self._sombras = {chave: s * (1 - np.asarray(mascara(0), np.float32) / 255)}
            alfa = a + self._sombras[chave] * (1 - a)
        bgra = np.empty((h, w, 4), np.uint8)
        for i in range(3):
            bgra[..., 2 - i] = np.clip(base[..., i] * a, 0, 255).astype(np.uint8)  # pré-multiplicado (a sombra é preta)
        bgra[..., 3] = np.clip(alfa * 255, 0, 255).astype(np.uint8)
        return bgra.tobytes()

    def esconder(self):
        self.forma, self._pedido = None, None


class HUD(hud.HUD):
    def __init__(self, cfg, sensores):
        self.cfg_overlay = cfg.get("overlay_fps", True)
        self.jogos = {j.lower() for j in cfg.get("jogos", [])}
        self.comandos = queue.Queue()  # pedidos da roda; o jarvis.py atende
        self.pedido_ouvir = False      # "Falar" na roda ou clique no orbe
        self.pedido_ia = False         # "IA LOCAL" na roda: troca o modelo do Ollama (o jarvis.py atende)
        self.hwnd = self.hwnd_fps = None
        self._roda = False             # roda de comandos aberta (recorte grande)
        self.fixo = False              # False = segundo plano: só aparece quando o Jarvis é chamado
        self._ativo_ate = 0.0          # até quando fica à mostra depois de falar (só sem a pílula)
        self.usar_notch = cfg.get("hud_notch", True)
        self.hwnd_notch, self._mouse_notch, self._pilula, self.ajustes = None, False, None, None
        # Ilha do Jarvis: "esfera" = pílula de sempre (voltar atrás); "ilha"/"hibrido" = ilha.html na mesma janela
        self.ilha = cfg.get("interface_modo", "esfera") in ("ilha", "hibrido")
        self.pagina_notch = "ilha.html" if self.ilha else "hud_notch.html"
        self.notch_h = ILHA_JANELA_H if self.ilha else NOTCH_H
        self._ilha_aberta, self.launchpad, self.dock, self.ultima_fala = False, None, None, None
        self.tinta_ilha = ((10, 18, 30), 0.58)  # cor e opacidade da tinta do vidro (a página avisa quando muda)
        self.hardware, self.bench = {}, {"rodando": False}  # janelas hardware.html por aba e o benchmark em andamento
        self.whatsapp, self._wa_trava, self._wa_visivel, self._wa_mouse = None, threading.Lock(), False, 0.0  # WhatsApp Web na pílula
        self._no_jogo, self._pid_jogo = False, None
        self.pedido_parar = False      # Esc/microfone na interface nova: o jarvis.py corta a fala e a escuta
        self.falas = collections.deque(maxlen=60)  # frases do Jarvis ainda não mostradas na interface
        self.midia = collections.deque(maxlen=10)  # imagens e vídeos criados (file:///...) para o chat da interface
        self.voce, self.nivel_mic = None, 0.0      # (instante, texto) do último pedido falado; volume do microfone
        self.cfg_vivo = cfg            # o mesmo dicionário que as ferramentas usam (a aba Segurança vale na hora)
        self._holo, self._trava_holo = None, threading.Lock()  # Holodesk (holodesk.html), aberto por voz/roda
        self.gestos = None  # gestos.Gestos: só existe depois do primeiro "ativar gestos" (carrega o MediaPipe)
        self.overlay_fora = False  # overlay de FPS também fora de jogo (roda > HARDWARE > OVERLAY, ou por voz)
        self._halo = None    # _Halo: borda suave do orbe/roda (criada junto com a janela)
        self._laterais = []  # Centro de Comando (centro.html): EM ESPERA com o Holodesk fechado, painéis com ele aberto
        super().__init__(cfg, sensores)

    # ---------- comandos vindos do HTML (thread do pywebview) ----------
    def _comando(self, nome):
        print(f"   HUD: comando '{nome}'")
        if nome == "voz":
            self.pedido_ouvir = True
        elif nome == "minimizar":
            self.esconder()
        elif nome == "abrir":
            self.mostrar()
        elif nome == "ajustes":
            self._abrir_ajustes()
        elif nome in ("sensores", "bench"):
            self.abrir_hardware(nome)
        elif nome == "whatsapp":
            self.abrir_whatsapp()
        elif nome == "overlay":
            self.alternar_overlay()
        elif nome == "overlay_fora":
            self.overlay_fora = not self.overlay_fora
        elif nome == "gestos":  # a roda mostra o resultado: sem o Holodesk não há outro indicador
            return "GESTOS LIGADOS" if self.modo_gestos("alternar") == "ativar" else "GESTOS DESLIGADOS"
        elif nome == "holodesk":
            self.holodesk("alternar")
        elif nome == "ia":
            self.pedido_ia = True
        elif nome in FRASES:
            self.comandos.put(FRASES[nome])

    def _forma(self, roda, painel):
        """Recorta a janela: orbe (ou orbe + roda) e, se pedido, o painel de hardware."""
        self._roda = roda
        if not self.hwnd:
            return
        s = self.px
        r = (R_RODA if roda else R_ORBE) * s
        cx, cy = ORBE[0] * s, ORBE[1] * s
        rgn = gdi.CreateEllipticRgn(round(cx - r), round(cy - r), round(cx + r), round(cy + r))
        if painel:
            x0, y0, x1, y1 = (round(v * s) for v in PAINEL)
            p = gdi.CreateRoundRectRgn(x0, y0, x1, y1, round(32 * s), round(32 * s))
            gdi.CombineRgn(rgn, rgn, p, 2)  # RGN_OR
            gdi.DeleteObject(p)
        if self._halo:  # borda suave por cima dos degraus do recorte (desenhada antes de trocar a forma)
            try:
                self._halo.desenhar(s, roda, painel)
            except Exception as e:
                print("   HUD: borda suave falhou:", e)
        u32.SetWindowRgn(self.hwnd, rgn, True)  # o Windows passa a ser dono da região

    def _abrir_ajustes(self):
        if self.ajustes:
            try:
                self.ajustes.restore()
                self.ajustes.show()
                return
            except Exception:
                self.ajustes = None
        dpi, z = _fator_tela()
        k = dpi * z
        w, h = round(760 * k), round(560 * k)
        x, y = _posicao(TITULO_AJ, w, h)
        self.ajustes = webview.create_window(TITULO_AJ, url=(PASTA / "hud_ajustes.html").as_uri(), width=w, height=h, x=x, y=y,
                                             background_color=FUNDO, js_api=_ApiAjustes(self), frameless=True, easy_drag=False,
                                             min_size=(round(600 * k), round(420 * k)))
        self.ajustes.events.loaded += lambda: self.ajustes and self.ajustes.evaluate_js(
            f"document.documentElement.style.zoom = {z:.3f}")  # texto renderizado maior (nítido), não esticado
        self.ajustes.events.closed += lambda: setattr(self, "ajustes", None)
        self.ajustes.events.shown += lambda: _por_icone(TITULO_AJ)

    def abrir_hardware(self, aba="sensores"):
        """Janela de sensores (estilo HWiNFO) ou de benchmark, cada uma separada. Já aberta: só vem para a frente."""
        aba = aba if aba in TITULOS_HW else "sensores"
        j = self.hardware.get(aba)
        if j:
            try:
                j.restore()
                j.show()
                return
            except Exception:
                self.hardware.pop(aba, None)
        dpi, z = _fator_tela()
        k = dpi * z
        w, h = round((980 if aba == "sensores" else 900) * k), round((680 if aba == "sensores" else 640) * k)
        x, y = _posicao(TITULOS_HW[aba], w, h, "esquerda" if aba == "sensores" else "direita")
        j = webview.create_window(TITULOS_HW[aba], url=(PASTA / "hardware.html").as_uri(), x=x, y=y,
                                  width=w, height=h, background_color=FUNDO,
                                  js_api=_ApiHardware(self, aba), frameless=True, easy_drag=False,
                                  min_size=(round(700 * k), round(460 * k)))
        self.hardware[aba] = j
        j.events.loaded += lambda: j.evaluate_js(f"document.documentElement.style.zoom = {z:.3f}")
        j.events.closed += lambda: self.hardware.pop(aba, None)
        j.events.shown += lambda: _por_icone(TITULOS_HW[aba])

    # ---------- Ilha do Jarvis (Fase A: protótipo visual) ----------
    def ilha_expandir(self, sim):
        """Abre as abas da Ilha. Só aberta por clique ela pode pegar o foco (campo de texto, Esc); recolhida volta a
        não roubar o foco de jogo ou editor."""
        sim = bool(sim) and self.ilha and not self._no_jogo
        self._ilha_aberta = sim
        if not self.hwnd_notch:
            return
        est = u32.GetWindowLongW(self.hwnd_notch, -20)
        u32.SetWindowLongW(self.hwnd_notch, -20, est & ~0x08000000 if sim else est | 0x08000000)  # NOACTIVATE
        self._notch("ilha" if sim else False)
        if sim:
            u32.SetForegroundWindow(self.hwnd_notch)
            if not getattr(self, "_vidro_vivo", False) and self._vidro_ligado():
                self._vidro_vivo = True
                threading.Thread(target=self._vidro, daemon=True, name="vidro").start()

    def _borda_ilha(self):  # a linha fina da borda: clara no tema escuro, escura no claro
        return (20, 60, 100, 0.16) if sum(self.tinta_ilha[0]) > 450 else (255, 255, 255, 0.10)

    def _vidro_ligado(self):
        """Vidro fosco: desligado em Aparência ou na bateria fraca (a Ilha fica quase sólida, sem foto nem desfoque)."""
        if not self.cfg_vivo.get("ilha_aparencia", {}).get("vidro", True):
            return False
        if time.time() - getattr(self, "_bateria_t", 0) > 30:
            import psutil
            b = psutil.sensors_battery()
            self._bateria_fraca, self._bateria_t = bool(b and not b.power_plugged and b.percent < 25), time.time()
        return not self._bateria_fraca

    def _vidro(self):
        """Vidro fosco da Ilha aberta: o desfoque do Windows (acrílico/Mica) pinta o retângulo todo e ignora o recorte,
        então a Ilha fotografa o que está atrás dela, desfoca e usa de fundo (1 vez por segundo, só aberta).
        A imagem fica só na memória. Durante a foto a janela sai da captura (WDA_EXCLUDEFROMCAPTURE) e volta logo."""
        from PIL import Image, ImageGrab, ImageFilter, ImageEnhance
        import base64, io
        try:
            while self._ilha_aberta and self.hwnd_notch and self._vidro_ligado():
                k, (w, h) = self.kp, PILULA["ilha"]
                r = wt.RECT()
                u32.GetWindowRect(self.hwnd_notch, ctypes.byref(r))
                cx, w, h, m = (r.left + r.right) // 2, round(w * k), round(h * k), MARGEM_ILHA * k
                u32.SetWindowDisplayAffinity(self.hwnd_notch, 0x11)
                try:
                    img = ImageGrab.grab(bbox=(cx - w // 2, round(r.top + m), cx + w // 2, round(r.top + m) + h), all_screens=True)
                finally:
                    u32.SetWindowDisplayAffinity(self.hwnd_notch, 0)
                img = img.resize((max(1, w // 6), max(1, h // 6))).filter(ImageFilter.GaussianBlur(5))  # ~30 px na tela
                img = ImageEnhance.Color(img).enhance(1.4)
                halo = getattr(self, "_halo_ilha", None)
                if halo and self._pilula == PILULA["ilha"]:
                    import numpy as np
                    cor, alfa = self.tinta_ilha  # a mesma conta do CSS: tinta (alfa + 0,08 em cima, alfa embaixo) sobre a foto
                    a = (alfa + 0.08 * (1 - np.linspace(0, 1, h)))[:, None, None]
                    vidro = np.asarray(img.resize((w, h), Image.BILINEAR), np.float32) * (1 - a) + np.array(cor, np.float32) * a
                    cj = NOTCH_W * k / 2
                    halo.desenhar_vidro(round(min(h, 2 * RAIO_ILHA * k)), (cj - w / 2, m, cj + w / 2, m + h), self._borda_ilha(),
                                        np.clip(vidro, 0, 255).astype(np.uint8))
                buf = io.BytesIO()
                img.save(buf, "JPEG", quality=80)
                self.notch.evaluate_js(f"vidro('data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode()}')")
                time.sleep(1.0)
        except Exception as e:
            print("   HUD: vidro da Ilha:", e)
        finally:
            self._vidro_vivo = False
            if self._ilha_aberta and not self._vidro_ligado():
                try:
                    self.notch.evaluate_js("semVidro(true)")  # sem foto velha parada atrás do texto
                except Exception:
                    pass

    def _dados_ilha(self):
        """O que a Ilha mostra além do estado. Tudo vira texto na página (textContent), nunca HTML."""
        c, fer = self.cfg_vivo, getattr(self, "fer", None)
        voz = ("ElevenLabs" if c.get("voz_elevenlabs") and c.get("modo") != "local" else
               "Microsoft" if c.get("voz_online") else "Kokoro (offline)")
        pend = getattr(fer, "pendente", None)
        lat = getattr(self, "latencia", None)
        ativos = getattr(getattr(self, "lembretes", None), "ativos", None)
        return {"modo": "Local" if c.get("modo") == "local" else "Híbrido",
                "cerebro": getattr(self, "cerebro", "").removeprefix("IA: "), "voz": voz,
                "latencia": round(lat, 1) if lat else None,
                "resposta": self.ultima_fala, "voce": self.voce[1] if self.voce else None,
                "pergunta": getattr(fer, "pergunta", None) if pend and time.time() < pend[2] else None,
                "lembrete": "; ".join(i["texto"] for i in list(ativos))[:200] if ativos else None,
                "ditando": bool(getattr(fer, "ditando", False)),
                "energia": _contagem(getattr(fer, "energia_agendada", None))}

    def ao_falar(self, frase):  # a voz chama a cada frase: interface nova (fila) e Ilha (última resposta)
        self.falas.append(frase)
        self.ultima_fala = frase

    def _janela_extra(self, titulo, pagina, x, y, w, h, foco):
        pronta = threading.Event()
        j = webview.create_window(titulo, url=(PASTA / pagina).as_uri(), x=x, y=y, width=w, height=h, frameless=True,
                                  on_top=True, easy_drag=False, focus=foco, shadow=False, background_color=FUNDO,
                                  js_api=_ApiIlha(self), min_size=(40, 40))
        j.events.loaded += pronta.set
        pronta.wait(15)
        j.evaluate_js(f"document.documentElement.style.zoom = {_fator_tela()[1]:.3f}")
        hwnd = u32.FindWindowW(None, titulo)
        if hwnd:
            u32.SetWindowPos(hwnd, 0, x, y, w, h, 0x0004)  # o pywebview desconta uma borda que não existe
        return j, hwnd

    def abrir_launchpad(self, abrir=True):
        """Launchpad em tela cheia no monitor principal. Só existe aberto (cada janela é um processo do WebView2)."""
        if not abrir or self.launchpad:
            j, self.launchpad = self.launchpad, None
            if j:
                try:
                    j.destroy()
                except Exception:
                    pass
            return
        self.ilha_expandir(False)
        lw, lh = u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)
        fundo = self._tela_desfocada(lw, lh)  # antes de abrir: é a tela de trás que vira o vidro
        self.launchpad, hwnd = self._janela_extra(TITULO_LAUNCH, "launchpad.html", 0, 0, lw, lh, True)
        if hwnd:
            u32.SetForegroundWindow(hwnd)
            if fundo:
                self.launchpad.evaluate_js(f"fundo('{fundo}')")

    @staticmethod
    def _tela_desfocada(lw, lh):
        """A tela principal reduzida e bem desfocada (vidro do Launchpad). Só em memória, nunca vai para o disco."""
        try:
            from PIL import ImageGrab, ImageFilter
            import base64, io
            img = ImageGrab.grab(bbox=(0, 0, lw, lh)).resize((max(1, lw // 12), max(1, lh // 12))).filter(ImageFilter.GaussianBlur(5))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=75)
            return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
        except Exception:
            return None

    def alternar_dock(self):
        """Dock na lateral (ilha_dock_lado): não pega o foco e não mexe na barra de tarefas do Windows."""
        if self.dock:
            j, self.dock = self.dock, None
            if getattr(self, "_halo_dock", None):
                self._halo_dock.hwnd = None  # a janela do anel some com a dona; isto encerra a thread dele
            try:
                j.destroy()
            except Exception:
                pass
            return
        dpi, z = _fator_tela()
        k = dpi * z
        w, h = round(DOCK_W[False] * k), round(520 * k)
        lw, lh = u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)
        esquerda = self.cfg_vivo.get("ilha_dock_lado") == "esquerda"
        x = 10 if esquerda else lw - w - 10
        self.dock, hwnd = self._janela_extra(TITULO_DOCK, "dock.html", x, (lh - h) // 2, w, h, False)
        if hwnd:
            self.hwnd_dock = hwnd
            self._preparar(TITULO_DOCK, atravessar=False)
            self.dock.evaluate_js(f"iniciar({json.dumps({'lado': 'esquerda' if esquerda else 'direita'})})")
            self._halo_dock = _HaloIlha(hwnd)
            self._recortar_dock(w, h, k)
            threading.Thread(target=self._dock_na_borda, args=(self.dock, hwnd), daemon=True, name="dock").start()

    def _recortar_dock(self, w, h, k):
        r = round(2 * DOCK_RAIO * k)
        u32.SetWindowRgn(self.hwnd_dock, gdi.CreateRoundRectRgn(0, 0, w + 1, h + 1, r, r), True)
        self._halo_dock.desenhar(0, 0, (COR_DOCK, r, (0, 0, w, h), BORDA_VIDRO, None))  # borda lisa

    def dock_rotulos(self, sim):
        """Abre/recolhe os nomes do dock: ele cresce para dentro da tela, a beirada da borda fica no lugar."""
        if not self.dock or not getattr(self, "hwnd_dock", None):
            return
        dpi, z = _fator_tela()
        k = dpi * z
        r = wt.RECT()
        u32.GetWindowRect(self.hwnd_dock, ctypes.byref(r))
        w, h = round(DOCK_W[bool(sim)] * k), r.bottom - r.top
        x = r.left if self.cfg_vivo.get("ilha_dock_lado") == "esquerda" else r.right - w
        u32.SetWindowPos(self.hwnd_dock, 0, x, r.top, w, h, 0x14)  # NOZORDER | NOACTIVATE
        self._recortar_dock(w, h, k)
        self.dock.evaluate_js(f"largo({'true' if sim else 'false'})")

    def _dock_ativos(self):
        """Quais janelas do Jarvis estão abertas agora (o dock marca o item)."""
        return [n for n, v in (("esfera", self.visivel), ("ilha", self._ilha_aberta), ("apps", self.launchpad),
                                ("whatsapp", self._wa_visivel), ("ajustes", self.ajustes)) if v]

    def _dock_na_borda(self, dock, hwnd):
        """O dock não fica por cima dos apps: some sozinho e volta quando o mouse encosta na borda da tela, na altura
        dele (como um dock com ocultar automático). Em jogo ele não aparece."""
        from modo_jogo import tela_cheia
        visto = time.time() + 3  # acabou de ser aberto: fica à vista um pouco antes de se esconder
        visivel, p, r, marcados, n = True, wt.POINT(), wt.RECT(), None, 0
        while self.dock is dock:
            time.sleep(0.08)
            n += 1
            if visivel and n % 6 == 0:
                agora = self._dock_ativos()
                if agora != marcados:
                    marcados = agora
                    try:
                        dock.evaluate_js(f"ativos({json.dumps(agora)})")
                    except Exception:
                        pass
            u32.GetCursorPos(ctypes.byref(p))
            if visivel:
                u32.GetWindowRect(hwnd, ctypes.byref(r))
                if r.left - 24 <= p.x <= r.right + 24 and r.top - 24 <= p.y <= r.bottom + 24:
                    visto = max(visto, time.time() + 0.7)
                elif time.time() > visto:
                    u32.ShowWindow(hwnd, 0)  # SW_HIDE
                    visivel = False
            else:
                lw = u32.GetSystemMetrics(0)
                na_borda = p.x <= 1 if self.cfg_vivo.get("ilha_dock_lado") == "esquerda" else lw - 2 <= p.x < lw
                if na_borda and r.top <= p.y <= r.bottom and not self._no_jogo and not tela_cheia():
                    u32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE: aparece sem roubar o foco
                    visivel, visto = True, time.time() + 0.7

    def _medidas_wa(self):
        """(x, y, largura, altura) do WhatsApp: colado embaixo da pílula esticada, com a mesma largura."""
        k = self.kp
        w = min(round(PILULA["wa"][0] * k), u32.GetSystemMetrics(0) - 40)
        y = round(PILULA["wa"][1] * k)
        h = min(round(WA_H * k), u32.GetSystemMetrics(1) - y - 60)
        return u32.GetSystemMetrics(0) // 2 - w // 2, y, w, h

    def _criar_whatsapp(self, visivel):
        """WhatsApp Web sem borda. O login fica salvo (storage_path do webview.start)."""
        x, y, w, h = self._medidas_wa()
        pronta = threading.Event()
        j = webview.create_window(TITULO_WA, url="https://web.whatsapp.com/", x=x, y=y, width=w, height=h,
                                  frameless=True, easy_drag=False, on_top=True, shadow=False,
                                  background_color="#0b141a", hidden=not visivel)
        j.events.loaded += pronta.set
        j.events.loaded += lambda: j.evaluate_js(WA_CABER)
        j.events.closed += lambda: self._wa_fechou(j)
        self.whatsapp = j
        pronta.wait(30)
        return j

    def _wa_fechou(self, j):
        if self.whatsapp is j:
            self.whatsapp, self._wa_visivel = None, False

    def _encaixar_wa(self):
        """Fora da barra de tarefas e no lugar exato, com só os cantos de baixo redondos (os de cima emendam na pílula)."""
        hwnd = u32.FindWindowW(None, TITULO_WA)
        if not hwnd:
            return
        # TOOLWINDOW sem NOACTIVATE: precisa receber o foco para digitar
        u32.SetWindowLongW(hwnd, -20, (u32.GetWindowLongW(hwnd, -20) | 0x80) & ~0x40000)
        x, y, w, h = self._medidas_wa()
        u32.SetWindowPos(hwnd, 0, x, y, w, h, 0x0004)  # NOZORDER
        r = round(26 * self.kp)
        u32.SetWindowRgn(hwnd, gdi.CreateRoundRectRgn(0, -r, w + 1, h + 1, 2 * r, 2 * r), True)
        u32.SetForegroundWindow(hwnd)

    def _mouse_no_wa(self):
        h = u32.FindWindowW(None, TITULO_WA)
        p, r = wt.POINT(), wt.RECT()
        return bool(h) and u32.GetCursorPos(ctypes.byref(p)) and u32.GetWindowRect(h, ctypes.byref(r)) and \
            r.left <= p.x < r.right and r.top <= p.y < r.bottom

    def abrir_whatsapp(self):
        """Botão da pílula: estica a pílula com o WhatsApp embaixo; de novo, recolhe (fica carregado para abrir na hora;
        o modo jogo fecha de vez)."""
        if self._wa_visivel and self.whatsapp:
            self._wa_visivel = False
            self.whatsapp.hide()
            return
        j = self.whatsapp or self._criar_whatsapp(False)
        self._wa_visivel, self._wa_mouse = True, time.time()
        j.show()
        self._encaixar_wa()

    def whatsapp_enviar(self, numero, texto):
        """Manda pelo WhatsApp Web (abre escondido se preciso). Devolve o resultado; começa com SEM_LOGIN se não há
        sessão ligada (aí quem chamou usa o app do WhatsApp)."""
        from urllib.parse import quote
        with self._wa_trava:
            criada = self.whatsapp is None
            j = self.whatsapp or self._criar_whatsapp(False)
            try:
                j.load_url(f"https://web.whatsapp.com/send?phone={numero}&text={quote(texto)}")
                time.sleep(2)  # a página antiga ainda responde logo depois do load_url
                fim, estado = time.time() + 45, "carregando"
                while time.time() < fim:
                    estado = j.evaluate_js(WA_ESTADO)
                    if estado in ("pronto", "qr", "invalido"):
                        break
                    time.sleep(0.5)
                if estado == "qr":
                    return "SEM_LOGIN"
                if estado == "invalido":
                    return "ERRO: o WhatsApp diz que esse número não tem WhatsApp ou é inválido."
                if estado != "pronto" or not j.evaluate_js(WA_ENVIAR):
                    return "ERRO: o WhatsApp Web não abriu a conversa a tempo; a mensagem não foi enviada."
                fim = time.time() + 15
                while time.time() < fim:
                    time.sleep(0.5)
                    if j.evaluate_js(WA_SAIU):
                        return "Mensagem enviada pelo WhatsApp."
                return "ERRO: cliquei em enviar, mas a mensagem ainda não saiu (sem internet?). Vale conferir no WhatsApp."
            finally:
                if criada and not self._wa_visivel:  # aberta só para enviar: fecha para não ficar ocupando RAM
                    try:
                        j.destroy()
                    except Exception:
                        pass

    def benchmark(self, tipo="completo", ao_terminar=None):
        """Roda em segundo plano; devolve um texto de erro ou None se começou. A janela acompanha por bench_estado."""
        if self.bench.get("rodando"):
            return "Já há um benchmark rodando."
        if self.estado == "jogo":
            return "No modo jogo eu não rodo benchmark: a nota sairia errada e o jogo travaria."
        import benchmark
        self.bench = {"rodando": True, "etapa": None}

        def rodar():
            r = benchmark.rodar(tipo if tipo in ("cpu", "gpu", "completo") else "completo",
                                lambda e: self.bench.update(etapa=e))
            self.bench = {"rodando": False, "erro": r.get("erro")}
            if ao_terminar:
                ao_terminar(benchmark.resumo(r))
        threading.Thread(target=rodar, daemon=True).start()
        return None

    def holodesk(self, acao="alternar"):
        """Holodesk em tela cheia no monitor principal. Não fica por cima de tudo: Alt+Tab troca de app."""
        with self._trava_holo:
            aberto = self._holo is not None
            if acao == "alternar":
                acao = "desativar" if aberto else "ativar"
            if acao == "desativar" and aberto:
                janela, self._holo = self._holo, None
                try:
                    janela.destroy()
                except Exception:
                    pass
            elif acao == "ativar" and not aberto:
                pagina = "interface.html" if self.cfg_vivo.get("interface_nova", True) else "holodesk.html"
                self.falas.clear()  # frases ditas com ela fechada não aparecem como resposta nova
                self._holo = webview.create_window(TITULO_HOLO, url=(PASTA / pagina).as_uri(), x=0, y=0,
                                                   fullscreen=True, frameless=True, easy_drag=False, background_color=FUNDO,
                                                   js_api=_ApiHolo(self))
                self._holo.events.closed += lambda: setattr(self, "_holo", None)  # Alt+F4
                self._holo.events.shown += lambda: (_por_icone(TITULO_HOLO), _trazer_para_frente(TITULO_HOLO))
        return acao

    def _parar_gestos(self):
        if self.gestos:
            self.gestos.desligar()

    def modo_gestos(self, acao="alternar"):
        """Gestos com a webcam, no PC todo. Ficam ligados até "desativar gestos" (voz, roda ou Holodesk) ou o modo jogo."""
        ligado = bool(self.gestos and self.gestos.ligado)
        if acao == "alternar":
            acao = "desativar" if ligado else "ativar"
        if acao == "desativar":
            self._parar_gestos()
            return acao
        if self.gestos is None:
            import gestos
            self.gestos = gestos.Gestos()
        self.gestos.ligar(int(self.cfg_vivo.get("camera_gestos", 0)))
        return acao

    def centro(self, acao):
        """Centro de Comando. espera: monitores extras em EM ESPERA; ativar: Holodesk no principal e os extras
        desbloqueiam; desativar: Holodesk fecha e os extras voltam a EM ESPERA; encerrar: fecha tudo.
        O estado mora num lugar só: extras desbloqueados = Holodesk aberto (o laço manda isso às janelas)."""
        if acao == "encerrar":
            with self._trava_holo:
                janelas, self._laterais = self._laterais, []
            for j in janelas:
                try:
                    j.destroy()
                except Exception:
                    pass
            self.holodesk("desativar")
            return 0
        if not self._laterais:
            self._abrir_laterais()
        for j in list(self._laterais):  # sem roubar o foco, sobe acima do app que estiver no monitor extra
            h = u32.FindWindowW(None, j.title)
            if h:
                u32.SetWindowPos(h, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # TOPMOST; NOSIZE | NOMOVE | NOACTIVATE
                u32.SetWindowPos(h, -2, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # NOTOPMOST: fica acima, sem prender no topo
        if acao == "ativar":
            antes = self._holo is not None
            self.holodesk("ativar")
            boca = getattr(self, "boca", None)
            if boca and self._laterais and not antes:  # fala quando a animação de desbloqueio termina
                s = self.cfg_vivo.get("como_te_chamar", "senhor")
                n = len(self._laterais)
                frase = (f"Todos os {n + 1} monitores desbloqueados, {s}." if n > 1 else
                         f"Monitor principal ativo e monitor auxiliar desbloqueado, {s}.")
                threading.Timer(2.8, lambda: boca.falar(frase, threading.Event())).start()
        elif acao in ("desativar", "espera"):
            self.holodesk("desativar")
        return len(self._laterais)

    def _abrir_laterais(self):
        extras = [m for m in _monitores() if not m[4]]
        for n, (l, t, r, b, _) in enumerate(extras, start=2):
            titulo = TITULO_CENTRO.format(n)
            pronto = threading.Event()
            j = webview.create_window(titulo, url=(PASTA / "centro.html").as_uri(), x=l, y=t, width=r - l, height=b - t,
                                      frameless=True, easy_drag=False, focus=False, shadow=False, background_color=FUNDO, hidden=True)
            j.events.loaded += pronto.set
            pronto.wait(15)
            j.show()  # e depois prepara: ao aparecer o WinForms religa o botão na barra de tarefas
            h = self._preparar(titulo, atravessar=False)  # fora da barra de tarefas e do Alt+Tab, sem roubar o foco
            if h:  # o pywebview desconta a borda que a janela sem moldura não tem
                u32.SetWindowPos(h, 0, l, t, r - l, b - t, 0x0010 | 0x0004)
            self._js(j, {"n": n, "centro": "ativo" if self._holo else "espera", "estado": self.estado, "d": self.dados})
            self._laterais.append(j)

    def apresentar(self):
        """Apresentação animada em tela cheia (apresentacao.html); ela mesma se fecha no fim ou com Esc."""
        if getattr(self, "_apres", None):
            return
        self._fala_apres = None
        api = type("ApiApres", (), {"fechar": lambda _s: self._fechar_apres()})()
        pagina = "apresentacao_esfera.html" if self.cfg_vivo.get("interface_nova", True) else "apresentacao.html"
        self._apres = webview.create_window("Jarvis - Apresentação", url=(PASTA / pagina).as_uri(),
                                            fullscreen=True, on_top=True, frameless=True, background_color=FUNDO,
                                            js_api=api)
        self._apres.events.closed += self._fechar_apres  # Esc, duplo clique, Alt+F4 ou fim
        self._apres.events.shown += self._prender_mouse

    def _prender_mouse(self):
        """Leva o mouse para o meio da apresentação e o prende lá: o CSS (cursor:none) o esconde.
        Sem isso o ponteiro fica visível até mexer, ou em outro monitor."""
        time.sleep(0.3)  # espera a janela ir para tela cheia
        h = u32.FindWindowW(None, "Jarvis - Apresentação")
        if not h or not getattr(self, "_apres", None):
            return
        p, r = wt.POINT(), wt.RECT()
        u32.GetCursorPos(ctypes.byref(p))
        self._mouse_antes = (p.x, p.y)
        u32.GetWindowRect(h, ctypes.byref(r))
        u32.SetCursorPos((r.left + r.right) // 2, r.bottom - 2)
        u32.ClipCursor(ctypes.byref(r))

    def _fechar_apres(self):
        janela, self._apres = getattr(self, "_apres", None), None
        u32.ClipCursor(None)  # solta o mouse e devolve onde estava
        if getattr(self, "_mouse_antes", None):
            u32.SetCursorPos(*self._mouse_antes)
            self._mouse_antes = None
        if not janela:
            return
        boca = getattr(self, "boca", None)
        if boca:  # fechou antes do fim: para de narrar (no fim natural já não há nada na fila)
            boca.calar()
        try:
            janela.destroy()
        except Exception:
            pass

    def _sincronizar_apres(self):
        """Avisa a apresentação qual frase está tocando, para os slides andarem junto com a voz."""
        boca = getattr(self, "boca", None)
        if not getattr(self, "_apres", None) or not boca:
            return
        frase = boca.tocando
        try:  # volume do que está tocando (0 a 1): o orbe da apresentação pulsa com a voz
            self._apres.evaluate_js(f"nivel({min(1.0, boca.nivel_saida(0.15) / 6000):.3f})")
        except Exception:
            pass
        if frase != self._fala_apres:
            self._fala_apres = frase
            try:
                self._apres.evaluate_js(f"falando({json.dumps(frase)})")
            except Exception:
                pass

    def _sair(self, reiniciar=False):
        import subprocess, sys
        u32.ClipCursor(None)  # se sair no meio da apresentação, o mouse não fica preso
        try:
            self.fps.parar()
            self.icone.Visible = False
        except Exception:
            pass
        if reiniciar:
            try:
                subprocess.Popen([sys.executable] + sys.argv, cwd=str(PASTA))
            except OSError as e:  # ex.: antivírus bloqueou abrir outro processo: não fecha sem conseguir reabrir
                print(f"   Não consegui reabrir o Jarvis ({e}); feche e abra pelo atalho.")
                self.icone.Visible = True
                return
        os._exit(0)

    def _notch(self, aberto):
        """Recorta a pílula do topo (fechada ou aberta), com uma animação curta de largura."""
        if not self.hwnd_notch or self._pilula == PILULA[aberto]:
            return
        k = self.kp
        de, para = self._pilula or PILULA[aberto], PILULA[aberto]
        self._pilula = para
        halo = getattr(self, "_halo_ilha", None)
        if halo:
            halo.esconder()
        cx = NOTCH_W * k / 2
        topo = {PILULA["ilha"]: MARGEM_ILHA}
        for i in range(1, 7):
            t = 1 - (1 - i / 6) ** 3
            w, h = (de[0] + (para[0] - de[0]) * t) * k, (de[1] + (para[1] - de[1]) * t) * k
            y = (topo.get(de, 0) + (topo.get(para, 0) - topo.get(de, 0)) * t) * k
            if y > 0:  # Ilha aberta (ou indo/voltando): solta do topo, 4 cantos redondos
                r = round(min(h, 2 * RAIO_ILHA * k))
                caixa = (cx - w / 2, y, cx + w / 2, y + h)
            else:  # pílula colada no topo: só os cantos de baixo aparecem
                r = round(min(h, 56 * k))
                caixa = (cx - w / 2, -h, cx + w / 2, h)
            u32.SetWindowRgn(self.hwnd_notch, gdi.CreateRoundRectRgn(*map(round, caixa), r, r), True)
            time.sleep(0.016)
        if aberto == "wa":
            u32.SetWindowRgn(self.hwnd_notch, gdi.CreateRectRgn(round(cx - w / 2), 0, round(cx + w / 2), round(h)), True)
        elif halo:  # borda suave por cima dos degraus do recorte (na Ilha, a tinta; o vidro troca em ~1 s)
            ilha = aberto == "ilha"
            halo.desenhar(0, 0, (self.tinta_ilha[0] if ilha else COR_PILULA, r, caixa, self._borda_ilha() if ilha else BORDA_VIDRO, None))

    def _mouse_na_roda(self):
        p, r = wt.POINT(), wt.RECT()
        u32.GetCursorPos(ctypes.byref(p))
        u32.GetWindowRect(self.hwnd, ctypes.byref(r))
        cx, cy = r.left + ORBE[0] * self.px, r.top + ORBE[1] * self.px
        return math.hypot(p.x - cx, p.y - cy) <= R_RODA * self.px

    # ---------- janela ----------
    def _lugar_roda(self):
        """(x, y, largura, altura) do menu circular no monitor principal de agora."""
        largura, altura = round(BASE_W * self.px), round(BASE_H * self.px)
        lw, lh = u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)
        if self.posicao == "centro":  # o orbe fica no meio do monitor principal
            return lw // 2 - round(ORBE[0] * self.px), lh // 2 - round(ORBE[1] * self.px), largura, altura
        return (12 if "esquerdo" in self.posicao else lw - largura - 12,
                12 if "superior" in self.posicao else lh - altura - 60, largura, altura)

    def _reposicionar_roda(self):
        """Recoloca o menu circular se o monitor principal ou a resolução mudou."""
        lugar, r = self._lugar_roda(), wt.RECT()
        if not self.hwnd or not u32.GetWindowRect(self.hwnd, ctypes.byref(r)):
            return
        # 2 px de folga: com a escala do monitor diferente da do início o Windows arredonda a posição
        if any(abs(a - b) > 2 for a, b in zip(lugar, (r.left, r.top, r.right - r.left, r.bottom - r.top))):
            u32.SetWindowPos(self.hwnd, 0, *lugar, 0x0010 | 0x0004)  # NOACTIVATE | NOZORDER

    def _rodar(self):  # roda na thread criada pelo hud.HUD.__init__
        try:
            k = u32.GetDpiForSystem() / 96
        except Exception:
            k = 1.0
        self.k = k
        z = self.escala
        self.px = z * k  # pixels de tela por pixel do desenho
        x, y, largura, altura = self._lugar_roda()
        self.janela = webview.create_window(TITULO, url=HTML.as_uri(), x=x, y=y, width=largura, height=altura,
                                            frameless=True, on_top=True, easy_drag=False, focus=False, shadow=False,
                                            background_color=FUNDO, hidden=True, js_api=_Api(self))
        self.overlay = None  # criado só no primeiro jogo (_criar_overlay)
        dpi, self.zn = _fator_tela()
        self.kn = dpi * self.zn  # overlay de FPS: escala do Windows × tamanho do monitor
        self.kp = _fator_pilula(self.cfg_vivo.get("hud_pilula", 1.0))
        nw, nh = round(NOTCH_W * self.kp), round(self.notch_h * self.kp)
        nx = u32.GetSystemMetrics(0) // 2 - nw // 2  # mesma conta de _notch_fora_do_lugar
        self.notch = webview.create_window(TITULO_NOTCH, url=(PASTA / self.pagina_notch).as_uri(), x=nx, y=0,
                                           width=nw, height=nh, frameless=True, on_top=True, easy_drag=False,
                                           focus=False, shadow=False, background_color="#000000", hidden=True,
                                           js_api=_ApiIlha(self), min_size=(50, 20))  # padrão 200x100 esticava a pílula
        ok, ok3 = threading.Event(), threading.Event()
        self.janela.events.loaded += ok.set
        self.notch.events.loaded += ok3.set
        PRONTO.set()
        ok.wait()
        ok3.wait(15)  # janela escondida: não deixa travar se o evento não vier
        self.janela.evaluate_js(f"document.body.style.zoom = {z}; typeof esfera == 'object' && esfera && esfera._medir()")
        self.notch.evaluate_js(f"document.documentElement.style.zoom = {self.kp / dpi:.3f}")
        self.hwnd = self._preparar(TITULO, atravessar=False)
        self.hwnd_notch = self._preparar(TITULO_NOTCH, atravessar=False)
        if self.hwnd:  # o pywebview desconta borda/barra de título que a janela sem moldura não tem
            u32.SetWindowPos(self.hwnd, 0, x, y, largura, altura, 0x0010 | 0x0004)  # NOACTIVATE | NOZORDER
        if self.hwnd_notch:
            u32.SetWindowPos(self.hwnd_notch, 0, nx, 0, nw, nh, 0x0010 | 0x0004)
        if self.hwnd_notch and self.ilha:
            try:
                self._halo_ilha = _HaloIlha(self.hwnd_notch)
            except Exception as e:
                print("   HUD: borda suave da Ilha indisponível:", e)
        if self.hwnd:
            try:
                self._halo = _Halo(self.hwnd)
            except Exception as e:  # sem a borda suave o HUD funciona igual, só com a borda serrilhada
                print("   HUD: borda suave indisponível:", e)
        self._forma(False, False)
        self._notch(False)
        self.visivel, notch_visivel = False, False
        self._bandeja()
        from fps import FPS, rtss_apps
        from modo_jogo import tela_cheia
        self.fps, no_jogo = FPS(), False
        ov_visivel = False
        while True:
            self._atender_pedidos()
            for h in (self.hwnd, self.hwnd_fps, self.hwnd_notch):  # ao voltar da hibernação o Windows religa o Mica
                _sem_mica(h)
            jogo = self._jogo_na_frente() if self.estado == "jogo" else None
            if jogo and not no_jogo:  # entrou no jogo: some o HUD e a pílula
                self.janela.hide()
            elif no_jogo and not jogo and self.visivel:
                self._mostrar(self.janela, TITULO, False)
            if bool(jogo) != no_jogo:  # rastro para quando o overlay sumir de novo
                print(f"   HUD: {'jogo na frente (pid ' + str(jogo) + ')' if jogo else 'saiu do jogo'}")
            no_jogo = self._no_jogo = bool(jogo)
            if self.estado == "jogo" and self.gestos and self.gestos.ligado:  # mão no volante/teclado não pode clicar no jogo
                self._parar_gestos()
            if self.estado == "jogo" and self.whatsapp and not self._wa_trava.locked():  # o WebView2 dele ocupa ~300 MB
                try:
                    self.whatsapp.destroy()
                except Exception:
                    self.whatsapp, self._wa_visivel = None, False
            # overlay: no jogo e ligado (atalho/bandeja alternam), ou pedido fora de jogo
            if ((no_jogo and self.cfg_overlay) or self.overlay_fora) != ov_visivel:
                ov_visivel = not ov_visivel
                if ov_visivel:
                    if self.overlay is None:
                        self._criar_overlay()
                    self._mostrar(self.overlay, TITULO_FPS, True)
                else:
                    self.fps.parar()
                    if self.overlay:
                        self.overlay.hide()
            # app ocupando a tela ou passando por baixo da pílula: ela só aparece por cima quando ele é chamado
            if no_jogo and self._ilha_aberta:
                self.ilha_expandir(False)
            chamado = self.estado in ATIVOS or time.time() < self._ativo_ate or self._wa_visivel or self._ilha_aberta
            esconder = not chamado and (no_jogo or tela_cheia() or self._ocupa_tela() or self._sob_a_pilula())
            if self.usar_notch and notch_visivel == esconder:
                notch_visivel = not esconder
                self._mostrar(self.notch, TITULO_NOTCH, False) if notch_visivel else self.notch.hide()
            if notch_visivel and self._notch_fora_do_lugar():  # trocou/ligou monitor ou mudou a resolução
                self._pilula = None  # refaz o recorte no tamanho novo
                self.notch.hide()
                self._mostrar(self.notch, TITULO_NOTCH, False)
            if notch_visivel:
                if self._wa_visivel:  # o mouse saiu da pílula e do WhatsApp: recolhe os dois (1 s de folga entre eles)
                    if self._mouse_notch or self._mouse_no_wa():
                        self._wa_mouse = time.time()
                    elif time.time() - self._wa_mouse > 1 and self.whatsapp:
                        self._wa_visivel = False
                        self.whatsapp.hide()
                aberto = ("wa" if self._wa_visivel else "ilha" if self._ilha_aberta
                          else self.estado in ATIVOS or self._mouse_notch)
                self._notch(aberto)
                self._js(self.notch, {"estado": self.estado, "aberto": aberto, **(self._dados_ilha() if self.ilha else {})})
            if self.estado in ATIVOS:
                self._ativo_ate = time.time() + 3
            # com a pílula, quem mostra que ele está ouvindo/falando é ela; o HUD grande só abre quando pedido
            quer = self.fixo or (not self.usar_notch and time.time() < self._ativo_ate)
            self._reposicionar_roda()
            if quer != self.visivel and not no_jogo:
                self.visivel = quer
                self._mostrar(self.janela, TITULO, False) if quer else self.janela.hide()
            if no_jogo:
                if ov_visivel:
                    self.fps.acompanhar(jogo)
                    self._js(self.overlay, {"d": self.dados, "fps": self.fps.leitura(), "erro": self.fps.erro})
                time.sleep(0.5)
                continue
            if self.visivel:
                if self._roda and self.hwnd and not self._mouse_na_roda():  # o navegador às vezes demora a perceber
                    self._roda = False
                    try:
                        self.janela.evaluate_js("abrirRoda(false)")
                    except Exception:
                        pass
                self._js(self.janela, {"estado": self.estado, "cerebro": self.cerebro, "d": self.dados})
            if ov_visivel:  # overlay fora de jogo: mede o app da frente (navegador, vídeo, emulador...)
                pid = wt.DWORD()
                u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), ctypes.byref(pid))
                if rtss_apps() is None:  # sem o RivaTuner não abre o PresentMon a cada troca de janela
                    self.fps.parar()
                    self.fps.erro = "abra o RivaTuner para medir o FPS"
                elif pid.value and pid.value != os.getpid():
                    self.fps.acompanhar(pid.value)
                self._js(self.overlay, {"d": self.dados, "fps": self.fps.leitura(), "erro": self.fps.erro})
            if self.estado == "jogo" and (self._holo or self._laterais):  # modo jogo libera as telas e a memória
                self.centro("encerrar")
            if self._holo:
                boca = getattr(self, "boca", None)
                nivel = (min(1.0, boca.nivel_saida(0.15) / 6000) if boca and self.estado == "falando"
                         else min(1.0, self.nivel_mic / 2500) if self.estado == "ouvindo" else 0.0)
                falas = [self.falas.popleft() for _ in range(len(self.falas))]
                midia = [self.midia.popleft() for _ in range(len(self.midia))]
                self._js(self._holo, {"estado": self.estado, "cerebro": self.cerebro, "d": self.dados, "nivel": nivel,
                                      "falas": falas, "midia": midia, "voce": self.voce, "gestos": self.gestos.estado if self.gestos else None})
            for j in list(self._laterais):
                self._js(j, {"centro": "ativo" if self._holo else "espera", "estado": self.estado, "d": self.dados})
            if getattr(self, "_apres", None):  # apresentação aberta: confere a frase a cada 0,1 s
                for _ in range(3):
                    self._sincronizar_apres()
                    time.sleep(0.08)
            self._sincronizar_apres()
            # a esfera pulsa com a voz: com a interface aberta ouvindo/falando, atualiza mais vezes
            rapido = getattr(self, "_apres", None) or (self._holo and self.estado in ("ouvindo", "falando"))
            time.sleep(1.0 if self.estado == "jogo" else 0.08 if rapido else 0.25)

    def _criar_overlay(self):
        """Overlay de FPS do jogo. Só nasce no primeiro jogo: escondido ele ocupava ~50 MB e um processo à toa."""
        k = self.kn  # escala do Windows × tamanho do monitor
        ow, oh = round(OVERLAY_W * k), round(OVERLAY_H * k)
        pronto = threading.Event()
        self.overlay = webview.create_window(TITULO_FPS, url=(PASTA / "hud_overlay.html").as_uri(), x=12, y=12,
                                             width=ow, height=oh, frameless=True, on_top=True, easy_drag=False,
                                             focus=False, shadow=False, background_color=FUNDO, hidden=True,
                                             min_size=(50, 20))
        self.overlay.events.loaded += pronto.set
        pronto.wait(15)
        self.overlay.evaluate_js(f"document.documentElement.style.zoom = {self.zn:.3f}")
        self.hwnd_fps = self._preparar(TITULO_FPS, atravessar=True)
        if self.hwnd_fps:  # tamanho exato e cantos arredondados (o recorte acompanha o raio do CSS)
            u32.SetWindowPos(self.hwnd_fps, 0, 12, 12, ow, oh, 0x0010 | 0x0004)
            r = round(32 * k)
            u32.SetWindowRgn(self.hwnd_fps, gdi.CreateRoundRectRgn(0, 0, ow + 1, oh + 1, r, r), True)
            # sem linha nem sombra: só o canto liso
            self._halo_fps = _HaloIlha(self.hwnd_fps)
            self._halo_fps.sombra = False
            self._halo_fps.desenhar(0, 0, (COR_PILULA, r, (0, 0, ow, oh), None, None))

    @staticmethod
    def _js(janela, pacote):
        try:
            janela.evaluate_js(f"atualizar({json.dumps(pacote, default=str)})")
        except Exception as e:
            print("   HUD: erro ao atualizar:", e)

    def alternar_overlay(self):
        self.pedidos.put("overlay")

    def _notch_fora_do_lugar(self):
        """Recoloca a pílula no topo/centro do monitor principal se ela não estiver lá. True se mexeu.
        Também refaz o tamanho se o monitor principal mudou de resolução (ex.: ligou/desligou um monitor externo)."""
        dpi, self.zn = _fator_tela()
        self.kn = dpi * self.zn
        kp = _fator_pilula(self.cfg_vivo.get("hud_pilula", 1.0))
        if kp != self.kp:
            self.kp = kp
            try:
                self.notch.evaluate_js(f"document.documentElement.style.zoom = {kp / dpi:.3f}")
            except Exception:
                pass
        k = self.kp
        nw, nh = round(NOTCH_W * k), round(self.notch_h * k)
        nx = u32.GetSystemMetrics(0) // 2 - nw // 2
        r = wt.RECT()
        u32.GetWindowRect(self.hwnd_notch, ctypes.byref(r))
        if (r.left, r.top, r.right - r.left, r.bottom - r.top) == (nx, 0, nw, nh):
            return False
        u32.SetWindowPos(self.hwnd_notch, 0, nx, 0, nw, nh, 0x0010 | 0x0004)  # NOACTIVATE | NOZORDER
        return True

    def _atender_pedidos(self):
        while not self.pedidos.empty():
            p = self.pedidos.get()
            # o atalho mexe no overlay com um jogo ou app em tela cheia na frente (mesmo fora do modo jogo); senão, no menu
            if p == "overlay" or (p is None and (self._no_jogo or self._frente_cheia())):
                visivel = (self._no_jogo and self.cfg_overlay) or self.overlay_fora
                if not self._no_jogo:  # fora do modo jogo: mostra/esconde na hora, sem mexer na preferência do jogo
                    self.overlay_fora = not visivel
                    continue
                self.overlay_fora, self.cfg_overlay = False, not visivel
                try:  # guarda a escolha (a chave dos Ajustes acompanha)
                    arq = PASTA / "config.json"
                    cfg = json.loads(arq.read_text(encoding="utf-8"))
                    cfg["overlay_fps"] = self.cfg_overlay
                    arq.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
                except (OSError, ValueError) as e:
                    print("   HUD: não salvei o overlay:", e)
                continue
            self.fixo = (not self.visivel) if p is None else p  # o laço mostra/esconde
            if not self.fixo:
                self._ativo_ate = 0.0

    def _bandeja(self):
        """Ícone ao lado do relógio: clique mostra/minimiza o HUD; botão direito tem o menu."""
        try:
            import clr  # o pythonnet já veio com o pywebview
            clr.AddReference("System.Windows.Forms")
            clr.AddReference("System.Drawing")
            import System.Windows.Forms as WF
            from System.Drawing import Icon
            from System.Threading import ApartmentState, Thread, ThreadStart
        except Exception as e:
            print("   HUD: sem ícone na bandeja:", e)
            return
        if not ICONE.exists():
            from PIL import Image, ImageDraw
            im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.ellipse((2, 2, 61, 61), fill=(5, 13, 20, 255), outline=(0, 216, 255, 255), width=6)
            d.ellipse((20, 20, 43, 43), fill=(0, 216, 255, 255))
            im.save(ICONE, sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])

        def rodar():
            self.icone = WF.NotifyIcon()
            self.icone.Icon = Icon(str(ICONE))
            self.icone.Text = "Jarvis (clique: mostrar/minimizar)"
            menu = WF.ContextMenuStrip()
            for texto, acao in (("Mostrar / minimizar HUD", self.alternar),
                                (f"Mostrar / ocultar overlay de FPS ({self.atalho} no jogo)", self.alternar_overlay),
                                ("Ajustes", self._abrir_ajustes),
                                ("Reiniciar o Jarvis", lambda: self._sair(True)), ("Sair do Jarvis", self._sair)):
                item = WF.ToolStripMenuItem(texto)
                item.Click += lambda s, e, a=acao: a()
                menu.Items.Add(item)
            self.icone.ContextMenuStrip = menu
            self.icone.MouseClick += lambda s, e: self.alternar() if e.Button == WF.MouseButtons.Left else None
            self.icone.Visible = True
            WF.Application.Run()  # laço de mensagens só do ícone

        t = Thread(ThreadStart(rodar))
        t.SetApartmentState(ApartmentState.STA)
        t.IsBackground = True
        t.Start()

    def _mostrar(self, janela, titulo, atravessar):
        janela.show()
        self._preparar(titulo, atravessar)  # o WinForms pode religar o botão na barra ao reaparecer

    def _sob_a_pilula(self):
        """True se a janela da frente (de outro programa) passa por baixo da pílula, ex.: navegador maximizado."""
        h = u32.GetForegroundWindow()
        if not h or not self.hwnd_notch or u32.IsIconic(h):
            return False
        pid = wt.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        classe = ctypes.create_unicode_buffer(64)
        u32.GetClassNameW(h, classe, 64)
        if pid.value == os.getpid() or classe.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            return False
        j, p = wt.RECT(), wt.RECT()
        # borda visível (sem a sombra invisível de 8 px), senão uma janela logo abaixo contaria
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 9, ctypes.byref(j), ctypes.sizeof(j)):
            u32.GetWindowRect(h, ctypes.byref(j))
        u32.GetWindowRect(self.hwnd_notch, ctypes.byref(p))
        altura = round(PILULA[True][1] * self.kp)  # a parte visível é só a pílula, não a janela toda
        return j.left < p.right and j.right > p.left and j.top < p.top + altura and j.bottom > p.top

    @staticmethod
    def _preparar(titulo, atravessar):
        """Tira a janela da barra de tarefas/Alt+Tab e não deixa ela roubar o foco.
        atravessar=True (overlay do jogo): cliques passam."""
        hwnd = u32.FindWindowW(None, titulo)
        if not hwnd:
            print(f"   HUD: não achei a janela '{titulo}'.")
            return None
        visivel = u32.IsWindowVisible(hwnd)
        est = (u32.GetWindowLongW(hwnd, -20) | 0x80 | 0x08000000) & ~0x40000  # TOOLWINDOW|NOACTIVATE, sem APPWINDOW
        if atravessar:
            est |= 0x80000 | 0x20  # LAYERED | TRANSPARENT
        _sem_mica(hwnd)
        u32.ShowWindow(hwnd, 0)  # esconde para o Windows reler o estilo
        u32.SetWindowLongW(hwnd, -20, est)
        if atravessar:
            u32.SetLayeredWindowAttributes(hwnd, 0, 255, 2)  # LWA_ALPHA opaco: o anel liso do canto é opaco
        if visivel:
            u32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
        return hwnd

    def _frente_cheia(self):
        """Jogo ou app em tela cheia na frente, sem marcar o pid como jogo (o _jogo_na_frente guarda o último)."""
        antes = self._pid_jogo
        try:
            return self._jogo_na_frente() is not None
        finally:
            self._pid_jogo = antes

    def _jogo_na_frente(self):
        """PID do programa em primeiro plano se for um jogo da lista ou estiver em tela cheia; senão None."""
        import psutil, ctypes.wintypes as w
        from modo_jogo import tela_cheia
        pid = w.DWORD()
        u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), ctypes.byref(pid))
        try:
            nome = psutil.Process(pid.value).name().lower()
        except psutil.Error:
            return None
        if pid.value == os.getpid():  # uma janela do próprio Jarvis na frente não tira do jogo
            return self._pid_jogo if self._pid_jogo and psutil.pid_exists(self._pid_jogo) else None
        if nome in ("explorer.exe", "python.exe", "pythonw.exe", "jarvis.exe"):
            return None
        # quem já foi visto como jogo continua sendo: a detecção de tela cheia oscila (ex.: Assetto Corsa sem bordas)
        if pid.value == self._pid_jogo or nome in self.jogos or tela_cheia() or self._ocupa_tela():
            self._pid_jogo = pid.value
            return pid.value
        return None

    @staticmethod
    def _ocupa_tela():
        """True se a janela da frente cobre o monitor principal inteiro (tela cheia ou sem bordas).
        Janela maximizada normal não conta: deixa a barra de tarefas de fora e tem barra de título."""
        h = u32.GetForegroundWindow()
        if not h:
            return False
        classe = ctypes.create_unicode_buffer(64)
        u32.GetClassNameW(h, classe, 64)
        if classe.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            return False
        pid = wt.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value == os.getpid() or u32.IsZoomed(h) or (u32.GetWindowLongW(h, -16) & 0x00C00000) == 0x00C00000:
            # próprio Jarvis, janela maximizada (com a barra de tarefas escondida ela cobre a tela) ou com barra de título
            return False
        mon = u32.MonitorFromWindow(h, 0)  # 0 = nenhum se a janela não estiver em monitor algum
        if not mon or mon != u32.MonitorFromPoint(wt.POINT(0, 0), 1):  # a pílula fica no monitor principal
            return False
        info = (ctypes.c_long * 10)(40)  # MONITORINFO: cbSize, rcMonitor(4), rcWork(4), dwFlags
        u32.GetMonitorInfoW(mon, info)
        r = wt.RECT()
        u32.GetWindowRect(h, ctypes.byref(r))
        return r.left <= info[1] and r.top <= info[2] and r.right >= info[3] and r.bottom >= info[4]


def rodar_janelas(thread_voz):
    """Thread principal: espera o HUD ser criado e abre a janela; sem HUD, só espera a voz terminar."""
    while thread_voz.is_alive() and not PRONTO.wait(0.5):
        pass
    if not PRONTO.is_set():
        return
    # a trilha de fundo da apresentação começa sozinha (sem isso o WebView2 só toca som depois de um clique)
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
        os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "") + " --autoplay-policy=no-user-gesture-required").strip()
    try:
        # private_mode=False: o login do WhatsApp Web fica salvo entre uma abertura e outra (pasta local, fora do Git)
        webview.start(gui="edgechromium", private_mode=False, storage_path=str(PASTA / "dados_webview"))
    except Exception as e:
        print("   HUD: a janela HTML não abriu:", e)
    thread_voz.join()
