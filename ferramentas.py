"""Tudo o que o Jarvis sabe FAZER. Para ensinar algo novo: crie um método e
adicione uma linha em ESQUEMAS no fim do arquivo."""
import ctypes, difflib, json, os, re, shutil, subprocess, time, unicodedata, webbrowser
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus, urlparse

import psutil

import cofre

PERIGOSAS = {"limpar_pc", "energia", "enviar_whatsapp", "delegar_a_ia", "trocar_modo"}  # sempre pedem "sim" antes (fechar_app não: ele só pede para o app fechar)
# trazem texto de fora (site, tela, notificação, área de transferência), que pode esconder ordens para a IA
LEEM_DE_FORA = {"ler_tela", "ver_tela", "pesquisar_web", "noticias", "ler_notificacoes", "area_transferencia",
                "resumo_do_dia", "emails", "todoist", "notion", "github"}
# se algo de fora foi lido no mesmo pedido, estas ações pedem "sim": a ordem pode ter vindo do conteúdo, não do usuário
SENSIVEIS = {"digitar", "memorizar", "esquecer", "criar_rotina", "rotina", "fechar_app", "abrir_site", "abrir_arquivo",
             "abrir_app", "enviar_print_telegram", "escrever_nota", "criar_documento", "apagar_nota", "converter_arquivo",
             "casa", "alexa", "todoist", "notion", "automacao"}
SO_LEEM = {"listar", "buscar", "ler", "estado"}  # ações de leitura das ferramentas acima: não mudam nada, não perguntam
NAO_FECHAR = {"explorer", "svchost", "csrss", "winlogon", "wininit", "lsass", "services",
              "dwm", "system", "smss", "ollama", "ollama app", "python", "pythonw", "jarvis", "cmd",
              "windowsterminal", "conhost", "registry"}
APELIDOS = {"navegador": "chrome", "vscode": "visual studio code", "vs code": "visual studio code",
            "explorador de arquivos": "file explorer", "zap": "whatsapp", "word": "word"}
NAO_ABRIR = {".exe", ".bat", ".cmd", ".com", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".hta", ".msi",
             ".scr", ".reg", ".lnk", ".url", ".pif", ".jar", ".cpl", ".py", ".pyw"}
TECLAS = {"aumentar_volume": 0xAF, "diminuir_volume": 0xAE, "mudo": 0xAD,
          "proxima": 0xB0, "anterior": 0xB1, "tocar_pausar": 0xB3}
NUMEROS = {"uma": 1, "um": 1, "dois": 2, "duas": 2, "tres": 3, "cinco": 5, "dez": 10, "quinze": 15, "vinte": 20, "trinta": 30,
           "quarenta": 40, "meia": 30}
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def normal(s):
    s = unicodedata.normalize("NFD", str(s).lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn").strip()


def melhor(nome, opcoes):
    """Acha o nome mais parecido (o reconhecimento de voz erra um pouco)."""
    n = normal(nome)
    n = APELIDOS.get(n, n)
    mapa = {normal(o): o for o in opcoes}
    if n in mapa:
        return mapa[n]
    contem = [k for k in mapa if re.search(r"\b" + re.escape(n), k)
              and not re.search(r"uninstall|desinstalar", k)]
    if contem:
        return mapa[min(contem, key=len)]
    perto = difflib.get_close_matches(n, mapa, 1, 0.72)
    return mapa[perto[0]] if perto else None


def _pasta_documentos(csidl=5, reserva="Documents"):  # 5 Documentos, 39 Imagens, 14 Vídeos
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) == 0 and buf.value:
        return Path(buf.value)
    return Path.home() / reserva


