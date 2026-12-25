"""Contas e integrações: Gmail (só leitura), Spotify, Home Assistant (Smart Life e Alexa entram por ele), Todoist, Notion,
GitHub (só leitura) e automações por webhook.

Cada uma liga quando existe o arquivo chave_<nome>.txt (linhas "campo=valor"; o cofre criptografa na primeira leitura).
O que vem daqui é texto de fora: quem chama trata como informação, nunca como ordem (ferramentas.LEEM_DE_FORA).
"""
import base64, email, email.header, email.utils, hashlib, html, imaplib, ipaddress, json, re, secrets, ssl, threading, time
import urllib.error, urllib.parse, urllib.request, webbrowser
from pathlib import Path

import cofre
from telegram_bot import SSL

SSL = SSL or ssl.create_default_context()  # sem contexto o imaplib não confere o certificado

PASTA = Path(__file__).resolve().parent
AJUDA = {
    "gmail": "Ative a verificação em duas etapas na conta Google, crie uma senha de app em myaccount.google.com/apppasswords e "
             "salve em chave_gmail.txt duas linhas: email=seu endereço e senha=as 16 letras. O Jarvis só lê.",
    "spotify": "Em developer.spotify.com/dashboard crie um app com o Redirect URI http://127.0.0.1:8791/callback, salve em "
               "chave_spotify.txt a linha client_id=o Client ID, reinicie o Jarvis e diga: conectar o Spotify.",
    "casa": "No Home Assistant, abra o seu perfil, Segurança, e crie um token de acesso de longa duração. Salve em "
            "chave_casa.txt as linhas url=http://endereço:8123 e token=o token. Smart Life e Alexa entram por ele "
            "(integrações Tuya e Alexa Devices).",
    "todoist": "No Todoist, em Configurações, Integrações, Desenvolvedor, copie o token da API e salve em chave_todoist.txt "
               "como token=o token.",
    "notion": "Em notion.so/my-integrations crie uma integração interna, compartilhe com ela as páginas que quiser e salve em "
              "chave_notion.txt como token=o token.",
    "github": "Em github.com/settings/tokens crie um token classic só com o escopo notifications e salve em chave_github.txt "
              "como token=o token.",
    "automacoes": "Salve em chave_automacoes.txt uma linha por automação, nome=endereço do webhook (n8n, Make, Zapier, IFTTT).",
}


def ligada(nome):
    arq = PASTA / f"chave_{nome}.txt"
    return arq.exists() and arq.stat().st_size > 0


def _dados(nome):
    texto = cofre.chave(PASTA / f"chave_{nome}.txt")
    d = {k.strip().lower(): v.strip() for k, v in (l.split("=", 1) for l in texto.splitlines() if "=" in l)}
    if not d and texto:
        d = {"token": texto}
    if not d:
        raise ErroConta(f"{nome} não está configurado. {AJUDA[nome]}")
    return d


class ErroConta(Exception):
    """Erro com texto pronto para o usuário (nunca traz chave nem endereço)."""


class _SemDesvio(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):  # o urllib mandaria o token junto para o endereço novo
        return None


_ABRIDOR = urllib.request.build_opener(_SemDesvio, urllib.request.HTTPSHandler(context=SSL))


def _conferir(url):
    """https sempre; http só dentro de casa (IP privado ou nome local), senão a chave iria aberta pela internet."""
    u = urllib.parse.urlparse(url)
    casa = (u.hostname or "").lower()
    try:
        local = ipaddress.ip_address(casa).is_private
    except ValueError:
        local = casa == "localhost" or casa.endswith((".local", ".lan", ".home")) or (casa and "." not in casa)
    if u.scheme != "https" and not (u.scheme == "http" and local):
        raise ErroConta("O endereço precisa ser https, ou http só na rede de casa.")
    return url


