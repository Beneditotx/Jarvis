"""Manda uma tarefa para outra IA de linha de comando e avisa quando ela termina: o Claude Code (`claude -p`),
o ChatGPT (Codex CLI, `codex exec`) e o Gemini (Antigravity CLI, `agy -p`).

Cada uma usa o login do próprio programa (a assinatura do usuário), nunca uma chave de API: as variáveis de chave
são tiradas do ambiente, senão a tarefa seria cobrada por token. Uma tarefa por IA de cada vez, só em pastas
liberadas e com tempo máximo. O Claude só lê, edita e pesquisa (sem rodar comandos); o Codex fica na sandbox
"workspace-write" (escreve só na pasta da tarefa).
"""
import json, os, shutil, subprocess, tempfile, threading, time
from pathlib import Path

LIMITE_S = 30 * 60
# sem Bash: o Claude chamado pela voz lê, escreve e pesquisa, mas não executa nada no PC
FERRAMENTAS = ["Read", "Edit", "Write", "Glob", "Grep", "WebSearch", "WebFetch", "TodoWrite"]
PROIBIDAS = [Path(r"C:\Jarvis"), Path(os.environ.get("SystemRoot", r"C:\Windows")),
             Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
             Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))]
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
INSTRUCAO = ("Você foi chamado pelo Jarvis, o assistente de voz do usuário, para fazer esta tarefa sozinho, sem poder "
             "perguntar nada. Trabalhe só dentro da pasta atual e salve nela o que criar (arquivos, imagens). No fim, "
             "responda com um resumo de duas ou três frases curtas, em português, do que fez e onde ficou: ele será "
             "lido em voz alta.\n\nTarefa: ")