class Ferramentas:
    def __init__(self, pasta, lembretes, cfg=None):
        self.pasta, self.cfg = Path(pasta), cfg or {}
        self.lembretes = lembretes
        self.arq_memoria = Path(pasta) / "memoria.json"
        self.notas = _pasta_documentos() / "Jarvis"
        self._apps = None
        self.pendente = None  # (nome, argumentos, validade)
        self.pedido_modo_jogo = False   # o jarvis.py olha isto depois de responder
        self.estado = lambda: "normal"  # o jarvis.py troca por uma função que diz o modo atual
        self.hud_obj = None             # o jarvis.py coloca o HUD aqui
        self._sensores = None
        self.imagem = None   # print da tela que o cérebro anexa ao resultado de ver_tela
        self.bot = None      # o jarvis.py coloca o bot do Telegram aqui
        self.ditando = False  # modo ditado: o jarvis.py digita cada fala em vez de mandar para a IA
        self.avisar = None    # o jarvis.py coloca uma função que fala um aviso (conversões longas terminando)
        self._desde_fora = 99  # pedidos desde que entrou texto de fora (ver LEEM_DE_FORA)
        self.gerador = None   # gerador.Gerador, criado no primeiro pedido de imagem ou vídeo
        self.log_completo = True  # o jarvis.py desliga quando a saída vai para o arquivo de log
        self.arq_pessoal = Path(pasta) / "pessoal.json"  # hábitos e datas
        self.tarefas_ia = {}  # claude_code.Tarefa por IA (claude, chatgpt, gemini): uma tarefa de cada por vez

    @property
    def sensores(self):
        if self._sensores is None:
            from sensores import Sensores
            self._sensores = Sensores(self.cfg)
        return self._sensores

    # ---------- execução e confirmação ----------
    @property
    def leu_de_fora(self):
        # o texto lido fica no histórico da IA pelos próximos ~6 pedidos: a ordem escondida pode agir depois
        return self._desde_fora < 6

    def novo_pedido(self):
        """O cérebro chama no começo de cada pedido do usuário."""
        self._desde_fora += 1

    def executar(self, nome, args):
        if nome not in NOMES:
            return "ERRO: ferramenta inexistente."
        externo = self.leu_de_fora and nome in SENSIVEIS and args.get("acao") not in SO_LEEM
        # o comando livre da Alexa pode comprar ou destrancar: pergunta sempre
        livre = nome == "alexa" and args.get("acao") == "comando"
        if nome in PERIGOSAS or nome in self.cfg.get("acoes_confirmar", []) or externo or livre:
            if nome in self.cfg.get("acoes_bloqueadas", []):
                return self._rodar(nome, args)  # bloqueada: nem pergunta (o _rodar recusa e registra)
            alvo = args.get("acao") or args.get("nome") or ""
            if nome == "enviar_whatsapp":
                from mensagens import achar_contato
                contato, _, erro = achar_contato(self.pasta, args.get("contato", ""), melhor)
                if erro:
                    return erro
                frase = f"enviar para {contato} no WhatsApp: {args.get('mensagem', '')}"
            elif nome == "energia":
                frase = "encerrar a sessão do Windows" if alvo == "sair" else f"{alvo} o computador"
            elif nome == "limpar_pc":
                arqs, soma, lixo, itens = self._lixo()
                if not arqs and not itens:
                    return "Não há nada para limpar."
                frase = (f"apagar de vez {len(arqs)} arquivos temporários antigos ({_tamanho(soma)}) e esvaziar a Lixeira "
                         f"({itens} itens, {_tamanho(lixo)}), sem volta")
            elif nome == "trocar_modo":
                frase = f"mudar para o Modo {'Local' if args.get('modo') == 'local' else 'Híbrido'} e reiniciar"
            else:
                detalhe = ", ".join(str(v) for v in args.values())[:120]
                frase = f"{nome.replace('_', ' ')}" + (f" ({detalhe})" if detalhe else "")
            self.pendente = (nome, args, time.time() + 40)
            aviso = "Isso veio de um conteúdo de fora. " if externo else ""
            self.pergunta = f"{aviso}Confirma que devo {frase}?"  # a Ilha mostra com os botões Sim/Não
            return f"CONFIRMAR: {self.pergunta}"
        r = self._rodar(nome, args)
        if nome in LEEM_DE_FORA and args.get("acao") not in ("criar", "concluir", "adicionar", "copiar"):
            self._desde_fora = 0
        return r

    def _rodar(self, nome, args):
        if nome in self.cfg.get("acoes_bloqueadas", []):  # vale também para os passos de rotina
            r = "ERRO: o usuário bloqueou esta ação nos Ajustes do Jarvis (aba Segurança)."
        else:
            try:
                r = str(getattr(self, nome)(**args))
            except Exception as e:
                r = f"ERRO ao executar {nome}: {e}"
        self._registrar(nome, args, r)
        return r

    @staticmethod
    def _esconder(nome, args, resultado):
        """O que não precisa ficar guardado: texto lido de fora, digitado, enviado ou memorizado."""
        if nome in LEEM_DE_FORA:  # pode trazer senha copiada, código de notificação etc.
            resultado = f"[{len(resultado)} caracteres lidos]"
        if nome in ("digitar", "area_transferencia", "escrever_nota", "criar_documento", "enviar_whatsapp", "memorizar", "esquecer",
                    "alexa", "notion", "todoist", "automacao"):
            args = {k: f"[{len(str(v))} caracteres]" if k in ("texto", "conteudo", "mensagem", "fato") else v for k, v in args.items()}
        return args, resultado

    def para_log(self, nome, args, r):
        """Linha da janela. No arquivo de log (sem janela) só vai o nome da ferramenta."""
        return f"   [{nome} {args}] {r}" if self.log_completo else f"   [{nome}] {'ERRO' if r.startswith('ERRO') else 'ok'}"

    def _registrar(self, nome, args, resultado):
        """Histórico de tudo o que o Jarvis fez (jarvis.acoes.log, só neste PC)."""
        try:
            arq = self.pasta / "jarvis.acoes.log"
            if arq.exists() and arq.stat().st_size > 1_000_000:
                arq.replace(self.pasta / "jarvis.acoes.anterior.log")
            args, resultado = self._esconder(nome, args, resultado)
            cofre.anexar(arq, f"{datetime.now():%d/%m/%Y %H:%M:%S}  {nome} {json.dumps(args, ensure_ascii=False)[:200]}"
                              f"  ->  {resultado[:150]}")
        except OSError:
            pass

    def resolver_pendente(self, fala):
        """Devolve o resultado se a fala respondeu a uma confirmação ou não precisa da IA; senão None."""
        fala = re.sub(r"^\(.*?\)\s*", "", fala)  # tira o aviso "(mensagem pelo Telegram...)"
        f = re.sub(r"[^\w ]", "", normal(fala)).strip()
        if not self.pendente:
            return self._direto(f)
        (nome, args, validade), self.pendente = self.pendente, None
        if time.time() > validade:
            return None
        if re.fullmatch(r"(sim|confirmo|confirmado|confirma|pode|claro|isso)( (sim|pode|confirmo|pode fechar|pode desligar|por favor|jarvis|senhor))*", f):
            return self._rodar(nome, args)
        if re.match(r"(nao|cancela|deixa|para|negativo)\b", f):
            return "Certo, cancelado."
        return None

    def _direto(self, f):
        """Sem passar pela IA: resposta a um lembrete que está apitando, ou a frase exata de uma rotina."""
        if self.lembretes.ativos:
            if re.fullmatch(r"(ok|okay|certo|feito|pronto|entendi|ja fiz|ja vi|para|parar|pode parar|sim|beleza|ta bom|obrigad[oa])"
                            r"( (jarvis|senhor|obrigad[oa]))*", f):
                return self.lembretes.atender()
            m = re.match(r"(?:adia\w*|adie|soneca|daqui a|(?:me )?lembr\w+ (?:de novo|depois)|mais(?= .*(?:minuto|hora)))\b(.*)", f)
            if m:
                n = re.search(r"\d+", m[1])
                n = int(n[0]) if n else next((v for k, v in NUMEROS.items() if re.search(rf"\b{k}\b", m[1])), 5)
                return self.lembretes.atender(max(1, min(n * (60 if "hora" in m[1] else 1), 1440)))
        nome = re.sub(r"^jarvis | jarvis$", "", f)
        achada = next((n for n in self._rotinas() if re.sub(r"[^\w ]", "", n).strip() == nome), None) if nome else None
        if not achada or "rotina" in self.cfg.get("acoes_confirmar", []) or "rotina" in self.cfg.get("acoes_bloqueadas", []):
            return None
        if any(normal(p.strip().partition(" ")[0]) in self.INFORMAM for p in self._rotinas()[achada].split(";")):
            return None  # clima, notícias e tarefas saem melhor resumidos pela IA
        r = self._rodar("rotina", {"nome": achada})
        return r.removeprefix("DIZER: ") if r.startswith("DIZER: ") else "Feito." if "ERRO" not in r else r

    # ---------- aplicativos ----------
    def _lista_apps(self):
        if self._apps is None:
            cmd = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
                   "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress")
            r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True,
                               timeout=30, creationflags=SEM_JANELA)
            dados = json.loads(r.stdout.decode("utf-8", "replace"))
            if isinstance(dados, dict):
                dados = [dados]
            self._apps = {d["Name"]: d["AppID"] for d in dados}
        return self._apps

    def abrir_app(self, nome):
        apps = self._lista_apps()
        achado = melhor(nome, apps)
        if not achado:
            self._apps = None  # relê na próxima, caso tenha instalado algo agora
            return f"ERRO: não encontrei um aplicativo chamado {nome}."
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + apps[achado]])
        return f"Abrindo {achado}."

    @staticmethod
    def _janelas():
        """Títulos das janelas visíveis -> hwnd (apps da Store, como a Calculadora, só aparecem assim)."""
        u32, achadas = ctypes.windll.user32, {}

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def cada(h, _):
            n = u32.GetWindowTextLengthW(h)
            if n and u32.IsWindowVisible(h):
                buf = ctypes.create_unicode_buffer(n + 1)
                u32.GetWindowTextW(h, buf, n + 1)
                t = buf.value
                if "JARVIS" not in t.upper() and t not in ("Program Manager", "Jarvis HUD"):
                    achadas.setdefault(t, h)
            return True

        u32.EnumWindows(cada, 0)
        return achadas

    def fechar_app(self, nome):
        janelas = self._janelas()
        titulo = melhor(nome, janelas)
        if titulo:  # WM_CLOSE: igual a clicar no X, o programa ainda pode perguntar se quer salvar
            ctypes.windll.user32.PostMessageW(janelas[titulo], 0x0010, 0, 0)
            return f"Pedi para {titulo} fechar."
        procs = {}
        for p in psutil.process_iter(["name"]):
            base = re.sub(r"\.exe$", "", p.info["name"] or "", flags=re.I)
            if base and normal(base) not in NAO_FECHAR:
                procs[base] = p.info["name"]
        achado = melhor(nome, procs)
        if not achado:
            return f"Não encontrei {nome} aberto."
        # sem /F: o programa ainda pode perguntar se quer salvar
        r = subprocess.run(["taskkill", "/IM", procs[achado]], capture_output=True, creationflags=SEM_JANELA)
        return f"Pedi para {achado} fechar." if r.returncode == 0 else f"Não consegui fechar {achado}."

    # ---------- web e arquivos ----------
    def abrir_site(self, endereco):
        if "://" not in endereco:
            endereco = "https://" + endereco
        u = urlparse(endereco)
        if u.scheme not in ("http", "https") or "." not in (u.hostname or ""):
            return "ERRO: endereço inválido."
        webbrowser.open(endereco)
        return f"Abrindo {u.hostname}."

    def pesquisar(self, consulta, onde="google"):
        bases = {"google": "https://www.google.com/search?q=", "maps": "https://www.google.com/maps/search/",
                 "youtube": "https://www.youtube.com/results?search_query="}
        webbrowser.open(bases.get(onde, bases["google"]) + quote_plus(consulta))
        return f"Abri a pesquisa por {consulta} no navegador. Você não vê os resultados."

    def abrir_arquivo(self, nome):
        achado, caminho = self._achar_arquivo(nome)
        if not achado:
            return f"ERRO: não achei arquivo ou pasta parecido com {nome}."
        os.startfile(caminho)
        return f"Abrindo {achado}."

    def converter_arquivo(self, nome, formato):
        import conversor
        achado, caminho = self._achar_arquivo(nome)
        if not achado or not caminho.is_file():
            return f"ERRO: não achei um arquivo parecido com {nome}."
        possiveis = conversor.formatos(caminho)
        if formato.lower().lstrip(".") not in possiveis:
            return f"ERRO: não sei converter {achado} para {formato}. Formatos possíveis: {', '.join(possiveis) or 'nenhum'}."
        ext = caminho.suffix.lower().lstrip(".")
        if (ext in conversor.AUDIOS or ext in conversor.VIDEOS) and self.avisar:
            import threading  # áudio e vídeo podem levar minutos: converte ao lado e avisa no fim

            def fazer():
                try:
                    self.avisar(f"Terminei de converter {achado}: ficou {conversor.converter(caminho, formato).name}.")
                except ValueError as e:
                    self.avisar(f"Não consegui converter {achado}: {e}.")
            threading.Thread(target=fazer, daemon=True).start()
            return f"Convertendo {achado} para {formato} em segundo plano; aviso quando terminar."
        try:
            novo = conversor.converter(caminho, formato)
        except ValueError as e:
            return f"ERRO: {e}."
        return f"Convertido: {novo.name}, na mesma pasta de {achado}."

    def _achar_arquivo(self, nome):
        """(nome achado, caminho) do arquivo ou pasta do usuário mais parecido; (None, None) se nada."""
        casa = Path.home()
        raizes = [p for b in (casa, casa / "OneDrive") for d in
                  ("Desktop", "Área de Trabalho", "Documents", "Documentos", "Downloads", "Pictures",
                   "Imagens", "Music", "Músicas", "Videos", "Vídeos") if (p := b / d).is_dir()]
        opcoes, limite = {}, time.time() + 4
        nomes_pt = {"Desktop": "área de trabalho", "Documents": "documentos", "Pictures": "imagens",
                    "Music": "músicas", "Videos": "vídeos"}
        for r in raizes:
            opcoes[nomes_pt.get(r.name, r.name)] = r
            for atual, dirs, arqs in os.walk(r):
                dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "venv")]
                for d in dirs:
                    opcoes.setdefault(d, Path(atual) / d)
                for a in arqs:
                    if Path(a).suffix.lower() not in NAO_ABRIR:
                        opcoes.setdefault(a, Path(atual) / a)
                if time.time() > limite:
                    break
        achado = melhor(nome, opcoes)
        return (achado, opcoes[achado]) if achado else (None, None)

    # ---------- computador ----------
    def midia(self, acao, vezes=1):
        if acao not in TECLAS:
            return "ERRO: ação inválida."
        n = max(1, min(int(vezes), 50)) if "volume" in acao else 1
        for _ in range(n):
            ctypes.windll.user32.keybd_event(TECLAS[acao], 0, 0, 0)
            ctypes.windll.user32.keybd_event(TECLAS[acao], 0, 2, 0)
        return "Feito."

    def status_pc(self):
        from modo_jogo import GB, ram_do_jarvis_gb
        partes = []
        # processador
        freq = psutil.cpu_freq()
        partes.append(f"processador em {psutil.cpu_percent(0.5):.0f}% de uso"
                      + (f" a {freq.current / 1000:.1f} GHz" if freq and freq.current else "")
                      + f", {psutil.cpu_count()} núcleos lógicos")
        # memória
        v = psutil.virtual_memory()
        partes.append(f"memória RAM: {(v.total - v.available) / GB:.1f} de {v.total / GB:.1f} GB em uso ({v.percent:.0f}%), "
                      f"{v.available / GB:.1f} GB disponíveis")
        uso = {}
        for p in psutil.process_iter(["name"]):
            try:
                nome = re.sub(r"\.exe$", "", p.info["name"] or "?", flags=re.I)
                uso[nome] = uso.get(nome, 0) + p.memory_info().rss  # RAM em uso (a privada inclui reservas da placa)
            except (psutil.Error, AttributeError):
                pass
        top = sorted(uso.items(), key=lambda x: -x[1])[:3]
        partes.append("programas que mais usam RAM: " + ", ".join(f"{n} {b / GB:.1f} GB" for n, b in top))
        # placa de vídeo (só NVIDIA informa uso por aqui) e temperaturas (LibreHardwareMonitor)
        partes.append(self._gpu())
        leitura = self.sensores.leitura()
        if leitura["cpu_temp"] is not None:
            partes.append(f"processador a {leitura['cpu_temp']:.0f} graus"
                          + (f" consumindo {leitura['cpu_watts']:.0f} W" if leitura["cpu_watts"] else ""))
        # disco e bateria
        d = psutil.disk_usage(os.path.abspath(os.sep))
        partes.append(f"disco do sistema com {d.free / GB:.0f} GB livres de {d.total / GB:.0f} GB")
        b = psutil.sensors_battery()
        if b:
            partes.append(f"bateria {b.percent:.0f}% ({'carregando' if b.power_plugged else 'fora da tomada'})")
        # o próprio Jarvis
        partes.append(f"Jarvis em modo {self.estado()}, usando {ram_do_jarvis_gb():.1f} GB de RAM com a IA")
        return "; ".join(partes) + "."

    def _gpu(self):
        smi = shutil.which("nvidia-smi") or r"C:\Windows\System32\nvidia-smi.exe"
        try:
            r = subprocess.run([smi, "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                                "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5,
                               creationflags=SEM_JANELA)
            if r.returncode == 0 and r.stdout.strip():
                nome, uso, usada, total, temp = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
                return (f"placa de vídeo {nome}: {uso}% de uso, {float(usada) / 1024:.1f} de "
                        f"{float(total) / 1024:.1f} GB de memória de vídeo, {temp} graus")
        except Exception:
            pass
        return "placa de vídeo NVIDIA desativada ou sem leitura no momento"

    def modo_jogo(self):
        self.pedido_modo_jogo = True
        return "Modo jogo será ativado assim que você terminar de falar. Para voltar, o usuário diz hey Jarvis."

    def trocar_modo(self, modo):
        nomes = {"local": "Local", "hibrido": "Híbrido"}
        if modo not in nomes:
            return "ERRO: o modo é local ou hibrido."
        if (self.cfg.get("modo") or "hibrido") == modo:
            return f"Já estou no Modo {nomes[modo]}."
        arq = self.pasta / "config.json"
        cfg = json.loads(arq.read_text(encoding="utf-8"))
        cfg["modo"] = modo
        temp = arq.with_suffix(".tmp")  # arquivo inteiro ou nada: um corte no meio não deixa o config vazio
        temp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, arq)
        if self.hud_obj is None or not hasattr(self.hud_obj, "_sair"):  # modo texto: não há como se reabrir
            return f"Modo {nomes[modo]} salvo. Feche e abra o Jarvis para aplicar."
        import threading
        threading.Timer(6, self.hud_obj._sair, kwargs={"reiniciar": True}).start()  # dá tempo de ele responder antes
        return f"Mudando para o Modo {nomes[modo]}. Reinicio em alguns segundos."

    def briefing(self):
        """"Bora trabalhar": só dados que existem aqui (sensores e biblioteca/estado-atual.md), nada inventado."""
        partes = []
        try:
            d = self.sensores.leitura()
            partes.append(f"processador em {d['cpu']:.0f}%, RAM {d['ram']:.1f} de {d['ram_total']:.0f} GB")
            if (d.get("gpu") or {}).get("uso") is not None:
                partes.append(f"placa de vídeo em {d['gpu']['uso']:.0f}%")
            if d.get("cpu_temp") is not None:
                partes.append(f"processador a {d['cpu_temp']:.0f} graus")
            if d.get("bateria"):
                partes.append(f"bateria {d['bateria'][0]:.0f}%" + (" na tomada" if d["bateria"][1] else ""))
        except Exception:
            partes.append("sem leitura dos sensores agora")
        secoes, atual = {}, None
        try:
            for linha in (self.pasta / "biblioteca" / "estado-atual.md").read_text(encoding="utf-8").splitlines():
                if linha.startswith("## "):
                    atual = linha[3:].strip().lower()
                elif atual and linha.startswith("- "):
                    secoes.setdefault(atual, []).append(linha[2:].strip())
        except OSError:
            pass
        curto = lambda itens: [re.split(r"(?<=[.:;])\s", x, maxsplit=1)[0][:160] for x in itens]  # 1ª frase basta
        pronto = curto(next((v for k, v in secoes.items() if k.startswith("pronto")), []))
        proximo = curto(next((v for k, v in secoes.items() if k.startswith("próximo")), []))
        return ("Dados reais para o briefing (use só estes; o que não estiver aqui, diga que não há dado, e nunca "
                "invente números de vendas, caixa ou metas). Responda em 3 frases curtas, como um mordomo. "
                f"Sistemas: online; {'; '.join(partes)}. "
                f"Pronto no projeto, ainda sem publicar: {' | '.join(pronto[-3:]) or 'não há dado'}. "
                f"Próximo passo anotado: {' | '.join(proximo[:2]) or 'não há dado'}.")

    def apresentar_se(self):
        if self.hud_obj is not None and hasattr(self.hud_obj, "apresentar"):
            self.hud_obj.apresentar()
        else:  # sem o HUD em HTML: abre no navegador
            os.startfile(self.pasta / "apresentacao.html")
        s = self.cfg.get("como_te_chamar", "senhor")
        # a tela troca de assunto no ritmo destas frases; por isso o texto é fixo
        return ("DIZER: "  # o cérebro fala este texto direto, sem a IA resumir
                f"Permita que eu me apresente, {s}. Eu sou o Jarvis, seu assistente pessoal, "
                "rodando aqui mesmo no seu computador. "
                "Todos os sistemas estão online. "
                "Assumo o controle do computador: abro programas, toco suas músicas, ajusto o volume e digito por você. "
                "Pesquiso na internet e trago as notícias e o clima em tempo real. "
                "Cuido dos seus lembretes, alarmes, notas e rotinas, e consigo ver o que está na sua tela. "
                "Envio mensagens no WhatsApp com a sua autorização, e atendo você pelo Telegram, de onde estiver. "
                "Monitoro o hardware e, quando você joga, entro em modo jogo e mostro o desempenho em tempo real. "
                "Converto seus arquivos e protejo o sistema: nada sensível acontece sem a sua autorização. "
                "Basta dizer hey Jarvis. Às suas ordens.")

    def sensores_detalhados(self):
        return self.sensores.resumo_sensores()

    def benchmark(self, tipo="completo"):
        hud = self.hud_obj
        if hud is not None and hasattr(hud, "benchmark"):
            erro = hud.benchmark(tipo, self.avisar)
            if erro:
                return f"ERRO: {erro}"
            hud.abrir_hardware("bench")  # a janela mostra o andamento e as notas
            return ("Benchmark começou (uns 45 segundos); aviso a nota no fim. Peça para o usuário não usar o PC "
                    "enquanto isso, em poucas palavras.")
        if self.estado() == "jogo":
            return "ERRO: no modo jogo eu não rodo benchmark."
        import benchmark
        return benchmark.resumo(benchmark.rodar(tipo))

    def abrir_sensores(self):
        if self.hud_obj is None or not hasattr(self.hud_obj, "abrir_hardware"):
            return "ERRO: a janela de sensores precisa do HUD ligado."
        self.hud_obj.abrir_hardware("sensores")
        return "Janela de sensores aberta."

    def ficha_hardware(self):
        return self.sensores.resumo_ficha()

    def holodesk(self, acao="alternar"):
        if self.hud_obj is None or not hasattr(self.hud_obj, "holodesk"):
            return "ERRO: o Holodesk precisa do HUD ligado."
        feito = self.hud_obj.holodesk(acao)
        return "Holodesk ativado." if feito == "ativar" else "Holodesk desativado."

    def centro_comando(self, acao):
        if self.hud_obj is None or not hasattr(self.hud_obj, "centro"):
            return "ERRO: o Centro de Comando precisa do HUD ligado."
        n = self.hud_obj.centro(acao)
        if acao == "encerrar":
            return "Centro de Comando encerrado."
        if not n:
            return "Só há um monitor: o Holodesk faz o papel do Centro de Comando." + (
                " Holodesk ativado." if acao == "ativar" else "")
        s = self.cfg.get("como_te_chamar", "senhor")
        return {"espera": f"DIZER: Centro de Comando em espera, {s}. Monitores auxiliares bloqueados.",
                "ativar": f"DIZER: Ativando o monitor principal, {s}.",
                "desativar": f"DIZER: Monitor principal desativado. Todos os monitores em espera, {s}."}[acao]

    def gestos(self, acao="ativar"):
        if self.hud_obj is None or not hasattr(self.hud_obj, "modo_gestos"):
            return "ERRO: os gestos precisam do HUD ligado."
        self.hud_obj.modo_gestos(acao)
        if acao == "desativar":
            return "Gestos desligados e câmera desligada."
        return ("Gestos ativos no PC todo: a mão move o cursor como um touchpad, a pinça clica e arrasta, o punho pausa "
                "e a mão aberta parada fecha o Holodesk. Ficam ligados até pedir para desativar ou entrar no modo jogo.")

    def overlay_fps(self, acao="mostrar"):
        if self.hud_obj is None or not hasattr(self.hud_obj, "overlay_fora"):
            return "ERRO: o overlay precisa do HUD ligado."
        self.hud_obj.overlay_fora = acao == "mostrar"
        return ("Overlay de FPS na tela, também fora de jogo." if acao == "mostrar" else
                "Overlay de FPS escondido fora de jogo (nos jogos ele continua aparecendo).")

    def hud(self, acao="alternar"):
        if self.hud_obj is None:
            return "ERRO: o HUD está desligado no config.json (\"hud\": false) ou só existe no modo de voz."
        {"mostrar": self.hud_obj.mostrar, "esconder": self.hud_obj.esconder}.get(acao, self.hud_obj.alternar)()
        return {"mostrar": "HUD na tela.", "esconder": "HUD escondido."}.get(acao, "HUD alternado.")

    # ---------- internet ----------
    def clima(self, cidade=None):
        import internet
        cidade = cidade or self.cfg.get("cidade")
        if not cidade:
            return "ERRO: não sei a cidade. Pergunte qual é e sugira pedir para memorizar onde ele mora."
        return internet.clima(cidade)

    def noticias(self, tema=None, quantidade=5):
        import internet
        return internet.noticias(tema, quantidade)

    def pesquisar_web(self, consulta):
        import internet
        return internet.pesquisar_web(consulta)

    def tocar_musica(self, nome, onde="spotify"):
        import contas, internet
        if onde == "spotify" and contas.spotify_conectado():
            r = self._conta("spotify", "tocar", nome, melhor)
            if not r.startswith("ERRO"):
                return r
        return internet.tocar_musica(nome, onde)

    # ---------- tela e teclado ----------
    def ler_tela(self, onde="janela"):
        import tela
        return tela.ler_tela(onde)

    def digitar(self, texto, enviar=False):
        import tela
        return tela.digitar(texto, bool(enviar))

    def ver_tela(self, onde="tela"):
        import tela
        self.imagem = tela.print_jpeg(onde)
        return "Print da tela anexado. Responda olhando a imagem."

    def enviar_print_telegram(self, legenda=""):
        import tela
        if not self.bot or not self.bot.dono:
            return "ERRO: o bot do Telegram está desligado ou não pareado."
        self.bot.enviar_foto(self.bot.dono, tela.print_jpeg("tela", 2560), legenda)
        return "Print enviado para o Telegram."

    def modo_ditado(self):
        self.ditando = True
        return "Modo ditado ligado: tudo o que o usuário falar será digitado até ele dizer fim do ditado."

    def area_transferencia(self, acao="ler", texto=""):
        import tela
        if acao == "copiar":
            tela.copiar_clipboard(texto)
            return "Copiado. É só colar com Ctrl+V."
        t = tela.ler_clipboard()
        if not t:
            return "A área de transferência está vazia ou não tem texto."
        return "Texto copiado pelo usuário: " + (t[:4000] + " [...]" if len(t) > 4000 else t)

    # ---------- criar imagens e vídeos (gerador.py, no próprio PC) ----------
    def gerar_imagem(self, descricao, formato="quadrada"):
        return self._gerar("imagem", descricao, formato)

    def gerar_video(self, descricao, formato="paisagem"):
        return self._gerar("video", descricao, formato)

    def parar_geracao(self):
        """O modo jogo chama: mata o processo do gerador e devolve toda a RAM e a VRAM dele."""
        if self.gerador:
            self.gerador.encerrar()

    def _gerar(self, tipo, descricao, formato):
        import gerador
        if self.estado() == "jogo":
            return "ERRO: no modo jogo eu não crio imagens nem vídeos, para não pesar no jogo."
        if not gerador.instalado(tipo):
            return f"ERRO: o modelo de {tipo} não está instalado (pasta modelos/sana/{tipo})."
        self.gerador = self.gerador or gerador.Gerador()
        imagem = tipo == "imagem"
        pasta = (_pasta_documentos(39, "Pictures") if imagem else _pasta_documentos(14, "Videos")) / "Jarvis"
        pasta.mkdir(parents=True, exist_ok=True)
        saida = pasta / f"{datetime.now():%Y-%m-%d %H-%M-%S}.{'jpg' if imagem else 'mp4'}"
        nome = "a imagem" if imagem else "o vídeo"

        def fazer():
            r = self.gerador.pedir({"tipo": tipo, "prompt": descricao, "formato": formato, "saida": str(saida)})
            if r.get("cancelado"):
                return f"Cancelei {nome}: o modo jogo foi ativado."
            if r.get("erro"):
                return f"Não consegui criar {nome}: {r['erro']}."
            hud = self.hud_obj
            if hud is not None and getattr(hud, "_holo", None) and hasattr(hud, "midia"):
                hud.midia.append(saida.as_uri())  # a interface aberta mostra no chat
            else:
                os.startfile(saida)
            return f"Pronto, {nome} ficou em {pasta.parent.name}\\Jarvis, arquivo {saida.name}."
        if not self.avisar:  # modo texto: espera aqui mesmo
            return fazer()
        import threading

        def avisar():
            aviso = fazer()
            if not aviso.startswith("Cancelei"):  # o modo jogo encerrou o gerador: nada de falar por cima do jogo
                self.avisar(aviso)
        threading.Thread(target=avisar, daemon=True).start()
        return (f"Criando {nome} no PC em segundo plano ({'uns 30 segundos' if imagem else 'uns 8 minutos'}); "
                "aviso quando terminar. Diga isso em poucas palavras.")

    # ---------- outras IAs (Claude Code, ChatGPT, Gemini): tarefas longas em segundo plano, pelo plano do usuário ----------
    def _pastas_claude(self):
        """Pastas onde as IAs podem trabalhar: a do Jarvis em Documentos, Imagens\\Jarvis e as de "claude_pastas"."""
        pastas = [self.notas / "Claude", _pasta_documentos(39, "Pictures") / "Jarvis"]
        pastas += [Path(p) for p in self.cfg.get("claude_pastas", [])]
        return {p.name: p for p in pastas}

    def delegar_a_ia(self, tarefa, ia="claude", pasta=""):
        import claude_code
        ia = ia if ia in claude_code.MOTORES else "claude"
        nome_ia = claude_code.MOTORES[ia]["nome"]
        t = self.tarefas_ia.setdefault(ia, claude_code.Tarefa(ia))
        if t.ocupada():
            return f"ERRO: o {nome_ia} ainda está fazendo outra tarefa ({t.descricao[:80]})."
        pastas = self._pastas_claude()
        nome = melhor(pasta, pastas) if pasta else "Claude"
        if not nome:
            return f"ERRO: não posso usar a pasta {pasta}. Pastas liberadas: {', '.join(pastas)}."
        alvo = pastas[nome]
        if nome in ("Claude", "Jarvis"):
            alvo.mkdir(parents=True, exist_ok=True)
        if not claude_code.permitida(alvo):
            return f"ERRO: a pasta {alvo} não existe ou é protegida."
        if not claude_code.instalado(ia):
            return f"ERRO: o {nome_ia} não está instalado no PC (veja o README, seção de outras IAs)."
        if not claude_code.conectado(ia):
            return f"ERRO: o {nome_ia} não está conectado pela sua conta: {claude_code.MOTORES[ia]['login']}."

        def terminou(texto):
            if self.avisar:
                self.avisar(texto[:500])
            if self.bot:
                self.bot.avisar(texto, "🤖", forcar=True)
        t.iniciar(str(tarefa)[:4000], alvo, terminou)
        return f"Tarefa enviada ao {nome_ia}, trabalhando na pasta {alvo.name}. Aviso quando terminar."

    def cancelar_tarefa_ia(self, ia=""):
        canceladas = [k for k, t in self.tarefas_ia.items() if (not ia or k == ia) and t.cancelar()]
        import claude_code
        return (f"Cancelei a tarefa do {', '.join(claude_code.MOTORES[k]['nome'] for k in canceladas)}." if canceladas
                else "Nenhuma IA está fazendo tarefa agora.")

    # ---------- rotinas: "nome: app Discord; site youtube.com; musica lofi" ----------
    # A frase exata do nome já dispara a rotina, sem a IA: "boa noite: volume 15; dizer Boa noite, senhor"
    PASSOS = {"app": lambda a: ("abrir_app", {"nome": a}), "fechar": lambda a: ("fechar_app", {"nome": a}),
              "site": lambda a: ("abrir_site", {"endereco": a}), "musica": lambda a: ("tocar_musica", {"nome": a}),
              "arquivo": lambda a: ("abrir_arquivo", {"nome": a}),
              "volume": lambda a: ("volume", {"nivel": int(a.split()[0].strip("%")), "programa": " ".join(a.split()[1:])}),
              "janela": lambda a: ("organizar_janela", {"posicao": a.split()[0], "nome": " ".join(a.split()[1:])}),
              "tecla": lambda a: ("apertar_teclas", {"teclas": a}),
              "clima": lambda a: ("clima", {"cidade": a} if a else {}), "noticias": lambda a: ("noticias", {"tema": a or None, "quantidade": 3}),
              "tarefas": lambda a: ("listar_lembretes", {}),
              "ligar": lambda a: ("casa", {"acao": "ligar", "aparelho": a}),
              "desligar": lambda a: ("casa", {"acao": "desligar", "aparelho": a}),
              "automacao": lambda a: ("automacao", {"nome": a}), "dizer": None, "esperar": None}
    INFORMAM = {"clima", "noticias", "tarefas"}

    def _rotinas(self):
        return {normal(l.split(":", 1)[0]): l.split(":", 1)[1] for l in self.cfg.get("rotinas", []) if ":" in l}

    def rotina(self, nome):
        rot = self._rotinas()
        achado = melhor(nome, rot)
        if not achado:
            return f"ERRO: não existe rotina {nome}. Rotinas: {', '.join(rot) or 'nenhuma'}."
        feitos, dizer, informou = [], [], False
        for passo in filter(None, (x.strip() for x in rot[achado].split(";"))):
            tipo, _, alvo = passo.partition(" ")
            tipo, alvo = normal(tipo), alvo.strip()
            if tipo not in self.PASSOS or not (alvo or tipo in self.INFORMAM):
                feitos.append(f"ERRO: passo inválido '{passo}'")
            elif tipo == "dizer":
                dizer.append(alvo)
            elif tipo == "esperar":  # o programa precisa abrir antes de organizar a janela ou apertar o atalho
                time.sleep(max(0.0, min(float(alvo.split()[0].replace(",", ".")), 15.0)) if re.match(r"\d", alvo) else 0)
            else:
                try:
                    func, args = self.PASSOS[tipo](alvo)
                except (ValueError, IndexError):
                    feitos.append(f"ERRO: passo inválido '{passo}'")
                    continue
                feitos.append(self._rodar(func, args))
                informou |= tipo in self.INFORMAM
                if func in LEEM_DE_FORA:
                    self._desde_fora = 0
        if dizer and not informou and not any(x.startswith("ERRO") for x in feitos):
            return "DIZER: " + " ".join(dizer)
        return f"Rotina {achado}: " + " ".join(feitos + ([f"Diga também: {' '.join(dizer)}"] if dizer else []))

    def criar_rotina(self, nome, passos):
        if not all(normal(p.strip().partition(" ")[0]) in self.PASSOS for p in passos.split(";") if p.strip()):
            return f"ERRO: cada passo começa com {', '.join(self.PASSOS)}, separados por ponto e vírgula."
        arq = self.pasta / "config.json"
        cfg = json.loads(arq.read_text(encoding="utf-8"))
        linhas = [l for l in cfg.get("rotinas", []) if normal(l.split(":", 1)[0]) != normal(nome)]
        if passos.strip():
            linhas.append(f"{nome.strip()}: {passos.strip()}")
        cfg["rotinas"] = self.cfg["rotinas"] = linhas
        arq.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        return f"Rotina {nome} salva." if passos.strip() else f"Rotina {nome} apagada."

    def resumo_do_dia(self):
        hoje = datetime.now().strftime("%Y-%m-%d")
        with self.lembretes.trava:
            lem = [f"{i['quando'][11:16]} {i['texto']}" for i in self.lembretes.itens if i["quando"].startswith(hoje)]
        import contas, internet
        from concurrent.futures import ThreadPoolExecutor
        funcs = [self.clima, lambda: self.noticias(None, 3), lambda: internet.cotacao("dólar euro"), self._saude_curta,
                 lambda: self._pessoal_do_dia()]
        if contas.ligada("gmail"):
            funcs.append(lambda: contas.emails("contar"))
        if contas.ligada("todoist"):
            funcs.append(contas.todoist)

        def tentar(func):
            try:
                return func() or ""
            except Exception as e:
                return f"(sem dados: {e})"
        with ThreadPoolExecutor(len(funcs)) as ex:  # juntas: em fila, uma internet lenta somaria as esperas
            partes = list(ex.map(tentar, funcs))
        return " ".join([f"Lembretes de hoje: {', '.join(sorted(lem)) if lem else 'nenhum'}.", *filter(None, partes)])

    @staticmethod
    def _saude_curta():
        bat, livre = psutil.sensors_battery(), shutil.disk_usage(Path.home().anchor).free / 1024**3
        return (f"PC: {livre:.0f} GB livres no disco" + (f", bateria em {bat.percent:.0f}%" if bat else "")
                + f", memória em {psutil.virtual_memory().percent:.0f}%.")

    # ---------- hábitos e contagem de dias (pessoal.json, criptografado) ----------
    def _pessoal(self):
        return {"habitos": {}, "datas": {}, **json.loads(cofre.ler(self.arq_pessoal) or "{}")}

    def _pessoal_do_dia(self):
        d, hoje = self._pessoal(), datetime.now().date()
        faltam = [n for n, dias in d["habitos"].items() if str(hoje) not in dias]
        datas = [(datetime.fromisoformat(v).date() - hoje).days for v in d["datas"].values()]
        contagem = [f"faltam {n} dias para {k}" if n > 1 else f"amanhã é {k}" if n == 1 else f"hoje é {k}"
                    for k, n in zip(d["datas"], datas) if n >= 0]
        return " ".join(filter(None, (f"Hábitos de hoje ainda não marcados: {', '.join(faltam)}." if faltam else "",
                                      f"Contagem: {', '.join(contagem)}." if contagem else "")))

    def acompanhar(self, acao, tipo="habito", nome="", data=""):
        d = self._pessoal()
        grupo = d["datas" if tipo == "data" else "habitos"]
        if acao == "listar":
            return self._pessoal_do_dia() or "Nenhum hábito pendente e nenhuma data marcada."
        nome = re.sub(r"\s+", " ", str(nome)).strip()[:60]
        if not nome:
            return "ERRO: faltou o nome."
        achado = melhor(nome, grupo)
        if acao == "apagar":
            if not achado:
                return f"ERRO: não achei {nome}."
            del grupo[achado]
            r = f"Não acompanho mais {achado}."
        elif tipo == "data":
            grupo[achado or nome] = str(datetime.fromisoformat(data).date())
            r = f"Anotado: {achado or nome} em {datetime.fromisoformat(data):%d/%m/%Y}."
        elif acao == "criar":
            grupo.setdefault(achado or nome, [])
            r = f"Vou acompanhar o hábito {achado or nome}."
        else:  # marcar
            from datetime import timedelta
            if not achado:
                return f"ERRO: não existe o hábito {nome}; crie primeiro."
            hoje = datetime.now().date()
            dias = set(grupo[achado]) | {str(hoje)}
            grupo[achado] = sorted(dias)[-400:]
            seguidos = 0
            while str(hoje - timedelta(seguidos)) in dias:
                seguidos += 1
            r = f"Marcado: {achado}, {seguidos} dia{'s' if seguidos > 1 else ''} seguido{'s' if seguidos > 1 else ''}."
        cofre.gravar(self.arq_pessoal, json.dumps(d, ensure_ascii=False))
        return r

    # ---------- volume, janelas e teclas ----------
    def volume(self, nivel=None, mudar=None, programa=""):
        import central
        nivel = None if nivel is None else max(0, min(100, int(nivel)))
        mudar = None if mudar is None else max(-100, min(100, int(mudar)))
        if not programa:
            atual = central.volume()
            if atual is None:
                return "ERRO: não achei o alto-falante."
            r = central.volume(nivel if nivel is not None else atual["nivel"] + mudar if mudar else None)
            return f"Volume do PC em {r['nivel']}%."
        achado, r = central.volume_programa(programa, nivel, mudar, melhor)
        if not achado:
            return f"ERRO: {programa} não está com som agora. Com som: {', '.join(r) or 'nenhum programa'}."
        return f"{achado} em {r}% do volume."

    def organizar_janela(self, posicao, nome=""):
        import ctypes.wintypes as w
        u32, posicao = ctypes.windll.user32, normal(posicao)
        if posicao not in ("esquerda", "direita", "maximizar", "minimizar", "restaurar"):
            return "ERRO: use esquerda, direita, maximizar, minimizar ou restaurar."
        janelas = self._janelas()
        titulo = melhor(nome, janelas)
        if not titulo:
            return f"ERRO: não achei uma janela de {nome}."
        h = ctypes.c_void_p(janelas[titulo])
        if posicao in ("maximizar", "minimizar", "restaurar"):
            u32.ShowWindow(h, {"maximizar": 3, "minimizar": 6, "restaurar": 9}[posicao])
            return f"{titulo}: feito."

        class Info(ctypes.Structure):
            _fields_ = [("tam", w.DWORD), ("tela", w.RECT), ("util", w.RECT), ("flags", w.DWORD)]
        info = Info(ctypes.sizeof(Info))
        u32.MonitorFromWindow.restype = ctypes.c_void_p
        u32.GetMonitorInfoW(ctypes.c_void_p(u32.MonitorFromWindow(h, 2)), ctypes.byref(info))
        r = info.util
        meio = (r.right - r.left) // 2
        u32.ShowWindow(h, 9)
        u32.SetWindowPos(h, None, r.left + (meio if posicao == "direita" else 0), r.top, meio, r.bottom - r.top, 0x0004)
        return f"{titulo}: feito."

    def apertar_teclas(self, teclas):
        """Só como passo de rotina ("tecla ctrl+shift+m"): atalhos do OBS, da câmera, de jogos."""
        import tela
        return tela.combinacao(teclas)

    # ---------- limpeza leve ----------
    @staticmethod
    def _lixo(pasta=None, dias=7):
        """(arquivos temporários parados há dias, bytes, bytes da Lixeira, itens da Lixeira)."""
        import tempfile
        limite, arqs, soma, fila = time.time() - dias * 86400, [], 0, [str(pasta or tempfile.gettempdir())]
        while fila:
            try:
                with os.scandir(fila.pop()) as itens:
                    for i in itens:
                        if i.is_symlink() or i.is_junction():  # nunca sai da pasta de temporários
                            continue
                        if i.is_dir(follow_symlinks=False):
                            fila.append(i.path)
                            continue
                        s = i.stat(follow_symlinks=False)
                        if max(s.st_mtime, s.st_ctime) < limite:  # ctime = criação: um zip extraído hoje traz mtime velho
                            arqs.append(i.path)
                            soma += s.st_size
            except OSError:
                pass

        class Info(ctypes.Structure):
            _fields_ = [("tam", ctypes.c_uint32), ("bytes", ctypes.c_int64), ("itens", ctypes.c_int64)]
        info = Info(ctypes.sizeof(Info))
        ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info))
        return arqs, soma, info.bytes, info.itens

    def limpar_pc(self):
        arqs, _, _, itens = self._lixo()
        apagados, soma = self._apagar(arqs)
        if itens:
            ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 7)  # 7: sem janela, sem progresso, sem som
        return f"Limpei {apagados} arquivos temporários ({_tamanho(soma)}) e a Lixeira."

    @staticmethod
    def _apagar(arqs):
        n = soma = 0
        for a in arqs:
            try:
                t = os.path.getsize(a)
                os.remove(a)
                n, soma = n + 1, soma + t
            except OSError:
                pass  # em uso: o programa ainda precisa dele
        return n, soma

    # ---------- contas e integrações (contas.py) ----------
    def _conta(self, func, *args, **k):
        import contas
        try:
            return getattr(contas, func)(*args, **k)
        except contas.ErroConta as e:
            return f"ERRO: {e}."

    def emails(self, acao="novos", busca="", quantidade=5):
        return self._conta("emails", acao, busca, quantidade)

    def spotify(self, acao, nome=""):
        return self._conta("spotify", acao, nome, melhor, self.avisar or print)

    def casa(self, acao, aparelho="", valor=None):
        return self._conta("casa", acao, aparelho, valor, melhor)

    def alexa(self, acao, texto, aparelho=""):
        return self._conta("alexa", acao, texto, aparelho, melhor)

    def todoist(self, acao="listar", texto="", quando=""):
        return self._conta("todoist", acao, texto, quando, melhor)

    def notion(self, acao="buscar", nome="", texto=""):
        return self._conta("notion", acao, nome, texto, melhor)

    def github(self, acao="notificacoes"):
        return self._conta("github", acao)

    def automacao(self, nome, texto=""):
        return self._conta("automacao", nome, texto, melhor)

    def integracoes(self, nome=""):
        import contas
        nome = {"alexa": "casa", "home assistant": "casa", "smart life": "casa", "email": "gmail"}.get(normal(nome), nome)
        achada = melhor(nome, contas.AJUDA) if nome else None
        if achada:
            return ("Já tem chave salva. " if contas.ligada(achada) else "Ainda não configurado. ") + contas.AJUDA[achada] \
                + " Depois de salvar o arquivo na pasta do Jarvis, é preciso reiniciá-lo."
        return "Integrações: " + ", ".join(f"{n} ({'ligada' if contas.ligada(n) else 'desligada'})" for n in contas.AJUDA) + "."

    # ---------- mensagens ----------
    def ler_notificacoes(self, app=None, quantidade=5):
        import mensagens
        return mensagens.ler_notificacoes(app, quantidade)

    def enviar_whatsapp(self, contato, mensagem):
        import mensagens, tela
        if hasattr(self.hud_obj, "whatsapp_enviar"):  # pelo WhatsApp Web da pílula: envia sem roubar a tela
            nome, numero, erro = mensagens.achar_contato(self.pasta, contato, melhor)
            if erro:
                return erro
            r = self.hud_obj.whatsapp_enviar(numero, mensagem)
            if not r.startswith("SEM_LOGIN"):
                return r.replace("Mensagem enviada", f"Mensagem para {nome} enviada")
            print("   WhatsApp Web sem login (abra pela pílula e leia o QR code); usando o app.")
        return mensagens.enviar_whatsapp(self.pasta, contato, mensagem, melhor, tela.janela_ativa, tela.tecla)

    # ---------- notas: .txt ou .md, em Documentos\Jarvis ou na Área de Trabalho ----------
    def _pasta_nota(self, local):
        return _pasta_documentos(0x10, "Desktop") if local == "area_de_trabalho" else self.notas  # 0x10 Área de Trabalho

    def _arquivo_nota(self, titulo, local="jarvis", ext=None):
        pasta = self._pasta_nota(local)
        nome = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", str(titulo)).strip(" .")[:80] or "nota"
        nome = re.sub(r"\.(txt|md|docx|xlsx|pptx)$", "", nome, flags=re.I)  # "ideias.md" -> "ideias"
        tipos = (ext,) if ext else (".txt", ".md")
        existentes = {p.stem: p for p in pasta.glob("*") if p.suffix.lower() in tipos} if pasta.exists() else {}
        if pasta == self.notas:
            achado = melhor(nome, existentes)
        else:  # na Área de Trabalho só o nome exato: nunca escrever num arquivo do usuário só parecido
            achado = next((k for k in existentes if k.lower() == nome.lower()), None)
        return existentes[achado] if achado else pasta / f"{nome}{ext or '.txt'}"

    def escrever_nota(self, titulo, texto, modo="criar", formato="txt", local="jarvis"):
        arq = self._arquivo_nota(titulo, local, ".md" if formato == "md" else ".txt")
        arq.parent.mkdir(parents=True, exist_ok=True)
        onde = "na Área de Trabalho" if local == "area_de_trabalho" else "em Documentos\\Jarvis"
        if modo == "criar" and arq.exists():
            modo = "adicionar"
        if modo == "adicionar" and arq.exists():
            with open(arq, "a", encoding="utf-8") as f:
                f.write(("\n" if arq.stat().st_size else "") + texto)
            return f"Acrescentei ao arquivo {arq.name} {onde}."
        if arq.exists():  # substituir: a versão antiga fica na lixeira do Jarvis
            self._para_lixeira(arq)
        arq.write_text(texto, encoding="utf-8")
        return f"Arquivo {arq.name} salvo {onde}."

    def _para_lixeira(self, arq):
        lixo = self.notas / "lixeira"
        lixo.mkdir(parents=True, exist_ok=True)
        arq.replace(lixo / f"{arq.stem}_{datetime.now():%Y%m%d%H%M%S}{arq.suffix}")

    def criar_documento(self, titulo, tipo, conteudo, local="jarvis"):
        """Word, Excel ou PowerPoint do zero (sem precisar do Office), a partir de um texto simples que a IA monta."""
        import documentos
        tipo = str(tipo).lower().lstrip(".")
        if tipo not in documentos.TIPOS:
            return f"ERRO: tipo {tipo} desconhecido; use docx, xlsx ou pptx."
        arq = self._arquivo_nota(titulo, local, "." + tipo)
        arq.parent.mkdir(parents=True, exist_ok=True)
        antigo = arq.exists()
        if antigo:  # a versão antiga fica na lixeira do Jarvis
            self._para_lixeira(arq)
        try:
            documentos.TIPOS[tipo](conteudo, arq, arq.stem)
        except PermissionError:
            return f"ERRO: {arq.name} está aberto em outro programa; feche e peça de novo."
        onde = "na Área de Trabalho" if local == "area_de_trabalho" else "em Documentos\\Jarvis"
        return f"{'Substituí' if antigo else 'Criei'} {arq.name} {onde}."

    def ler_nota(self, titulo, local="jarvis"):
        arq = self._arquivo_nota(titulo, local)
        if not arq.exists():
            return f"ERRO: não existe nota chamada {titulo}."
        texto = arq.read_text(encoding="utf-8", errors="replace")
        return f"Nota {arq.stem}: " + (texto[:1200] + " [...]" if len(texto) > 1200 else texto)

    def listar_notas(self):
        notas = sorted((p for p in self.notas.glob("*") if p.suffix.lower() in (".txt", ".md")),
                       key=lambda p: -p.stat().st_mtime) if self.notas.exists() else []
        return ("Notas: " + ", ".join(p.stem for p in notas[:15])) if notas else "Nenhuma nota ainda."

    def apagar_nota(self, titulo):
        arq = self._arquivo_nota(titulo)
        if not arq.exists():
            return f"ERRO: não existe nota chamada {titulo}."
        self._para_lixeira(arq)
        return f"Nota {arq.stem} movida para a lixeira do Jarvis (Documentos\\Jarvis\\lixeira)."

    def bloquear_tela(self):
        ctypes.windll.user32.LockWorkStation()
        return "Tela bloqueada."

    def energia(self, acao):
        if acao in ("suspender", "hibernar"):
            import threading
            cap = (ctypes.c_ubyte * 76)()  # SYSTEM_POWER_CAPABILITIES: [8] arquivo de hibernação, [20] espera moderna
            ctypes.windll.powrprof.GetPwrCapabilities(cap)
            if acao == "hibernar" and not cap[8]:
                return "ERRO: a hibernação está desligada no Windows (ligue com: powercfg /hibernate on, como administrador)."
            if acao == "suspender" and cap[20]:
                # espera moderna (S0): o Windows entra nela quando a tela apaga; SetSuspendState hibernaria
                fazer = lambda: ctypes.windll.user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2)  # SC_MONITORPOWER: desligar
            else:
                fazer = lambda: ctypes.windll.powrprof.SetSuspendState(acao == "hibernar", False, False)
            self._timer_energia = threading.Timer(6, fazer)  # dá tempo de ele responder antes (e de cancelar)
            self._timer_energia.start()
            self.energia_agendada = (acao, time.time() + 6)
            return f"Vou {acao} o computador em alguns segundos."
        if acao == "sair":  # o shutdown /l não aceita espera: o atraso (cancelável) fica aqui
            import threading
            self._timer_energia = threading.Timer(15, lambda: subprocess.run(["shutdown", "/l"], creationflags=SEM_JANELA))
            self._timer_energia.start()
            self.energia_agendada = (acao, time.time() + 15)
            return "Vou encerrar a sessão do Windows em 15 segundos. Para desistir, diga: cancele o desligamento."
        flag = {"desligar": "/s", "reiniciar": "/r"}.get(acao)
        if not flag:
            return "ERRO: ação inválida."
        subprocess.run(["shutdown", flag, "/t", "30"], check=True, creationflags=SEM_JANELA)
        self.energia_agendada = (acao, time.time() + 30)  # a Ilha mostra a contagem com o botão Cancelar
        return f"Vou {acao} em 30 segundos. Para desistir, diga: cancele o desligamento."

    def cancelar_desligamento(self):
        timer, self._timer_energia = getattr(self, "_timer_energia", None), None
        havia = bool(timer and timer.is_alive())
        if timer:
            timer.cancel()
        self.energia_agendada = None
        r = subprocess.run(["shutdown", "/a"], capture_output=True, creationflags=SEM_JANELA)
        return "Desligamento cancelado." if r.returncode == 0 or havia else "Não havia desligamento agendado."

    # ---------- lembretes e memória ----------
    def criar_lembrete(self, **k):
        return self.lembretes.criar(**k)

    def listar_lembretes(self):
        return self.lembretes.listar()

    def cancelar_lembrete(self, id):
        return self.lembretes.cancelar(id)

    def encerrar_lembrete(self, adiar_minutos=0):
        return self.lembretes.atender(max(0, min(int(adiar_minutos or 0), 1440))) or "Nenhum lembrete está apitando."

    def memoria(self):
        return json.loads(cofre.ler(self.arq_memoria) or "[]")

    def memorizar(self, fato):
        fato = re.sub(r"\s+", " ", str(fato)).strip()
        if len(fato) > 200:  # a memória vai nas instruções da IA: fatos curtos, nunca textos longos
            return "ERRO: fato longo demais; guarde só uma frase curta."
        m = (self.memoria() + [fato])[-100:]
        cofre.gravar(self.arq_memoria, json.dumps(m, ensure_ascii=False))
        return "Memorizado."

    def esquecer(self, fato):
        m = self.memoria()
        achado = melhor(fato, m)
        if not achado:
            return "ERRO: não achei isso na memória."
        m.remove(achado)
        cofre.gravar(self.arq_memoria, json.dumps(m, ensure_ascii=False))
        return "Esquecido."