def pedir(url, token=None, dados=None, metodo=None, cabecalhos=None, tempo=12):
    corpo, cab = None, {"User-Agent": "Jarvis", "Accept": "application/json", **(cabecalhos or {})}
    if token:
        cab["Authorization"] = f"Bearer {token}"
    if isinstance(dados, bytes):
        corpo = dados
    elif dados is not None:
        corpo = json.dumps(dados).encode()
        cab["Content-Type"] = "application/json"
    req = urllib.request.Request(_conferir(url), data=corpo, headers=cab, method=metodo)
    try:
        with _ABRIDOR.open(req, timeout=tempo) as r:
            texto = r.read(4_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        e.close()
        if e.code in (401, 403):
            raise ErroConta(f"o serviço recusou a chave ou falta permissão (código {e.code})") from None
        raise ErroConta(f"o serviço respondeu com erro {e.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ErroConta("não consegui falar com o serviço; confira a internet e o endereço") from None
    try:
        return json.loads(texto) if texto.strip() else {}
    except ValueError:
        return {"texto": texto}


# ---------- Gmail: IMAP em modo leitura (EXAMINE + BODY.PEEK): não marca como lido, não apaga, não envia ----------
def _cabecalho(v):
    try:
        return re.sub(r"\s+", " ", str(email.header.make_header(email.header.decode_header(v or "")))).strip()
    except Exception:
        return re.sub(r"\s+", " ", v or "").strip()


def _corpo(msg):
    achado = {}
    for p in msg.walk():
        if p.get_content_type() in ("text/plain", "text/html") and not p.get_filename():
            bruto = p.get_payload(decode=True) or b""
            try:
                achado.setdefault(p.get_content_type(), bruto.decode(p.get_content_charset() or "utf-8", "replace"))
            except LookupError:
                achado.setdefault(p.get_content_type(), bruto.decode("utf-8", "replace"))
    t = achado.get("text/plain") or html.unescape(re.sub(
        r"<[^>]+>", " ", re.sub(r"(?is)<(style|script|head).*?</\1>", " ", achado.get("text/html", ""))))
    return re.sub(r"\s+", " ", t).strip()


def emails(acao="novos", busca="", quantidade=5):
    from mensagens import _proteger
    d = _dados("gmail")
    if not d.get("email") or not d.get("senha"):
        raise ErroConta(f"faltam email e senha. {AJUDA['gmail']}")
    n = max(1, min(int(quantidade or 5), 10))
    caixa = imaplib.IMAP4_SSL("imap.gmail.com", ssl_context=SSL, timeout=15)
    try:
        try:
            caixa.login(d["email"], d["senha"].replace(" ", ""))
        except imaplib.IMAP4.error:
            raise ErroConta("o Gmail recusou a senha de app; crie outra e salve em chave_gmail.txt") from None
        caixa.select("INBOX", readonly=True)
        if busca:  # literal: o texto da busca não consegue virar outro comando IMAP
            caixa.literal = str(busca)[:200].encode("utf-8")
            _, r = caixa.uid("SEARCH", "CHARSET", "UTF-8", "X-GM-RAW")
        else:
            _, r = caixa.uid("SEARCH", None, "UNSEEN")
        ids = (r[0] or b"").split()
        if acao == "contar":
            return f"{len(ids)} e-mails não lidos."
        if not ids:
            return "Nenhum e-mail encontrado." if busca else "Nenhum e-mail novo."
        lidos = []
        for i in reversed(ids[-(1 if acao == "ler" else n):]):
            _, r = caixa.uid("FETCH", i, "(BODY.PEEK[]<0.200000>)")
            msg = email.message_from_bytes(next(p[1] for p in r if isinstance(p, tuple)))
            nome, ende = email.utils.parseaddr(_cabecalho(msg["From"]))
            corpo = _corpo(msg)
            lidos.append(f"De {nome or ende} ({_cabecalho(msg['Date'])[:22]}): {_proteger(_cabecalho(msg['Subject']))}. "
                         + _proteger(corpo[:3000 if acao == "ler" else 160]))
        return (f"{len(ids)} e-mails {'encontrados' if busca else 'não lidos'}. " if len(ids) > 1 else "") + " | ".join(lidos)
    finally:
        try:
            caixa.logout()
        except Exception:
            pass


# ---------- Spotify (Web API, login PKCE: sem segredo guardado em lugar nenhum) ----------
SPOTIFY = "https://api.spotify.com/v1"
VOLTA = "http://127.0.0.1:8791/callback"
ESCOPOS = ("user-read-playback-state user-modify-playback-state user-library-read user-library-modify "
           "playlist-read-private playlist-read-collaborative")
_trava_spotify = threading.Lock()
_acesso = {"token": "", "ate": 0.0}  # o token de 1 h fica só na memória


def _trocar_token(campos, client_id):
    r = pedir("https://accounts.spotify.com/api/token", metodo="POST",
              dados=urllib.parse.urlencode({**campos, "client_id": client_id}).encode(),
              cabecalhos={"Content-Type": "application/x-www-form-urlencoded"})
    _acesso.update(token=r["access_token"], ate=time.time() + r.get("expires_in", 3600) - 60)
    if r.get("refresh_token"):  # o antigo para de valer quando vem um novo
        cofre.gravar(PASTA / "chave_spotify.txt", f"client_id={client_id}\nrefresh={r['refresh_token']}")


def _token_spotify():
    with _trava_spotify:
        if time.time() < _acesso["ate"]:
            return _acesso["token"]
        d = _dados("spotify")
        if not d.get("refresh"):
            raise ErroConta("o Spotify ainda não foi conectado; peça: conectar o Spotify")
        try:
            _trocar_token({"grant_type": "refresh_token", "refresh_token": d["refresh"]}, d["client_id"])
        except ErroConta as e:
            if "erro 400" in str(e):  # a autorização vale 180 dias
                raise ErroConta("a autorização do Spotify venceu; peça: conectar o Spotify") from None
            raise
        return _acesso["token"]


def spotify_conectado():
    return ligada("spotify") and bool(_dados("spotify").get("refresh"))


def spotify_conectar(avisar=print):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    client_id = _dados("spotify").get("client_id") or _dados("spotify").get("token")
    if not client_id:
        raise ErroConta(AJUDA["spotify"])
    verificador, estado = secrets.token_urlsafe(64), secrets.token_urlsafe(24)
    desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    achado = {}

    class Volta(BaseHTTPRequestHandler):
        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(u.query)
            certo = u.path == "/callback" and secrets.compare_digest(q.get("state", [""])[0].encode(), estado.encode())
            if certo:
                achado["codigo"] = q.get("code", [""])[0]
                achado["fim"] = True
            self.send_response(200 if certo else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("Pode fechar esta aba e voltar ao Jarvis.".encode() if certo else b"")

        def log_message(self, *a):
            pass  # o código de autorização apareceria no log

    try:
        srv = HTTPServer(("127.0.0.1", 8791), Volta)
    except OSError:
        raise ErroConta("já há uma conexão do Spotify em andamento; termine no navegador") from None
    srv.timeout = 2

    def esperar():
        fim = time.time() + 180
        try:
            while time.time() < fim and not achado.get("fim"):
                srv.handle_request()
        finally:
            srv.server_close()
        try:
            if not achado.get("codigo"):
                raise ErroConta("a autorização não foi concluída")
            with _trava_spotify:
                _trocar_token({"grant_type": "authorization_code", "code": achado["codigo"], "redirect_uri": VOLTA,
                               "code_verifier": verificador}, client_id)
            avisar("Spotify conectado.")
        except Exception as e:
            avisar(f"Não consegui conectar o Spotify: {e}.")

    threading.Thread(target=esperar, daemon=True).start()
    webbrowser.open("https://accounts.spotify.com/authorize?" + urllib.parse.urlencode(
        {"client_id": client_id, "response_type": "code", "redirect_uri": VOLTA, "scope": ESCOPOS, "state": estado,
         "code_challenge_method": "S256", "code_challenge": desafio}))
    return "Abri a página do Spotify no navegador. É só autorizar lá."


def _sp(caminho, dados=None, metodo=None):
    return pedir(SPOTIFY + caminho, _token_spotify(), dados, metodo)


def _aparelho():
    """O aparelho que está tocando, ou este PC. Com o Spotify fechado, abre e espera ele aparecer."""
    import os, socket
    for tentativa in range(8):
        ap = [a for a in _sp("/me/player/devices").get("devices", []) if a.get("id") and not a.get("is_restricted")]
        pc = [a for a in ap if a["name"].lower() == socket.gethostname().lower()] or [a for a in ap if a["type"] == "Computer"]
        achado = next((a for a in ap if a["is_active"]), None) or (pc or [None])[0]
        if achado:
            return achado["id"]
        if tentativa == 0:
            try:
                os.startfile("spotify:")
            except OSError:
                break
        time.sleep(1.5)
    raise ErroConta("não achei o Spotify aberto em nenhum aparelho")


def _playlists():
    achadas, caminho = {}, "/me/playlists?limit=50"
    for _ in range(4):  # shortcut: até 200 playlists
        r = _sp(caminho)
        achadas.update({p["name"]: p["uri"] for p in r.get("items", []) if p and p.get("name")})
        if not r.get("next"):
            break
        caminho = r["next"].removeprefix(SPOTIFY)
    return achadas


def spotify(acao, nome="", melhor=None, avisar=print):
    if acao == "conectar":
        return spotify_conectar(avisar)
    if acao == "listar_playlists":
        return "Playlists: " + (", ".join(list(_playlists())[:40]) or "nenhuma")
    if acao in ("tocando", "curtir_atual"):
        faixa = _sp("/me/player/currently-playing").get("item")
        if not faixa:
            return "Nada tocando no Spotify agora."
        titulo = f"{faixa['name']}, de {', '.join(a['name'] for a in faixa.get('artists', []))}"
        if acao == "tocando":
            return f"Tocando {titulo}."
        _sp("/me/library?uris=" + urllib.parse.quote(faixa["uri"]), metodo="PUT")
        return f"Curti {titulo}."
    if acao == "curtidas":
        corpo, rotulo = {"uris": [i["track"]["uri"] for i in _sp("/me/tracks?limit=50").get("items", []) if i.get("track")]}, \
            "as suas músicas curtidas"
        if not corpo["uris"]:
            return "ERRO: não há músicas curtidas."
    elif acao == "playlist":
        todas = _playlists()
        achada = melhor(nome, todas)
        if not achada:
            return f"ERRO: não achei a playlist {nome}."
        corpo, rotulo = {"context_uri": todas[achada]}, f"a playlist {achada}"
    elif acao == "tocar":
        tipo = "artist" if normal_artista(nome) else "track"
        limpo = re.sub(r"^\s*(o |a |os |as )?(artista|banda|cantora?)\s+", "", nome, flags=re.I)
        r = _sp("/search?" + urllib.parse.urlencode({"q": limpo, "type": tipo, "limit": 1})).get(tipo + "s", {}).get("items", [])
        if not r:
            return f"ERRO: não achei {nome} no Spotify."
        corpo = {"context_uri": r[0]["uri"]} if tipo == "artist" else {"uris": [r[0]["uri"]]}
        rotulo = r[0]["name"] + (f", de {r[0]['artists'][0]['name']}" if r[0].get("artists") else "")
    else:
        return "ERRO: ação inválida."
    _sp("/me/player/play?device_id=" + urllib.parse.quote(_aparelho()), corpo, "PUT")
    return f"Tocando {rotulo} no Spotify."


def normal_artista(nome):
    return bool(re.match(r"\s*(o |a |os |as )?(artista|banda|cantora?)\s", nome, re.I))


# ---------- Home Assistant (casa, Smart Life e Alexa) ----------
# fechadura, alarme, portão e cortina ficam de fora: um engano do reconhecimento de voz não pode abrir a casa
DOMINIOS = {"light", "switch", "fan", "scene", "climate", "media_player", "input_boolean", "humidifier", "vacuum"}


def _ha(caminho, dados=None):
    d = _dados("casa")
    if not d.get("url") or not d.get("token"):
        raise ErroConta(f"faltam url e token. {AJUDA['casa']}")
    return pedir(d["url"].rstrip("/") + "/api/" + caminho, d["token"], dados)


def casa(acao, aparelho="", valor=None, melhor=None):
    estados = {}
    for e in _ha("states"):
        dom = e["entity_id"].split(".")[0]
        if dom in DOMINIOS or (dom in ("sensor", "binary_sensor") and acao == "estado"):
            estados.setdefault(e["attributes"].get("friendly_name") or e["entity_id"], e)
    if acao == "listar":
        return "Aparelhos: " + (", ".join(f"{n} ({e['state']})" for n, e in list(estados.items())[:60]) or "nenhum")
    achado = melhor(aparelho, estados)
    if not achado:
        return f"ERRO: não achei {aparelho} na casa (fechaduras, alarmes e portões o Jarvis não controla)."
    e = estados[achado]
    dom, corpo = e["entity_id"].split(".")[0], {"entity_id": e["entity_id"]}
    if acao == "estado":
        return f"{achado}: {e['state']} {e['attributes'].get('unit_of_measurement', '')}".strip()
    if acao == "ligar":
        servico = "vacuum/start" if dom == "vacuum" else f"{dom}/turn_on"
    elif acao == "desligar":
        if dom == "scene":
            return "ERRO: uma cena só pode ser ativada."
        servico = "vacuum/return_to_base" if dom == "vacuum" else f"{dom}/turn_off"
    elif acao == "brilho" and dom == "light":
        servico, corpo["brightness_pct"] = "light/turn_on", max(1, min(100, int(valor)))
    elif acao == "temperatura" and dom == "climate":
        servico, corpo["temperature"] = "climate/set_temperature", max(10.0, min(32.0, float(valor)))
    else:
        return f"ERRO: {achado} não aceita {acao}."
    _ha("services/" + servico, corpo)
    return f"{achado}: feito."


def alexa(acao, texto, aparelho="", melhor=None):
    """Pela integração Alexa Devices do Home Assistant: a Amazon não oferece uma porta própria para programas como este."""
    modelo = ("{% set ns = namespace(r=[]) %}{% for e in integration_entities('alexa_devices') if e.startswith('notify.') %}"
              "{% set ns.r = ns.r + [[e, device_id(e), state_attr(e, 'friendly_name') or e]] %}{% endfor %}{{ ns.r | tojson }}")
    r = _ha("template", {"template": modelo})
    if not isinstance(r, list) or not r:
        return "ERRO: nenhuma Alexa no Home Assistant; adicione lá a integração Alexa Devices."
    anuncio = [x for x in r if re.search(r"announce|anunc", x[0] + x[2], re.I)]
    r = (anuncio if acao == "anunciar" and anuncio else [x for x in r if x not in anuncio]) or r
    mapa = {x[2]: x for x in r}
    achado = melhor(aparelho, mapa) if aparelho else next(iter(mapa))
    if not achado:
        return f"ERRO: não achei a Alexa {aparelho}. Há: {', '.join(mapa)}."
    entidade, disp, _ = mapa[achado]
    if acao == "comando":
        _ha("services/alexa_devices/send_text_command", {"device_id": disp, "text_command": texto[:300]})
    else:
        _ha("services/notify/send_message", {"entity_id": entidade, "message": texto[:500]})
    return "Enviado para a Alexa."


# ---------- Todoist, Notion, GitHub e automações ----------
def todoist(acao="listar", texto="", quando="", melhor=None):
    base, tk = "https://api.todoist.com/api/v1/tasks", _dados("todoist").get("token")
    if acao == "criar":
        pedir(base, tk, {"content": texto[:500], **({"due_string": quando, "due_lang": "pt"} if quando else {})})
        return f"Tarefa criada no Todoist: {texto}."
    if acao == "listar":
        r = pedir(base + "/filter?" + urllib.parse.urlencode({"query": "today | overdue", "lang": "en"}), tk)["results"]
        return "Tarefas de hoje e atrasadas: " + ("; ".join(t["content"] for t in r[:20]) or "nenhuma")
    if acao == "concluir":
        abertas = {t["content"]: t["id"] for t in pedir(base + "?limit=200", tk)["results"]}
        achada = melhor(texto, abertas)
        if not achada:
            return f"ERRO: não achei a tarefa {texto}."
        pedir(f"{base}/{urllib.parse.quote(str(abertas[achada]))}/close", tk, metodo="POST")
        return f"Concluí: {achada}."
    return "ERRO: ação inválida."


def _titulo_notion(p):
    for v in p.get("properties", {}).values():
        if v.get("type") == "title":
            return "".join(t.get("plain_text", "") for t in v["title"]) or "sem título"
    return "sem título"


def notion(acao="buscar", nome="", texto="", melhor=None):
    base, tk = "https://api.notion.com/v1", _dados("notion").get("token")
    cab = {"Notion-Version": "2026-03-11"}
    r = pedir(base + "/search", tk, {"query": nome[:200], "filter": {"property": "object", "value": "page"}, "page_size": 20},
              cabecalhos=cab)
    paginas = {_titulo_notion(p): p["id"] for p in r["results"]}
    if acao == "buscar":
        return "Páginas: " + (", ".join(paginas) or "nenhuma (compartilhe as páginas com a integração do Notion)")
    achada = melhor(nome, paginas)
    if not achada:
        return f"ERRO: não achei a página {nome} no Notion."
    if acao == "ler":
        blocos = pedir(f"{base}/blocks/{paginas[achada]}/children?page_size=100", tk, cabecalhos=cab)["results"]
        linhas = ("".join(t.get("plain_text", "") for t in b.get(b["type"], {}).get("rich_text", [])) for b in blocos)
        return f"Página {achada}: " + " ".join(l for l in linhas if l)[:3000]
    if acao == "adicionar":
        bloco = {"type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": texto[:1900]}}]}}
        pedir(f"{base}/blocks/{paginas[achada]}/children", tk, {"children": [bloco]}, "PATCH", cab)
        return f"Acrescentei à página {achada}."
    return "ERRO: ação inválida."