LOCAL = Path(os.environ.get("LOCALAPPDATA", ""))
MOTORES = {
    "claude": {"nome": "Claude", "exe": "claude", "reserva": Path.home() / ".local" / "bin" / "claude.exe",
               "chaves": ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"), "login": "rode claude no terminal e faça /login"},
    "chatgpt": {"nome": "ChatGPT", "exe": "codex", "reserva": Path(os.environ.get("APPDATA", "")) / "npm" / "codex.cmd",
                "chaves": ("OPENAI_API_KEY", "CODEX_API_KEY"),
                "login": "rode codex login no terminal e entre com a conta do ChatGPT"},
    "gemini": {"nome": "Gemini", "exe": "agy",  # o winget instala aqui e só põe no PATH de terminais novos
               "reserva": LOCAL / "Microsoft" / "WinGet" / "Packages" / "Google.AntigravityCLI_Microsoft.Winget.Source_8wekyb3d8bbwe" / "agy.exe",
               "chaves": ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GENAI_USE_VERTEXAI"),
               "login": "rode agy login no terminal e entre com a conta do Google"},
}


def _exe(ia="claude"):
    m = MOTORES[ia]
    return shutil.which(m["exe"]) or str(m["reserva"])


def instalado(ia):
    return Path(_exe(ia)).is_file()


def _ambiente(ia="claude"):
    env = dict(os.environ)
    for k in MOTORES[ia]["chaves"]:  # com elas a IA cobraria pela API em vez de usar o plano
        env.pop(k, None)
    return env


def conectado(ia="claude"):
    """True só se a IA entrou pela conta (plano), não por chave de API."""
    if not instalado(ia):
        return False
    try:
        if ia == "claude":
            r = subprocess.run([_exe(ia), "auth", "status"], capture_output=True, text=True, encoding="utf-8",
                               timeout=60, env=_ambiente(ia), creationflags=SEM_JANELA)
            st = json.loads(r.stdout)
            return bool(st.get("loggedIn")) and st.get("authMethod") == "claude.ai"
        if ia == "chatgpt":
            r = subprocess.run([_exe(ia), "login", "status"], capture_output=True, text=True, encoding="utf-8",
                               timeout=60, env=_ambiente(ia), creationflags=SEM_JANELA)
            return r.returncode == 0 and "chatgpt" in (r.stdout + r.stderr).lower()
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return True  # shortcut: o agy não tem um "status" documentado; sem login, a própria tarefa falha e avisa


def permitida(pasta):
    p = Path(pasta).resolve()
    return p.is_dir() and not any(p == x.resolve() or x.resolve() in p.parents for x in PROIBIDAS)


def _matar(proc):
    import psutil
    try:
        for f in psutil.Process(proc.pid).children(recursive=True):
            f.kill()
    except psutil.Error:
        pass
    proc.kill()


def _comando(ia, pedido, resposta):
    """(linha de comando, texto para o stdin). O pedido vai pelo stdin sempre que dá: as opções com vários valores
    engoliriam o texto, e um .cmd (o codex do npm) passa pelo cmd.exe, que estragaria aspas e acentos."""
    if ia == "claude":
        return [_exe(ia), "-p", "--output-format", "json", "--permission-mode", "acceptEdits",
                "--no-session-persistence", "--allowedTools", *FERRAMENTAS], pedido
    if ia == "chatgpt":
        return [_exe(ia), "exec", "--skip-git-repo-check", "--sandbox", "workspace-write", "--color", "never",
                "--output-last-message", resposta, "-"], pedido
    # agy: o pedido vai na linha (é um .exe, sem cmd.exe no meio); --sandbox limita o terminal dele
    return [_exe(ia), "-p", pedido, "--mode", "accept-edits", "--sandbox", "--print-timeout", "0s"], None


class Tarefa:
    def __init__(self, ia="claude"):
        self.ia, self.proc, self.descricao, self.cancelada = ia, None, "", False

    def ocupada(self):
        return self.proc is not None and self.proc.poll() is None

    def iniciar(self, tarefa, pasta, ao_terminar):
        """Roda em segundo plano; ao_terminar(texto) recebe o resumo da IA ou o motivo da falha."""
        nome = MOTORES[self.ia]["nome"]
        resposta = os.path.join(tempfile.gettempdir(), f"jarvis_{self.ia}_{os.getpid()}.txt")
        cmd, entrada = _comando(self.ia, INSTRUCAO + tarefa, resposta)
        self.cancelada, self.descricao = False, tarefa
        self.proc = subprocess.Popen(cmd, cwd=pasta, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                     env=_ambiente(self.ia), creationflags=SEM_JANELA)
        proc, t0 = self.proc, time.time()

        def esperar():
            try:
                saida, erro = proc.communicate(entrada, timeout=LIMITE_S)
            except subprocess.TimeoutExpired:
                _matar(proc)
                return ao_terminar(f"A tarefa do {nome} passou de {LIMITE_S // 60} minutos e eu cancelei.")
            if self.cancelada:
                return
            texto, falhou = self._resultado(saida, erro, proc.returncode, resposta)
            if falhou:
                limite = "limit" in texto.lower()  # acabou o limite de uso do plano
                return ao_terminar(f"O limite de uso do seu plano do {nome} acabou; tente mais tarde." if limite
                                   else f"O {nome} não conseguiu terminar: {texto[-300:]}")
            minutos = max(1, round((time.time() - t0) / 60))
            ao_terminar(f"O {nome} terminou a tarefa em {minutos} min. {texto}")
        threading.Thread(target=esperar, daemon=True).start()

    def _resultado(self, saida, erro, codigo, resposta):
        """(texto, falhou)."""
        if self.ia == "claude":
            try:
                r = json.loads(saida)
            except ValueError:
                return (erro or saida or "sem resposta").strip(), True
            return str(r.get("result") or "").strip(), bool(r.get("is_error"))
        if self.ia == "chatgpt":
            try:
                texto = Path(resposta).read_text(encoding="utf-8").strip()
                os.remove(resposta)
            except OSError:
                texto = ""
            return (texto, False) if codigo == 0 and texto else ((erro or saida or "sem resposta").strip(), True)
        texto = (saida or "").strip()
        if "Authentication required" in texto + (erro or ""):  # sem login o agy espera um código que nunca vem
            return f"falta entrar na conta: {MOTORES['gemini']['login']}", True
        return (texto, False) if codigo == 0 and texto else ((erro or texto or "sem resposta").strip(), True)

    def cancelar(self):
        if not self.ocupada():
            return False
        self.cancelada = True
        _matar(self.proc)
        return True