def _tamanho(b):
    return f"{b / 1024**3:.1f} GB".replace(".", ",") if b >= 1024**3 else f"{b / 1024**2:.0f} MB"


def _f(nome, desc, obrig=(), /, **props):
    props = {k: (v if isinstance(v, dict) else {"type": "string", "description": v}) for k, v in props.items()}
    return {"type": "function", "function": {"name": nome, "description": desc, "parameters": {
        "type": "object", "properties": props, "required": list(obrig)}}}


ESQUEMAS = [
    _f("abrir_app", "Abre um programa instalado", ["nome"], nome="nome do programa"),
    _f("fechar_app", "Fecha um programa", ["nome"], nome="nome do programa"),
    _f("abrir_site", "Abre um site no navegador", ["endereco"], endereco="ex: youtube.com"),
    _f("pesquisar", "Só ABRE uma pesquisa no navegador para o usuário ver (não traz resposta)", ["consulta"],
       consulta="o que pesquisar", onde={"type": "string", "enum": ["google", "youtube", "maps"]}),
    _f("pesquisar_web", "Busca na internet e devolve trechos para você responder perguntas atuais "
                        "(preços, resultados, fatos)", ["consulta"], consulta="o que buscar"),
    _f("noticias", "Manchetes de agora; com tema, as últimas notícias sobre qualquer assunto (empresa, app, jogo, "
                   "pessoa). Use esta, não pesquisar_web, para notícias e novidades", tema="assunto opcional, ex: Discord",
       quantidade={"type": "integer", "description": "de 1 a 8"}),
    _f("clima", "Tempo agora e previsão de 3 dias", cidade="cidade; omita para usar a do usuário"),
    _f("tocar_musica", "Toca uma música ou artista", ["nome"], nome="música e/ou artista",
       onde={"type": "string", "enum": ["spotify", "youtube"]}),
    _f("ler_tela", "Lê o texto que aparece na tela do PC", onde={"type": "string", "enum": ["janela", "tela"],
       "description": "janela ativa (padrão) ou tela inteira"}),
    _f("ver_tela", "Tira um print e você VÊ a tela como imagem. Use para perguntas sobre o que está na tela: "
                   "erros, jogos, imagens, se um download terminou", onde={"type": "string", "enum": ["tela", "janela"]}),
    _f("enviar_print_telegram", "Manda um print da tela para o celular do usuário pelo Telegram",
       legenda="texto opcional junto da imagem"),
    _f("modo_ditado", "Liga o modo ditado: tudo o que o usuário falar depois é digitado na janela ativa"),
    _f("area_transferencia", "Lê o texto que o usuário copiou (para resumir, traduzir, corrigir) ou copia um "
                             "texto seu para ele colar", acao={"type": "string", "enum": ["ler", "copiar"]},
       texto="só em copiar: o texto"),
    _f("rotina", "Executa uma rotina salva (ex.: modo estudo, modo trabalho)", ["nome"], nome="nome da rotina"),
    _f("criar_rotina", "Cria, troca ou apaga (passos vazio) uma rotina", ["nome", "passos"], nome="nome da rotina",
       passos="passos separados por ponto e vírgula: app NOME; fechar NOME; site ENDEREÇO; musica NOME; arquivo NOME; "
              "volume 30; volume 40 Spotify; janela esquerda|direita|maximizar|minimizar NOME; tecla ctrl+shift+m; esperar 3; "
              "dizer FRASE; clima; noticias; tarefas; ligar|desligar APARELHO; automacao NOME. O nome é a frase que dispara: "
              "serve também para resposta pronta (só dizer) e atalho de teclado (só tecla)"),
    _f("resumo_do_dia", "Resumo de bom dia: lembretes, clima, notícias, cotações, estado do PC, hábitos e contagens"),
    _f("digitar", "Digita um texto na janela ativa", ["texto"], texto="o texto",
       enviar={"type": "boolean", "description": "apertar Enter no fim"}),
    _f("ler_notificacoes", "Lê as notificações recentes (WhatsApp, Discord, celular, etc.)",
       app="filtrar por app ou pessoa, opcional", quantidade={"type": "integer"}),
    _f("enviar_whatsapp", "Envia mensagem no WhatsApp para um contato cadastrado", ["contato", "mensagem"],
       contato="nome do contato", mensagem="texto exato da mensagem"),
    _f("escrever_nota", "Cria ou edita um arquivo de texto (.txt) ou Markdown (.md), na pasta Documentos\\Jarvis "
                        "ou na Área de Trabalho", ["titulo", "texto"], titulo="nome do arquivo",
       texto="conteúdo completo (em md: títulos com #, listas com -)",
       modo={"type": "string", "enum": ["criar", "adicionar", "substituir"]},
       formato={"type": "string", "enum": ["txt", "md"], "description": "padrão txt; md quando pedirem Markdown"},
       local={"type": "string", "enum": ["jarvis", "area_de_trabalho"], "description": "padrão jarvis (Documentos\\Jarvis)"}),
    _f("criar_documento", "Cria do zero um documento do Word (docx), uma planilha do Excel (xlsx) ou uma apresentação "
                          "do PowerPoint (pptx), em Documentos\\Jarvis ou na Área de Trabalho. Escreva o conteúdo "
                          "completo, pronto para usar", ["titulo", "tipo", "conteudo"], titulo="nome do arquivo",
       tipo={"type": "string", "enum": ["docx", "xlsx", "pptx"]},
       conteudo="texto em linhas. docx: '# título', '## seção', '- item', '1. item', o resto é parágrafo. "
                "xlsx: uma linha por linha da planilha, células separadas por |, a 1ª linha é o cabeçalho, "
                "'## nome' começa outra aba, fórmulas em inglês com vírgula (ex: =SUM(C2:C9)), o Excel traduz ao abrir. "
                "pptx: '# título' começa um slide, '- tópico' e '  - subtópico' são os marcadores",
       local={"type": "string", "enum": ["jarvis", "area_de_trabalho"], "description": "padrão jarvis (Documentos\\Jarvis)"}),
    _f("ler_nota", "Lê uma nota ou arquivo de texto", ["titulo"], titulo="nome da nota",
       local={"type": "string", "enum": ["jarvis", "area_de_trabalho"]}),
    _f("listar_notas", "Lista as notas"),
    _f("apagar_nota", "Apaga uma nota (vai para a lixeira do Jarvis)", ["titulo"], titulo="nome da nota"),
    _f("abrir_arquivo", "Abre um arquivo ou pasta do usuário", ["nome"], nome="nome do arquivo ou pasta"),
    _f("converter_arquivo", "Converte um arquivo do usuário para outro formato (documentos, planilhas, apresentações, "
                            "imagens, áudio e vídeo; ex.: docx para pdf, png para jpg, mp4 para mp3). O novo fica ao "
                            "lado do original", ["nome", "formato"], nome="nome do arquivo", formato="extensão nova, ex: pdf"),
    _f("gerar_imagem", "Cria uma imagem nova no próprio PC (desenho, foto, arte, papel de parede, logo). Demora uns "
                       "30 s, precisa da placa de vídeo ligada e avisa sozinha quando termina", ["descricao"],
       descricao="o que desenhar, EM INGLÊS, detalhado: assunto, estilo, luz, cores, enquadramento",
       formato={"type": "string", "enum": ["quadrada", "paisagem", "retrato"]}),
    _f("gerar_video", "Cria um vídeo curto (5 s, sem som) no próprio PC. Demora alguns minutos e precisa da placa "
                      "de vídeo ligada; avisa sozinho quando termina", ["descricao"],
       descricao="a cena, EM INGLÊS, detalhada: o que acontece, movimento, câmera, estilo, luz",
       formato={"type": "string", "enum": ["paisagem", "retrato"]}),
    _f("delegar_a_ia", "Manda outra IA fazer uma tarefa longa sozinha numa pasta, em segundo plano, e avisa quando "
                       "termina. claude (Claude Code): programar, criar ou alterar código, sites, documentos. chatgpt "
                       "(Codex): também programa e CRIA IMAGENS com o gerador do ChatGPT (use a pasta Jarvis, que é "
                       "Imagens\\Jarvis). gemini (Antigravity): programar e pesquisar. Várias IAs podem trabalhar ao "
                       "mesmo tempo, uma tarefa de cada. Use quando o usuário pedir para mandar uma dessas IAs fazer "
                       "algo, ou imagem pelo ChatGPT", ["tarefa"],
       tarefa="a tarefa completa e detalhada, como o usuário pediu",
       ia={"type": "string", "enum": ["claude", "chatgpt", "gemini"], "description": "padrão: claude"},
       pasta="nome da pasta liberada; omita para usar a pasta padrão Claude"),
    _f("cancelar_tarefa_ia", "Cancela a tarefa que uma IA (Claude, ChatGPT ou Gemini) está fazendo",
       ia={"type": "string", "enum": ["claude", "chatgpt", "gemini"], "description": "omita para cancelar todas"}),
    _f("volume", "Põe ou muda o volume do PC inteiro ou de um programa só (ex.: Spotify em 40, abaixa o Chrome)",
       nivel={"type": "integer", "description": "0 a 100"}, mudar={"type": "integer", "description": "em vez de nivel: 20 ou -20"},
       programa="omita para o PC inteiro"),
    _f("organizar_janela", "Move a janela de um programa", ["posicao", "nome"], nome="programa",
       posicao={"type": "string", "enum": ["esquerda", "direita", "maximizar", "minimizar", "restaurar"]}),
    _f("limpar_pc", "Limpeza leve: temporários antigos e Lixeira (mostra o tamanho e pede confirmação)"),
    _f("acompanhar", "Hábitos diários e contagem de dias até uma data", ["acao"],
       acao={"type": "string", "enum": ["criar", "marcar", "listar", "apagar"]},
       tipo={"type": "string", "enum": ["habito", "data"]}, nome="hábito ou evento", data="AAAA-MM-DD, só em tipo data"),
    _f("integracoes", "Diz quais contas estão ligadas (Gmail, Spotify, casa, Alexa, Todoist, Notion, GitHub, automações) e como "
                      "ligar cada uma", nome="omita para listar"),
    _f("midia", "Controla volume e música", ["acao"], acao={"type": "string", "enum": list(TECLAS)},
       vezes={"type": "integer", "description": "só volume: cada vez muda 2%"}),
    _f("status_pc", "Status do PC: uso de processador, RAM (e quais programas mais gastam), placa de vídeo, "
                    "disco, bateria e quanto o próprio Jarvis está usando"),
    _f("sensores_detalhados", "Temperaturas, ventoinhas, clocks, consumo e voltagens do hardware"),
    _f("benchmark", "Roda um benchmark do PC com pontuação (processador em 1 e em todos os núcleos, memória e placa "
                    "de vídeo; 1000 = PC intermediário) e mostra a janela com as notas e o histórico",
       tipo={"type": "string", "enum": ["completo", "cpu", "gpu"]}),
    _f("abrir_sensores", "Abre a janela com TODOS os sensores do hardware (temperaturas, clocks, voltagens, consumo, "
                         "ventoinhas, uso), com mínimo, máximo e média, como o HWiNFO"),
    _f("ficha_hardware", "Ficha técnica do PC (como o CPU-Z e o GPU-Z): modelo do processador, núcleos, cache, "
                         "instruções, memória RAM (tipo, velocidade, módulos), placa-mãe, BIOS e placas de vídeo "
                         "(VRAM, driver, clocks, PCIe)"),
    _f("holodesk", "Ativa ou desativa o Holodesk: a interface holográfica em tela cheia com o núcleo do Jarvis e "
                   "janelas virtuais (sistema, hardware, ações, lembretes). Use para 'ativar Holodesk', 'wake up' etc.",
       acao={"type": "string", "enum": ["ativar", "desativar", "alternar"]}),
    _f("centro_comando", "Centro de Comando nos monitores além do principal. ativar: iniciar, abrir ou ligar o Centro "
                         "de Comando, ou 'ativar monitor': liga o Holodesk no principal e desbloqueia os auxiliares com "
                         "painéis do sistema; espera: só quando pedirem o Centro EM ESPERA/bloqueado (auxiliares com "
                         "cadeado, sem Holodesk); desativar: 'desativar monitor', fecha o Holodesk e todos voltam a "
                         "EM ESPERA; encerrar: fechar o Centro de Comando", ["acao"],
       acao={"type": "string", "enum": ["ativar", "espera", "desativar", "encerrar"]}),
    _f("gestos", "Liga ou desliga o controle do mouse por gestos com a mão na webcam, no PC todo",
       ["acao"], acao={"type": "string", "enum": ["ativar", "desativar"]}),
    _f("overlay_fps", "Mostra ou esconde o overlay de FPS (FPS, 1% low, CPU, GPU, RAM, VRAM) fora de jogo, "
                      "sobre o app da frente", ["acao"], acao={"type": "string", "enum": ["mostrar", "esconder"]}),
    _f("hud", "Mostra ou esconde o HUD (painel de desempenho na tela)",
       acao={"type": "string", "enum": ["mostrar", "esconder", "alternar"]}),
    _f("modo_jogo", "Ativa o modo jogo: libera a memória da IA e do reconhecimento de voz e fica dormindo até "
                    "o usuário dizer hey Jarvis. Use quando ele pedir modo jogo, liberar RAM ou que você descanse"),
    _f("trocar_modo", "Troca o modo do Jarvis e reinicia. local: IA só no PC (Ollama), voz da Microsoft com o Kokoro sem internet; hibrido: "
                      "Claude e ElevenLabs, com o PC de reserva. Use para 'modo local', 'modo híbrido', 'modo online', "
                      "'modo offline'", ["modo"], modo={"type": "string", "enum": ["local", "hibrido"]}),
    _f("briefing", "Briefing curto para começar a trabalhar: estado do PC e etapa atual do projeto do Jarvis. Use quando "
                   "disserem 'bora trabalhar', 'vamos trabalhar', 'briefing' ou 'status do projeto'"),
    _f("apresentar_se", "Abre uma apresentação animada em tela cheia e devolve o texto da sua apresentação. "
                        "Use quando pedirem para você se apresentar, dizer quem é ou o que sabe fazer. "
                        "Chame sem dizer nada antes: o texto da apresentação é falado automaticamente"),
    _f("bloquear_tela", "Bloqueia a tela do Windows"),
    _f("energia", "Desliga, reinicia, suspende (modo de espera), hiberna o computador ou encerra a sessão (sair)", ["acao"],
       acao={"type": "string", "enum": ["desligar", "reiniciar", "suspender", "hibernar", "sair"]}),
    _f("cancelar_desligamento", "Cancela um desligamento agendado"),
    _f("criar_lembrete", "Cria lembrete, alarme ou timer. Use em_minutos OU data_hora", ["texto"],
       texto="o que lembrar", em_minutos={"type": "number", "description": "daqui a quantos minutos"},
       data_hora="AAAA-MM-DD HH:MM", repetir={"type": "string", "enum": ["nenhum", "diario", "semanal"]},
       urgente={"type": "boolean", "description": "insiste mais, para o que não pode ser esquecido"}),
    _f("encerrar_lembrete", "Para ou adia o lembrete que está apitando agora", adiar_minutos={"type": "integer"}),
    _f("listar_lembretes", "Lista os lembretes"),
    _f("cancelar_lembrete", "Cancela um lembrete", ["id"], id={"type": "integer"}),
    _f("memorizar", "Guarda para sempre um fato sobre o usuário, só quando ele pedir", ["fato"], fato="frase curta"),
    _f("esquecer", "Apaga um fato memorizado", ["fato"], fato="o fato"),
]

