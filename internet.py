"""Consultas na internet: clima, notícias, pesquisa e música. Só usa serviços sem cadastro."""
import html, json, os, re, time, webbrowser
import xml.etree.ElementTree as ET
from urllib.parse import quote, quote_plus, unquote, urlencode
from urllib.request import Request, urlopen

AGENTE = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"

TEMPO = {0: "céu limpo", 1: "quase limpo", 2: "parcialmente nublado", 3: "nublado", 45: "neblina", 48: "neblina",
         51: "garoa fraca", 53: "garoa", 55: "garoa forte", 61: "chuva fraca", 63: "chuva", 65: "chuva forte",
         66: "chuva congelante", 67: "chuva congelante", 71: "neve fraca", 73: "neve", 75: "neve forte",
         80: "pancadas de chuva fracas", 81: "pancadas de chuva", 82: "pancadas de chuva fortes",
         95: "trovoadas", 96: "trovoadas com granizo", 99: "trovoadas com granizo"}


def baixar(url, dados=None, limite=10):
    req = Request(url, data=dados, headers={"User-Agent": AGENTE, "Accept-Language": "pt-BR,pt;q=0.9"})
    with urlopen(req, timeout=limite) as r:
        return r.read().decode("utf-8", "replace")


def _sem_tags(t):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", t))).strip()


