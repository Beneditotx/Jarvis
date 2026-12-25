"""Mensagens: lê as notificações do Windows (WhatsApp, Discord, celular...) e envia no WhatsApp.

As notificações vêm do banco do próprio Windows (só leitura, numa cópia temporária).
Para enviar, os números ficam em contatos.json (criptografado), que o usuário preenche em Ajustes > Contatos.
"""
import json, os, re, shutil, sqlite3, tempfile, time, webbrowser, winreg
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import cofre

BANCO = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "Windows" / "Notifications" / "wpndatabase.db"
APPS = [("whatsapp", "WhatsApp"), ("discord", "Discord"), ("yourphone", "Celular"), ("telegram", "Telegram"),
        ("instagram", "Instagram"), ("outlook", "Outlook"), ("firefox", "Firefox"), ("chrome", "Chrome"),
        ("msedge", "Edge"), ("teams", "Teams"), ("steam", "Steam"), ("spotify", "Spotify")]
IGNORAR = ("kaspersky", "armourycrate", "glidex", "nvidia", "docker", "screensketch", "windows.defender",
           "securityandmaintenance", "claude")


def _nome_app(primario):
    p = primario.lower()
    for chave, nome in APPS:
        if chave in p:
            return nome
    return re.sub(r"[_!].*", "", primario.split(".")[-1]) or primario


def _quando(filetime):
    try:
        dt = datetime(1601, 1, 1, tzinfo=timezone.utc).timestamp() + int(filetime) / 1e7
        minutos = int((time.time() - dt) / 60)
    except (TypeError, ValueError):
        return ""
    if minutos < 1:
        return "agora"
    if minutos < 60:
        return f"há {minutos} min"
    if minutos < 1440:
        return f"há {minutos // 60} h"
    return f"há {minutos // 1440} dias"


CODIGO = re.compile(r"c[óo]digo|code|verifica|verification|otp|senha|password|token|autentica|2fa|login|"
                    r"entrar|acesso|access|sign.?in|confirm", re.I)


def _proteger(texto):
    """Não lê em voz alta códigos de verificação/login: troca o número por 'oculto'."""
    if CODIGO.search(texto) and re.search(r"\b\d{4,8}\b|\b\d{3}[- ]\d{3}\b", texto):
        return "um código de verificação (oculto por segurança)"
    return texto


def _textos(payload):
    try:
        raiz = ET.fromstring(payload if isinstance(payload, str) else payload.decode("utf-8", "replace"))
    except ET.ParseError:
        return []
    return [t.text.strip() for t in raiz.iter("text") if t.text and t.text.strip()]


def ler_notificacoes(app=None, quantidade=5):
    if not BANCO.exists():
        return "ERRO: não achei o banco de notificações do Windows."
    pasta = tempfile.mkdtemp(prefix="jarvis_notif_")
    try:
        for sufixo in ("", "-wal", "-shm"):  # copia para não travar o Windows
            origem = Path(str(BANCO) + sufixo)
            if origem.exists():
                shutil.copy2(origem, Path(pasta) / ("wpndatabase.db" + sufixo))
        con = sqlite3.connect(Path(pasta) / "wpndatabase.db")
        linhas = con.execute("select h.PrimaryId, n.Payload, n.ArrivalTime from Notification n "
                             "join NotificationHandler h on h.RecordId = n.HandlerId "
                             "where n.Type = 'toast' order by n.ArrivalTime desc limit 200").fetchall()
        con.close()
    finally:
        shutil.rmtree(pasta, ignore_errors=True)
    filtro = (app or "").lower().strip()
    if filtro in {"todos", "todas", "tudo", "geral", "qualquer", "all", "novas", "mensagens", "notificacoes",
                  "notificações"}:
        filtro = ""
    saida = []
    for primario, payload, chegada in linhas:
        if any(x in primario.lower() for x in IGNORAR):
            continue
        nome = _nome_app(primario)
        textos = _textos(payload)
        if not textos:
            continue
        tudo = " ".join(textos)
        if filtro and filtro not in nome.lower() and filtro not in tudo.lower():
            continue
        saida.append(f"{nome} ({_quando(chegada)}): " + _proteger(" — ".join(textos))[:200])
        if len(saida) >= max(1, min(int(quantidade), 10)):
            break
    if not saida:
        return f"Nenhuma notificação{' de ' + app if app else ''} na central do Windows."
    return "Notificações mais recentes: " + " | ".join(saida)


# ---------- WhatsApp ----------
def _contatos(pasta):
    dados = json.loads(cofre.ler(Path(pasta) / "contatos.json") or "{}")
    return {k: v for k, v in dados.items() if not k.startswith("_") and "00000000" not in str(v)}  # o exemplo não é contato


def _tem_app_whatsapp():
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "whatsapp"))
        return True
    except OSError:
        return False


def achar_contato(pasta, nome, melhor):
    contatos = _contatos(pasta)
    if not contatos:
        return None, None, "ERRO: nenhum contato cadastrado ainda. Diga ao usuário para abrir os Ajustes, aba Contatos, e pôr nome e número com DDD, um por linha."
    achado = melhor(nome, contatos)
    if not achado:
        return None, None, f"ERRO: {nome} não está nos contatos. Contatos: {', '.join(contatos)}."
    numero = re.sub(r"\D", "", contatos[achado])
    return achado, "55" + numero if len(numero) in (10, 11) else numero, None  # só DDD + número: é do Brasil


def enviar_whatsapp(pasta, contato, mensagem, melhor, janela_ativa, tecla):
    """Abre a conversa com o texto pronto e aperta Enter só quando a janela do WhatsApp estiver na frente."""
    nome, numero, erro = achar_contato(pasta, contato, melhor)
    if erro:
        return erro
    if _tem_app_whatsapp():
        os.startfile(f"whatsapp://send?phone={numero}&text={quote(mensagem)}")
        espera = 25
    else:
        webbrowser.open(f"https://web.whatsapp.com/send?phone={numero}&text={quote(mensagem)}")
        espera = 45
    fim = time.time() + espera
    while time.time() < fim:
        if "whatsapp" in janela_ativa()[0].lower():
            time.sleep(8)  # a conversa termina de carregar e o texto entra na caixa
            if "whatsapp" not in janela_ativa()[0].lower():
                break
            tecla(0x0D)
            return f"Apertei Enter na conversa com {nome} no WhatsApp; a mensagem deve ter saído (vale conferir)."
        time.sleep(0.5)
    return (f"ERRO: abri a conversa com {nome} com o texto pronto, mas não confirmei o envio. "
            f"Peça para o usuário conferir e apertar Enter.")