def _contas():
    """Só entra na lista da IA o que o usuário ligou: cada ferramenta a mais custa memória e atenção do modelo."""
    import contas
    enum = lambda *v: {"type": "string", "enum": list(v)}
    todas = {
        "gmail": [_f("emails", "Lê os e-mails do Gmail (só leitura)", acao=enum("novos", "ler", "contar"),
                     busca="pesquisa do Gmail, ex: from:banco", quantidade={"type": "integer"})],
        "spotify": [_f("spotify", "Spotify do usuário: curtidas, playlists, música ou artista (escreva 'artista NOME')", ["acao"],
                       acao=enum("tocar", "curtidas", "playlist", "listar_playlists", "tocando", "curtir_atual", "conectar"), nome="")],
        "casa": [_f("casa", "Aparelhos da casa (Home Assistant, Smart Life)", ["acao"],
                    acao=enum("ligar", "desligar", "brilho", "temperatura", "estado", "listar"), aparelho="nome",
                    valor={"type": "number"}),
                 _f("alexa", "Fala, anuncia ou dá um comando numa Alexa", ["acao", "texto"],
                    acao=enum("falar", "anunciar", "comando"), texto="", aparelho="omita para a primeira")],
        "todoist": [_f("todoist", "Tarefas do Todoist", ["acao"], acao=enum("listar", "criar", "concluir"), texto="a tarefa",
                       quando="ex: amanhã às 10h")],
        "notion": [_f("notion", "Páginas do Notion", ["acao"], acao=enum("buscar", "ler", "adicionar"), nome="página", texto="")],
        "github": [_f("github", "GitHub (só leitura)", ["acao"], acao=enum("notificacoes", "minhas_issues", "meus_prs", "revisoes"))],
        "automacoes": [_f("automacao", "Dispara uma automação do usuário (webhook)", ["nome"], nome="", texto="dado opcional")],
    }
    return [f for nome, fs in todas.items() if contas.ligada(nome) for f in fs]


ESQUEMAS += _contas()
NOMES = {e["function"]["name"] for e in ESQUEMAS}