def clima(cidade):
    g = json.loads(baixar("https://geocoding-api.open-meteo.com/v1/search?" +
                          urlencode({"name": cidade, "count": 1, "language": "pt"})))
    if not g.get("results"):
        return f"ERRO: não encontrei a cidade {cidade}."
    lugar = g["results"][0]
    nome = ", ".join(x for x in (lugar.get("name"), lugar.get("admin1")) if x)
    p = json.loads(baixar("https://api.open-meteo.com/v1/forecast?" + urlencode({
        "latitude": lugar["latitude"], "longitude": lugar["longitude"], "timezone": "auto", "forecast_days": 3,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code"})))
    a, d = p["current"], p["daily"]
    dias = ["hoje", "amanhã", "depois de amanhã"]
    prev = "; ".join(f"{dias[i]}: {TEMPO.get(d['weather_code'][i], 'tempo variado')}, "
                     f"mínima {d['temperature_2m_min'][i]:.0f} e máxima {d['temperature_2m_max'][i]:.0f} graus, "
                     f"{d['precipitation_probability_max'][i] or 0}% de chance de chuva" for i in range(len(dias)))
    return (f"{nome}: agora {a['temperature_2m']:.0f} graus (sensação {a['apparent_temperature']:.0f}), "
            f"{TEMPO.get(a['weather_code'], 'tempo variado')}, umidade {a['relative_humidity_2m']}%, "
            f"vento {a['wind_speed_10m']:.0f} km/h. Previsão: {prev}.")


def noticias(tema=None, quantidade=5):
    if tema and tema.lower().strip() in {"geral", "gerais", "hoje", "principais", "todas", "brasil", "ultimas",
                                         "últimas", "do dia", "mundo"}:
        tema = None  # "geral" vira as manchetes principais, não uma busca pela palavra
    base = "https://news.google.com/rss"
    url = (f"{base}/search?q={quote_plus(tema)}&" if tema else f"{base}?") + "hl=pt-BR&gl=BR&ceid=BR:pt-419"
    itens = ET.fromstring(baixar(url)).findall("./channel/item")[:max(1, min(int(quantidade), 8))]
    if not itens:
        return "Nenhuma notícia encontrada."
    linhas = []
    for i in itens:
        titulo = i.findtext("title") or ""
        fonte = i.findtext("source") or ""
        if fonte and titulo.endswith(" - " + fonte):
            titulo = titulo[: -len(fonte) - 3]
        linhas.append(f"{titulo} ({fonte})" if fonte else titulo)
    return "Manchetes: " + " | ".join(linhas)


def _bing(consulta):
    pag = baixar("https://www.bing.com/search?setlang=pt-br&cc=BR&q=" + quote_plus(consulta))
    res = []
    for bloco in re.findall(r'<li class="b_algo"(.*?)</li>', pag, re.S):
        h = re.search(r"<h2.*?>(.*?)</h2>", bloco, re.S)
        p = re.search(r"<p[^>]*>(.*?)</p>", bloco, re.S)
        if h and p:
            res.append(f"{_sem_tags(h.group(1))}: {_sem_tags(p.group(1)).replace('Leia mais', '').strip()}")
    return res[:4]


def _ddg_lite(consulta):
    pag = baixar("https://lite.duckduckgo.com/lite/?kl=br-pt&q=" + quote_plus(consulta))
    titulos = [_sem_tags(t) for t in re.findall(r"class=['\"]result-link['\"][^>]*>(.*?)</a>", pag, re.S)]
    trechos = [_sem_tags(t) for t in re.findall(r"class=['\"]result-snippet['\"][^>]*>(.*?)</td>", pag, re.S)]
    return [f"{t}: {s}" for t, s in zip(titulos, trechos) if s][:4], pag


MOEDAS = {"dolar": "USD", "dólar": "USD", "euro": "EUR", "libra": "GBP", "iene": "JPY", "peso argentino": "ARS",
          "bitcoin": "BTC", "ethereum": "ETH", "franco": "CHF", "dolar canadense": "CAD", "yuan": "CNY"}


def cotacao(consulta):
    """Cotação em reais pela AwesomeAPI (sem cadastro). None se a pergunta não for de moeda."""
    texto = consulta.lower()
    codigos = []
    for nome, cod in sorted(MOEDAS.items(), key=lambda x: -len(x[0])):
        if nome in texto and cod not in codigos:
            codigos.append(cod)
            texto = texto.replace(nome, "")
    if not codigos:
        return None
    dados = json.loads(baixar("https://economia.awesomeapi.com.br/json/last/" +
                              ",".join(f"{c}-BRL" for c in codigos[:3])))
    partes = []
    for v in dados.values():
        valor = float(v["bid"])
        partes.append(f"{v['name'].split('/')[0]}: R$ {valor:,.2f} ({float(v['pctChange']):+.2f}% hoje)"
                      .replace(",", "X").replace(".", ",").replace("X", "."))
    return "Cotação agora: " + "; ".join(partes) + "."


def pesquisar_web(consulta):
    """Devolve trechos dos primeiros resultados para a IA resumir (DuckDuckGo; reservas: Bing e Wikipédia)."""
    try:
        moeda = cotacao(consulta)
        if moeda:
            return moeda
    except Exception:
        pass
    comuns = {"quando", "onde", "quem", "qual", "quais", "como", "quanto", "porque", "sobre", "hoje", "agora",
              "proximo", "próximo", "ultimo", "último", "para", "esta", "está", "isso", "esse", "essa"}
    chaves = {w for w in re.findall(r"\w{4,}", consulta.lower()) if w not in comuns}

    def relevantes(res):  # pelo menos 2 resultados citam alguma palavra importante da pergunta
        return not chaves or sum(any(k in r.lower() for k in chaves) for r in res) >= 2

    reserva = None
    for buscar in (lambda c: _ddg_lite(c)[0], _bing):  # o Bing, lido por programa, ignora quase toda a pergunta
        try:
            res = buscar(consulta)
        except Exception:
            continue
        if res and relevantes(res):
            return "Resultados: " + " | ".join(res)
        reserva = reserva or res
    if reserva:
        return "Resultados (podem não ser exatos): " + " | ".join(reserva)
    busca = json.loads(baixar("https://pt.wikipedia.org/w/api.php?" + urlencode(
        {"action": "opensearch", "search": consulta, "limit": 1, "format": "json"})))
    if not busca[1]:
        return "ERRO: não achei nada sobre isso."
    resumo = json.loads(baixar("https://pt.wikipedia.org/api/rest_v1/page/summary/" + quote(busca[1][0])))
    return f"Wikipédia, {resumo.get('title')}: {resumo.get('extract', '')[:900]}"


def tocar_musica(nome, onde="spotify"):
    if onde == "youtube":
        pag = baixar("https://www.youtube.com/results?search_query=" + quote_plus(nome))
        achado = re.search(r'"videoId":"([\w-]{11})"', pag)
        if not achado:
            return f"ERRO: não achei {nome} no YouTube."
        webbrowser.open(f"https://www.youtube.com/watch?v={achado.group(1)}")
        return f"Tocando {nome} no YouTube, no navegador."
    # Spotify: acha o link da faixa pela pesquisa e abre direto no aplicativo
    try:
        pag = unquote(html.unescape(_ddg_lite(f"site:open.spotify.com/track {nome}")[1]))
        faixa = re.search(r"open\.spotify\.com(?:/intl-[\w-]+)?/track/([A-Za-z0-9]{22})", pag)
    except Exception:
        faixa = None
    if faixa:
        os.startfile(f"spotify:track:{faixa.group(1)}")
        return f"Abri {nome} no Spotify. Se não começar sozinha, é só dar play."
    os.startfile("spotify:search:" + quote(nome))
    return f"Abri a busca por {nome} no Spotify; o usuário escolhe a faixa."
