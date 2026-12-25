"""JARVIS - assistente de voz local.   python jarvis.py   |   python jarvis.py --texto"""
import json, os, queue, re, sys, threading, time
from pathlib import Path

# antes de qualquer numpy: o OpenBLAS do numpy e o do scipy (openWakeWord) reservam memória para cada um dos núcleos,
# ~1 GB a mais, e o Jarvis não faz conta pesada no processador (o benchmark libera os núcleos só durante o teste)
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

PASTA = Path(__file__).resolve().parent
NA_JANELA = sys.stdout is not None
if not NA_JANELA:  # aberto sem janela (pythonw): tudo vai para jarvis.log
    try:  # guarda o log da vez anterior: os problemas costumam ser notados depois de reiniciar
        (PASTA / "jarvis.log").replace(PASTA / "jarvis.anterior.log")
    except OSError:
        pass
    sys.stdout = sys.stderr = open(PASTA / "jarvis.log", "w", encoding="utf-8", errors="replace", buffering=1)
else:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
try:  # HUD nítido e prints de tela no tamanho real em monitores com escala (125%, 150%...)
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    ctypes.windll.kernel32.SetConsoleTitleW("JARVIS")  # antes vinha do iniciar.bat; tela.digitar usa o título
except Exception:
    pass

import cofre, hello
from cerebro import Cerebro
from ferramentas import Ferramentas
from lembretes import Lembretes

if not (PASTA / "config.json").exists():  # primeira vez (baixado do GitHub): começa pelo exemplo
    (PASTA / "config.json").write_bytes((PASTA / "config.exemplo.json").read_bytes())
CFG = json.loads((PASTA / "config.json").read_text(encoding="utf-8"))
if CFG.get("modo") == "local":  # Modo Local: IA no PC. O arquivo guarda as escolhas do Híbrido para a volta
    # a voz é a da Microsoft (voz_online, pela internet), com o Kokoro sem internet; voz_online vazio = só o Kokoro
    CFG.update(cerebro_online=None, voz_elevenlabs=None)
# o arquivo de log fica no disco em texto puro: o que foi dito só entra nele se o usuário pedir ("falas_no_log": true)
MOSTRAR_FALAS = NA_JANELA or CFG.get("falas_no_log", False)