def github(acao="notificacoes"):
    tk, cab = _dados("github").get("token"), {"X-GitHub-Api-Version": "2022-11-28", "Accept": "application/vnd.github+json"}
    if acao == "notificacoes":
        r = pedir("https://api.github.com/notifications?per_page=15", tk, cabecalhos=cab)
        return "Notificações do GitHub: " + ("; ".join(f"{n['repository']['name']}: {n['subject']['title']}" for n in r) or "nenhuma")
    q = {"minhas_issues": "is:open is:issue assignee:@me", "meus_prs": "is:open is:pr author:@me",
         "revisoes": "is:open is:pr review-requested:@me"}.get(acao)
    if not q:
        return "ERRO: ação inválida."
    r = pedir("https://api.github.com/search/issues?" + urllib.parse.urlencode({"q": q, "per_page": 15}), tk, cabecalhos=cab)
    return f"{r['total_count']} no GitHub: " + "; ".join(
        f"{i['repository_url'].rsplit('/', 1)[-1]}: {i['title']}" for i in r["items"])


def automacao(nome, texto="", melhor=None):
    todas = _dados("automacoes")
    achada = melhor(nome, todas)
    if not achada:
        return f"ERRO: não existe a automação {nome}. Há: {', '.join(todas)}."
    pedir(todas[achada], dados={"origem": "jarvis", "texto": texto[:1000]})
    return f"Automação {achada} disparada."