def abrir_ollama():
    """O Ollama nem sempre sobe com o Windows: sem ele não há IA local (nem a reserva do Claude)."""
    import os, subprocess
    exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama app.exe"
    if exe.exists():
        print("   Ollama fechado; abrindo.")
        subprocess.Popen([str(exe)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def aquecer(cer, sair_se_falhar=True):
    """Carrega a IA. Ao ligar o PC o Ollama pode demorar a subir, então tenta por até 90 s (e o abre, se preciso)."""
    print("Carregando a IA (a primeira vez demora)...")
    fim, abriu = time.time() + 90, False
    while True:
        try:
            cer.aquecer()
            return True
        except Exception as e:
            if not abriu and "connect" in str(e).lower():
                abriu = True
                abrir_ollama()
            if time.time() > fim:
                msg = f"Não consegui falar com o Ollama: {e}\nAbra o programa Ollama e confira se rodou o instalar.bat."
                if sair_se_falhar:
                    sys.exit(msg)
                print("   " + msg)
                return False
            time.sleep(3)


def trocar_ia_local(cer, falar):
    """Roda do HUD: passa para o próximo modelo de "modelos_locais", salva no config e já carrega."""
    lista = CFG.get("modelos_locais") or [CFG["modelo_ia"]]
    atual = CFG["modelo_ia"]
    novo = lista[(lista.index(atual) + 1) % len(lista)] if atual in lista else lista[0]
    if novo == atual:
        return falar("Só há um modelo local na lista.")
    with cer.trava:  # espera a resposta em andamento terminar
        try:
            cer.cli.generate(model=atual, keep_alive=0)  # libera a memória do modelo antigo
        except Exception:
            pass
        CFG["modelo_ia"] = novo  # o cérebro usa este mesmo dicionário
    arq = PASTA / "config.json"
    cfg = json.loads(arq.read_text(encoding="utf-8"))
    cfg["modelo_ia"] = novo
    arq.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    nome = ("Nemotron da NVIDIA" if novo.startswith("nemotron")
            else novo.split("-")[0].replace(":", " ").replace("qwen", "Qwen "))  # qwen3.5:9b -> Qwen 3.5 9b
    print(f"   IA local: {atual} -> {novo}")
    if not getattr(cer, "usando_local", True):  # o Claude está respondendo: a local só carrega se precisar
        return falar(f"IA local trocada para {nome}. Ela assume quando o Claude estiver fora.")
    falar(f"Carregando o {nome}.")
    try:
        Cerebro.aquecer(cer)
        falar("Pronto.")
    except Exception as e:
        print("   Erro ao carregar a IA local:", e)
        falar("Não consegui carregar esse modelo. Confira se ele foi baixado no Ollama.")


AVISOS_INICIO = []  # o que falar depois de ligar: cofre trancado, arquivo alterado


def abrir_cofre():
    aviso_cofre = hello.destrancar(CFG.get("cofre_hello", False))
    mudou = hello.conferir()
    if mudou == ["(primeiro registro)"]:
        mudou = "Criei o registro dos meus arquivos e aviso se algum mudar."
    elif mudou:
        print("   Arquivos alterados:", ", ".join(mudou))
        mudou = (f"Atenção: {len(mudou)} dos meus arquivos mudaram desde a última conferência. Se não foi uma atualização sua, "
                 "me feche e passe o antivírus. A lista está em Ajustes, Segurança.")
    AVISOS_INICIO.extend(filter(None, (aviso_cofre, mudou)))
    for a in AVISOS_INICIO:
        print("   " + a)


def montar(carregar_ia=True):
    abrir_cofre()
    for arq in (*PASTA.glob("chave_*.txt"), PASTA / "contatos.json", PASTA / "memoria.json"):
        cofre.chave(arq)  # o que ainda estiver em texto puro é criptografado já ao abrir, não só no primeiro uso
    lem = Lembretes(PASTA / "lembretes.json")
    fer = Ferramentas(PASTA, lem, CFG)
    fer.log_completo = MOSTRAR_FALAS
    if CFG.get("cerebro_online"):
        from cerebro_claude import CerebroClaude
        cer = CerebroClaude(CFG, fer)
    else:
        cer = Cerebro(CFG, fer)
    if carregar_ia:
        aquecer(cer)
    return lem, fer, cer


def aviso(i):
    return f"{CFG['como_te_chamar']}, lembrete: {i['texto']}."


def avisar_lembretes(lem, repetir_apos, dizer, celular=None):
    """Fala os lembretes que venceram e insiste nos que ninguém respondeu. repetir_apos: {id: (próxima hora, vezes)}."""
    novos = lem.vencidos()
    for i in novos:
        dizer(i)
        repetir_apos[i["id"], i["quando"]] = (time.time() + (20 if i.get("urgente") else 60), 1)
        if celular:  # também no celular, caso esteja longe do PC
            celular(aviso(i))
    with lem.trava:
        ativos = list(lem.ativos)
    for i in ativos:
        chave = i["id"], i["quando"]
        quando, vezes = repetir_apos.get(chave, (0, 1))
        if i in novos or time.time() < quando:
            continue
        if vezes >= (60 if i.get("urgente") else 5):  # ninguém no PC: desiste (~20 min o urgente, ~5 min o normal)
            with lem.trava:
                lem.ativos = [a for a in lem.ativos if a is not i]
            repetir_apos.pop(chave, None)
            continue
        dizer(i)
        repetir_apos[chave] = (time.time() + (20 if i.get("urgente") else 60), vezes + 1)
    return bool(novos)


def modo_texto():
    lem, fer, cer = montar()
    estado = {"jogo": False}
    fer.estado = lambda: "jogo" if estado["jogo"] else "normal"

    def vigiar():
        repetidos = {}
        while True:
            avisar_lembretes(lem, repetidos, lambda i: print("\nJARVIS:", aviso(i)))
            time.sleep(1)
    threading.Thread(target=vigiar, daemon=True).start()
    print("Digite (ou 'sair').")
    while (t := input("VOCÊ: ").strip()).lower() != "sair":
        if not t:
            continue
        if estado["jogo"]:
            print("   Saindo do modo jogo...")
            aquecer(cer, sair_se_falhar=False)
            estado["jogo"] = False
        cer.responder(t, threading.Event(), lambda f: print("JARVIS:", f))
        if fer.pedido_modo_jogo:
            fer.pedido_modo_jogo = False
            cer.descarregar()
            estado["jogo"] = True
            print("   == MODO JOGO: IA fora da memória. Digite qualquer coisa para voltar.")


def modo_voz():
    import sounddevice as sd
    from voz import (Boca, Gravador, Interrupcao, Ouvido, Vigia, Volume, BLOCO, TAXA, dispositivos_padrao, incompleta)
    from modo_jogo import Vigilante

    hud = None
    if CFG.get("hud", True) or CFG.get("hud_atalho"):
        try:
            from hud_web import HUD  # HTML fluido (WebView2)
        except Exception as e:
            print(f"   HUD novo indisponível ({e}); usando o HUD clássico.")
            from hud import HUD
        from sensores import Sensores
        hud = HUD(CFG, Sensores(CFG))
        hud.estado = "carregando"
        print(f"HUD ligado ({CFG.get('hud_atalho', 'ctrl+shift+h')} mostra/esconde).")

    vig = Vigilante(CFG)
    motivo_inicial = vig.motivo(em_jogo=False) if vig.ativo else None
    estado = {"jogo": "auto" if motivo_inicial else None}   # None, "auto" ou "manual"
    if motivo_inicial:
        print(f"Começando em MODO JOGO ({motivo_inicial}): a IA e o reconhecimento ficam fora da memória.")
    lem, fer, cer = montar(carregar_ia=not motivo_inicial)
    fer.estado = lambda: "jogo" if estado["jogo"] else "normal"
    vig.gpu = lambda: fer.sensores.gpu()  # uso da placa de vídeo: segura o modo jogo enquanto o PC está carregado
    if hud:
        fer.hud_obj, fer._sensores = hud, hud.sens
        hud.fer, hud.cer = fer, cer  # a Ilha mostra a confirmação pendente e limpa a conversa
        hud.lembretes = lem  # a janela de lembretes do Holodesk

    def marcar(e):
        if hud:
            hud.estado = e
    print("Carregando ouvido e voz...")
    ouvido, boca, vigia = Ouvido(CFG, carregar=not motivo_inicial), Boca(CFG, PASTA), Vigia()
    boca.mostrar = MOSTRAR_FALAS
    barge = Interrupcao()  # percebe o usuário falando por cima do Jarvis
    if hud:
        hud.boca = boca  # a apresentação acompanha a frase que está tocando e cala a voz se for fechada
        if hasattr(hud, "ao_falar"):
            boca.ao_falar = hud.ao_falar  # a interface nova e a Ilha mostram a resposta em texto
    bot = None
    try:  # falar com o Jarvis pelo celular (só liga se existir chave_telegram.txt)
        from telegram_bot import BotTelegram
        bot = BotTelegram(PASTA, CFG, cer, fer, ouvido, boca)
        if not bot.iniciar():
            bot = None
    except Exception as e:
        print(f"   Telegram: não iniciou ({e}).")
    fer.bot = bot
    try:  # WhatsApp oficial (só liga se existir chave_whatsapp.txt completo)
        from whatsapp_bot import BotWhatsApp
        BotWhatsApp(PASTA, CFG, cer, fer, ouvido, boca).iniciar()
    except Exception as e:
        print(f"   WhatsApp: não iniciou ({e}).")
    fer.avisar = lambda t: boca.falar(t, threading.Event())  # conversões longas avisam quando terminam
    from avisos import Avisos
    Avisos(CFG, fer.sensores, lambda t: boca.falar(t, threading.Event()),
           (lambda t: bot.avisar(t, "⚠️", forcar=True)) if bot else None).iniciar()
    fila, dispensado = queue.Queue(), threading.Event()
    arq_bom_dia = PASTA / "ultimo_bom_dia.txt"

    def primeira_do_dia():
        """True na primeira conversa da manhã (5h às 12h); marca o dia para não repetir."""
        hoje = time.strftime("%Y-%m-%d")
        if not CFG.get("bom_dia", True) or not 5 <= time.localtime().tm_hour < 12 or (arq_bom_dia.exists() and arq_bom_dia.read_text().strip() == hoje):
            return False
        arq_bom_dia.write_text(hoje)
        return True

    volume, resto = Volume(), {"t": "", "vezes": 0}  # resto: frase pega no meio, esperando o fim

    def ignorar(motivo):  # não era com ele: volta a esperar o "hey Jarvis" em vez de abrir outra conversa
        dispensado.set()
        print(f"   (fala ignorada: {motivo})")

    def atender(audio, cancelar, por_cima=False, conversa_aberta=False, comeco=""):
        try:
            t0 = time.time()
            esperado = bool(fer.pendente or lem.ativos)  # ele perguntou algo: "sim" e "ok" são curtos e valem
            exigente = bool(por_cima or conversa_aberta or comeco) and not esperado and not fer.ditando
            t = ""
            if audio is not None and not (exigente and volume.longe(audio)):
                t = ouvido.transcrever(audio, exigente=exigente)
            if cancelar.is_set():
                return
            if por_cima and boca.eco(t):  # o "usuário" que interrompeu era a própria voz dele voltando pelo microfone
                return ignorar("eco da própria voz")
            if comeco:
                t = f"{comeco.rstrip(' .…,')} {t}".strip()
            if len(t) < 2:
                return ignorar("baixa, curta ou sem clareza") if exigente else None
            if audio is not None and not exigente and not comeco:
                volume.aprender(audio)
            if incompleta(t) and audio is not None and resto["vezes"] < 2 and not fer.ditando and not esperado:
                resto.update(t=t, vezes=resto["vezes"] + 1)  # o laço ouve mais um pouco e junta
                return
            resto["vezes"] = 0
            print("\nVOCÊ:", t if MOSTRAR_FALAS else f"[{len(t.split())} palavras]", f"  ({time.time() - t0:.1f} s para entender)")
            if hud:
                hud.voce = (time.time(), t)  # a interface nova mostra o pedido falado na conversa
            if re.search(r"\bdispensad[oa]s?\b", t, re.I):  # "dispensado": responde e para de ouvir até o próximo "hey Jarvis"
                dispensado.set()
                boca.falar(f"Às ordens, {CFG['como_te_chamar']}.", cancelar)
                return
            if fer.ditando:  # modo ditado: digita a fala, sem passar pela IA
                if re.search(r"\b(fim|termina\w*|para\w*|encerra\w*|sai\w*)( d[oe])? ditado\b", t, re.I):
                    fer.ditando = False
                    boca.falar("Ditado encerrado.", cancelar)
                else:
                    import tela
                    r = tela.digitar(t.strip() + " ")
                    if r.startswith("ERRO"):
                        boca.falar("Clique onde quer que eu digite, senhor.", cancelar)
                return
            if primeira_do_dia():
                t = ("(primeira conversa do dia: comece dando bom dia e um resumo curto do dia, em até três frases, "
                     "usando resumo_do_dia; depois atenda o pedido, se houver) " + t)
            t1, primeira = time.time(), []

            def falar(f):
                if not primeira:  # mostra na janela quanto a resposta demorou a começar
                    primeira.append(f)
                    print(f"   (primeira frase em {time.time() - t1:.1f} s)")
                    if hud:
                        hud.latencia = time.time() - t1
                boca.falar(f, cancelar)
            cer.responder(t, cancelar, falar)
        except Exception as e:
            print("   Erro:", e)
            boca.falar("Tive um problema técnico. Veja a mensagem na janela.", cancelar)

    def esvaziar():
        while not fila.empty():
            fila.get_nowait()

    def entrar_jogo(tipo, motivo):
        boca.falar("Modo jogo ativado. Diga hey Jarvis quando quiser que eu volte.", threading.Event())
        boca.esperar()
        print(f"\n== MODO JOGO ({motivo}): liberando memória...")
        ouvido.descarregar()
        boca.descarregar()
        fer.parar_geracao()  # imagem ou vídeo em andamento: o processo do gerador sai e leva a RAM e a VRAM junto
        try:
            cer.descarregar()
        except Exception as e:
            print("   Não consegui descarregar a IA:", e)
        try:  # devolve ao jogo a RAM que as bibliotecas da placa ainda seguram (~0,6 GB); volta sozinha se precisar
            import ctypes
            ctypes.windll.kernel32.K32EmptyWorkingSet(ctypes.c_void_p(-1))
        except Exception:
            pass
        estado["jogo"] = tipo
        marcar("jogo")
        print('   Dormindo. Diga "hey Jarvis" para voltar.')

    def sair_jogo(manual):
        tipo = estado["jogo"]
        marcar("carregando")
        print("\n== Saindo do modo jogo: carregando a IA e o reconhecimento (uns 30 s)...")
        boca.falar(f"Voltando, {CFG['como_te_chamar']}. Um instante.", threading.Event())
        ouvido.carregar()
        aquecer(cer, sair_se_falhar=False)
        estado["jogo"] = None
        if manual and tipo == "auto":
            vig.suprimir()   # não volta sozinho para o modo jogo enquanto o motivo atual continuar
        esvaziar()
        vigia.vad.reset_states()
        print("   Pronto.")

    cancelar, tarefa, grav, conversa = threading.Event(), None, None, False
    proxima_checagem = 0.0
    repetidos = {}

    def dizer_lembrete(i):
        for freq in (880, 660, 880) if i.get("urgente") else (660,):
            boca.bipe(freq)
        boca.falar(aviso(i), cancelar)

    abaixador = None
    if CFG.get("abaixar_musica", True):
        import central
        abaixador = central.Abaixador()

    def abrir_mic(reiniciar=False):
        if reiniciar:  # depois de hibernar/suspender o Windows recria os dispositivos: o PortAudio relê a lista
            sd._terminate()
            sd._initialize()
        mic = CFG["microfone"]
        try:
            sd.query_devices(mic, "input")
        except Exception:  # microfone do config desconectado: usa o padrão do Windows
            print(f"   Microfone '{mic}' não encontrado; usando o padrão do Windows.")
            mic = None
        return sd.InputStream(samplerate=TAXA, channels=1, dtype="int16", blocksize=BLOCO, device=mic,
                              callback=lambda d, *_: fila.put(d[:, 0].copy()))

    def reabrir_mic(antigo):
        antigo.close()
        try:
            novo = abrir_mic(reiniciar=True)
            novo.start()
            print("   Microfone reaberto.")
            return novo
        except Exception as e:
            print("   Microfone ainda indisponível:", e)
            return antigo  # tenta de novo daqui a pouco

    def tempo_dormindo():  # segundos que o PC passou suspenso/hibernado desde que ligou
        import ctypes
        k = ctypes.windll.kernel32
        k.GetTickCount64.restype = ctypes.c_ulonglong
        sem_sono = ctypes.c_ulonglong()
        k.QueryUnbiasedInterruptTime(ctypes.byref(sem_sono))  # não conta o tempo dormindo
        return k.GetTickCount64() / 1000 - sem_sono.value / 1e7

    def padrao_agora():
        try:
            return dispositivos_padrao()
        except Exception:
            return None

    sem_audio, ultimo = 0, tempo_dormindo()
    padrao, proxima_padrao = padrao_agora(), time.time() + 2
    with abrir_mic() as stream:
        if estado["jogo"]:
            print('\nModo jogo: diga "hey Jarvis" para acordar. Ctrl+C para sair.')
        else:
            boca.falar(f"Sistemas online. Às suas ordens, {CFG['como_te_chamar']}.", cancelar)
            print('\nDiga "hey Jarvis" e o seu pedido. Ctrl+C para sair.')
        for a in AVISOS_INICIO:
            boca.falar(a, cancelar)
        while True:
            # o PC voltou da hibernação/suspensão ou o microfone parou de mandar som: reabre
            dormiu, trocou = tempo_dormindo(), False
            # microfone ou alto-falante padrão trocado no Windows (ou fone conectado). Só em silêncio: reiniciar o
            # PortAudio com uma frase tocando em outra thread pode derrubar o processo
            if time.time() > proxima_padrao and not boca.ocupada() and not grav:
                proxima_padrao, agora = time.time() + 2, padrao_agora()
                trocou, padrao = agora is not None and agora != padrao, agora or padrao
                if trocou:
                    print("   O dispositivo de áudio padrão do Windows mudou.")
            if dormiu - ultimo > 2 or sem_audio >= 5 or trocou:
                stream, sem_audio = reabrir_mic(stream), 0
                esvaziar()
            ultimo = dormiu
            try:
                bloco = fila.get(timeout=1)
                sem_audio = 0
                if hud:
                    hud.nivel_mic = float(bloco.std())  # volume do microfone: a esfera da interface pulsa com a sua voz
            except queue.Empty:
                sem_audio += 1
                continue
            if hud:  # o que o HUD mostra na linha JARVIS
                hud.estado = ("jogo" if estado["jogo"] else "ouvindo" if grav else "falando" if boca.ocupada()
                              else "pensando" if tarefa and tarefa.is_alive() else "pronto")
                online = not getattr(cer, "usando_local", True) and time.time() > getattr(cer, "offline_ate", 0)
                nome = re.sub(r"-(\d+)-(\d+)$", r" \1.\2", CFG.get("cerebro_online") or "").replace("-", " ")
                hud.cerebro = f"IA: {nome.upper()} · NUVEM" if online else f"IA: {CFG['modelo_ia'].upper()} · LOCAL"

            if abaixador:
                abaixador.pedir(not estado["jogo"] and (bool(grav) or boca.ocupada()))

            # ---------- modo jogo: só escuta o "hey Jarvis" e avisa lembretes ----------
            if estado["jogo"]:
                # PC carregado (jogo rodando): o som do jogo não pode acordá-lo; só um "hey Jarvis" bem claro
                limite = CFG.get("sensibilidade_hey_jarvis_em_carga", 0.9) if vig.carga_alta else CFG["sensibilidade_hey_jarvis"]
                if vigia.acordou(bloco, limite):
                    boca.bipe()
                    sair_jogo(manual=True)
                    cancelar = threading.Event()
                    boca.falar("Pronto. Pode falar.", cancelar)
                    boca.esperar()
                    esvaziar()
                    grav, conversa, tarefa = Gravador(CFG["silencio_para_terminar"], 6), False, None
                    print("   ...ouvindo")
                    continue
                avisar_lembretes(lem, repetidos, dizer_lembrete, bot and bot.avisar)
                if time.time() >= proxima_checagem:
                    proxima_checagem = time.time() + 5
                    acao, _ = vig.decidir(em_jogo=True)
                    if acao == "sair" and estado["jogo"] == "auto":
                        sair_jogo(manual=False)
                        boca.falar(f"De volta, {CFG['como_te_chamar']}.", cancelar)
                continue

            # ---------- modo normal ----------
            # enquanto ele fala, o microfone também capta a voz dele e abafa o "hey Jarvis": limite mais baixo
            limite = CFG.get("sensibilidade_interromper", 0.3) if boca.ocupada() else CFG["sensibilidade_hey_jarvis"]
            # na apresentação o eco da própria voz chegava a disparar o "hey Jarvis" (limite baixo) e a cortava;
            # ela só para com Esc / duplo clique
            apres = bool(hud and getattr(hud, "_apres", None))
            if time.time() < boca.nome_ate or apres:  # a frase tocando agora tem "Jarvis": não se interrompe com a própria voz
                limite = 1.01
            pelo_hud = bool(hud and getattr(hud, "pedido_ouvir", False))  # "FALAR" na roda / clique no orbe
            if pelo_hud:
                hud.pedido_ouvir = False
            if hud and getattr(hud, "pedido_parar", False):  # Esc na interface nova: para de ouvir e de falar
                hud.pedido_parar = False
                cancelar.set()
                cancelar, grav, conversa, tarefa = threading.Event(), None, False, None
                boca.calar()
                print("   ...parado pela interface")
                continue
            if hud and getattr(hud, "pedido_ia", False):  # "IA LOCAL" na roda
                hud.pedido_ia = False
                cancelar.set()
                cancelar, grav, conversa = threading.Event(), None, False
                tarefa = threading.Thread(target=trocar_ia_local, daemon=True,
                                          args=(cer, lambda f, c=cancelar: boca.falar(f, c)))
                tarefa.start()
                continue
            if hud and getattr(hud, "comandos", None) and not hud.comandos.empty():  # outro botão da roda
                cancelar.set()
                cancelar, grav, conversa = threading.Event(), None, False
                texto = hud.comandos.get()
                print("\nHUD:", texto if MOSTRAR_FALAS else "[pedido]")
                tarefa = threading.Thread(target=cer.responder, daemon=True,
                                          args=(texto, cancelar, lambda f, c=cancelar: boca.falar(f, c)))
                tarefa.start()
                continue
            if pelo_hud or vigia.acordou(bloco, limite):
                cancelar.set()               # interrompe o que ele estiver falando
                cancelar = threading.Event()
                tarefa, conversa = None, False
                resto.update(t="", vezes=0)
                dispensado.clear()
                vigia.vad.reset_states()
                boca.bipe()
                grav = Gravador(CFG["silencio_para_terminar"], 6)
                print("   ...ouvindo")
                continue
            if grav:
                fim = grav.por(bloco, vigia.voz(bloco))
                if fim == "pronto":
                    tarefa = threading.Thread(target=atender, daemon=True,
                                              args=(grav.audio(), cancelar, getattr(grav, "por_cima", False),
                                                    getattr(grav, "aberta", False), getattr(grav, "comeco", "")))
                    tarefa.start()
                    conversa = True
                elif fim and getattr(grav, "comeco", ""):  # não veio o fim da frase: atende o que tem
                    tarefa = threading.Thread(target=atender, daemon=True,
                                              args=(None, cancelar, False, False, grav.comeco))
                    tarefa.start()
                    conversa = True
                if fim:
                    grav = None
                    if fim == "nada" and not conversa:
                        print("   ...em espera")
            elif boca.ocupada() and not apres and CFG.get("interromper_falando", True) and \
                    barge.por(bloco, vigia.voz(bloco), boca.nivel_saida()):
                # falou por cima dele: para a fala e já grava o pedido novo, desde o começo da frase
                cancelar.set()
                cancelar = threading.Event()
                boca.calar()
                tarefa, conversa = None, False
                resto.update(t="", vezes=0)
                dispensado.clear()
                grav = Gravador(CFG["silencio_para_terminar"], 6)
                grav.por_cima = True
                for b in barge.recentes:
                    grav.por(b, 1.0)
                print("   ...interrompido, ouvindo")
            elif (tarefa and tarefa.is_alive()) or boca.ocupada():
                pass                         # pensando ou falando
            elif resto["t"]:                 # a frase veio pela metade: ouve o resto
                grav, conversa, tarefa = Gravador(CFG["silencio_para_terminar"], 2.5), False, None
                grav.comeco, resto["t"] = resto["t"], ""
            elif fer.pedido_modo_jogo:       # pediu "modo jogo" por voz
                fer.pedido_modo_jogo, conversa, tarefa = False, False, None
                entrar_jogo("manual", "pedido por voz")
            elif conversa and dispensado.is_set():  # disse "dispensado": não abre a conversa
                conversa, tarefa = False, None
                dispensado.clear()
                print("   ...em espera")
            elif conversa:                   # terminou de responder: ouve a continuação sem precisar chamar
                conversa, tarefa = False, None
                time.sleep(0.25)
                esvaziar()
                vigia.vad.reset_states()
                esperado = bool(fer.pendente or lem.ativos)
                grav = Gravador(CFG["silencio_para_terminar"], 60 if fer.ditando else 6 if esperado else CFG["segundos_de_conversa_aberta"],
                                exigente=not esperado and not fer.ditando)
                grav.aberta = True
            else:
                if avisar_lembretes(lem, repetidos, dizer_lembrete, bot and bot.avisar):
                    conversa = True  # já ouve o "ok" ou o "mais 5 minutos", sem precisar chamar
                if time.time() >= proxima_checagem:
                    proxima_checagem = time.time() + 5
                    acao, motivo = vig.decidir(em_jogo=False)
                    if acao == "entrar":
                        entrar_jogo("auto", motivo)


def _voz_em_thread():
    import os, subprocess, traceback
    import psutil
    try:
        modo_voz()
    except Exception:
        erro = traceback.format_exc()
        print(erro)
        with open(PASTA / "jarvis.erro.log", "a", encoding="utf-8") as f:  # não é sobrescrito ao reiniciar
            f.write(f"--- {time.strftime('%d/%m/%Y %H:%M:%S')}\n{erro}\n")
        # logo após ligar o PC o microfone/rede podem ainda não estar prontos: tenta de novo uma vez
        if time.time() - psutil.boot_time() < 15 * 60 and not os.environ.get("JARVIS_REINICIO"):
            print("Falhou logo após ligar o PC; tentando de novo em 30 s.")
            time.sleep(30)
            exe = PASTA / "venv" / "Scripts" / os.path.basename(sys.executable)  # o do venv, com as bibliotecas
            subprocess.Popen([str(exe if exe.exists() else sys.executable), *sys.argv], cwd=PASTA,
                             env={**os.environ, "JARVIS_REINICIO": "1"})
    finally:
        os._exit(0)  # a voz parou: fecha também a janela do HUD


if __name__ == "__main__":
    try:
        if "--texto" in sys.argv:
            modo_texto()
        else:
            # o HUD em HTML precisa da thread principal; a voz roda ao lado
            voz = threading.Thread(target=_voz_em_thread, daemon=True, name="voz")
            voz.start()
            try:
                import hud_web
                hud_web.rodar_janelas(voz)
            except Exception:  # sem pywebview/WebView2: a voz segue (com o HUD clássico)
                voz.join()
    except (KeyboardInterrupt, EOFError):
        print("\nAté logo.")
