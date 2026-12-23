"""Cérebro online (Claude, API da Anthropic). Sem internet, sem crédito ou sem chave, usa o Ollama local."""
import base64, re, threading, time
from pathlib import Path

import anthropic

from cerebro import Cerebro, limpar
from ferramentas import ESQUEMAS

CHAVE = Path(__file__).resolve().parent / "chave_anthropic.txt"
# mesmas ferramentas do Ollama, no formato da Anthropic
FERRAMENTAS = [{"name": e["function"]["name"], "description": e["function"]["description"],
                "input_schema": e["function"]["parameters"]} for e in ESQUEMAS]


class CerebroClaude(Cerebro):
    """Mesma interface do Cerebro (Ollama), que fica de reserva e só carrega se for preciso."""

    def __init__(self, cfg, ferramentas):
        super().__init__(cfg, ferramentas)
        self.modelo = cfg["cerebro_online"]
        # utf-8-sig: o PowerShell grava com BOM, que sozinho passaria por chave
        chave = CHAVE.read_text(encoding="utf-8-sig").strip() if CHAVE.exists() else ""
        self.claude = None
        if not chave:  # a chave só vem do arquivo: sem ele o SDK nem é criado (iria atrás do ambiente)
            print(f"   Claude sem chave: {CHAVE.name} está faltando ou vazio; usando só a IA local.")
        else:
            try:
                # nada do ambiente muda o pedido: base_url fixo (ANTHROPIC_BASE_URL) e trust_env=False (proxies, só
                # neste cliente). Com api_key explícita o SDK já ignora o ANTHROPIC_AUTH_TOKEN
                self.claude = anthropic.Anthropic(api_key=chave, base_url="https://api.anthropic.com",
                                                  http_client=anthropic.DefaultHttpxClient(trust_env=False),
                                                  timeout=20, max_retries=1)
                # o SDK sempre soma ANTHROPIC_CUSTOM_HEADERS e não há opção para desligar
                self.claude._custom_headers = {}
            except Exception as e:
                print(f"   Claude não iniciou ({type(e).__name__}); usando só a IA local.")
        self.hist, self.offline_ate, self.usando_local = [], 0.0, self.claude is None

    def aquecer(self):
        if self.claude is not None:
            try:
                self.claude.models.retrieve(self.modelo)  # gratuito: só confere a chave e o modelo
                self.usando_local = False
                print(f"   Cérebro: {self.modelo} (online). IA local fica de reserva.")
                # o Ollama mantém o modelo de uma sessão no Modo Local (keep_alive=-1): ~4 GB de placa à toa
                threading.Thread(target=self.descarregar, daemon=True).start()
                return
            except Exception as e:  # sem credencial a biblioteca levanta TypeError, não APIError
                print(f"   Claude indisponível ({type(e).__name__}: {getattr(e, 'message', e)}); usando a IA local.")
        self.usando_local = True
        super().aquecer()

    def descarregar(self):
        try:
            super().descarregar()
        except Exception:
            pass  # IA local nem estava carregada

    def responder(self, fala, cancelar, falar):
        if not self.usando_local and time.time() > self.offline_ate:
            if self._responder_claude(fala, cancelar, falar):
                return
            self.offline_ate = time.time() + 60  # falhou: 1 min na IA local antes de tentar o Claude de novo
        super().responder(fala, cancelar, falar)

    def _aparar_hist(self):
        # mantém as últimas 6 falas do usuário (só as de texto, para não separar ferramenta e resultado)
        pos = [i for i, m in enumerate(self.hist) if m["role"] == "user" and isinstance(m["content"], str)]
        if len(pos) > 6:
            self.hist = self.hist[pos[-6]:]
        for m in self.hist:
            # o raciocínio só vale dentro do pedido em que nasceu; depois de cortar o histórico a API o recusa
            # ("bound to a different conversation") e o Jarvis caía para a IA local
            if m["role"] == "assistant" and isinstance(m["content"], list):
                m["content"] = [b for b in m["content"]
                                if getattr(b, "type", None) not in ("thinking", "redacted_thinking")] or "Certo."
            # prints antigos saem do histórico: cada um custaria ~1500 tokens por pedido
            if m["role"] == "user" and isinstance(m["content"], list):
                for b in m["content"]:
                    if b.get("type") == "tool_result" and isinstance(b.get("content"), list):
                        b["content"] = "[print da tela já analisado]"

    def _responder_claude(self, fala, cancelar, falar):
        """True se resolveu; False se o Claude falhou antes de falar qualquer coisa (aí a IA local assume)."""
        falou = []

        def dizer(f):
            falou.append(f)
            falar(f)

        with self.trava:
            if cancelar.is_set():
                return True
            pend = self.fer.resolver_pendente(fala)
            if pend is not None:
                pend = pend.replace("ERRO", "Não deu certo", 1)
                self.hist += [{"role": "user", "content": fala}, {"role": "assistant", "content": pend}]
                dizer(pend)
                return True
            self.fer.novo_pedido()
            self._aparar_hist()  # pedidos que terminaram por confirmação, recusa ou cancelamento não passaram por ele
            sistema = self._sistema()  # o mesmo texto no pedido inteiro (memorizar no meio não o troca)
            inicio = len(self.hist)
            self.hist.append({"role": "user", "content": self._com_hora(fala)})
            try:
                for _ in range(5):
                    msg = self._gerar_claude(cancelar, dizer, sistema)
                    if msg is None:  # cancelado no meio
                        return True
                    self.hist.append({"role": "assistant", "content": msg.content})
                    if msg.stop_reason == "refusal":
                        dizer("Isso eu não posso fazer, senhor.")
                        return True
                    usos = [b for b in msg.content if b.type == "tool_use"]
                    if not usos:
                        self._aparar_hist()
                        return True
                    resultados, pergunta = [], None
                    for b in usos:
                        if cancelar.is_set() or pergunta:
                            r = "Não executado."
                        else:
                            # ferramenta demorando (pesquisa, clima, tela): avisa em vez de ficar em silêncio
                            aviso = threading.Timer(1.5, lambda: falou or dizer(f"Um momento, {self.cfg['como_te_chamar']}."))
                            aviso.start()
                            try:
                                r = self.fer.executar(b.name, dict(b.input))
                            finally:
                                aviso.cancel()
                            print(f"   [{b.name} {dict(b.input)}] {r}")
                        if r.startswith(("CONFIRMAR: ", "DIZER: ")):  # DIZER: texto fixo, falado sem a IA resumir
                            pergunta = r.split(": ", 1)[1]
                        img, self.fer.imagem = self.fer.imagem, None
                        if img:  # ver_tela: o print vai junto, como imagem
                            r = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                              "data": base64.b64encode(img).decode()}},
                                 {"type": "text", "text": r}]
                        resultados.append({"type": "tool_result", "tool_use_id": b.id, "content": r})
                    self.hist.append({"role": "user", "content": resultados})  # resultados sempre voltam juntos
                    if cancelar.is_set():
                        return True
                    if pergunta:
                        self.hist.append({"role": "assistant", "content": pergunta})
                        for frase in re.split(r"(?<=[.!?])\s+", pergunta):  # frase a frase: a primeira já começa a tocar
                            dizer(frase)
                        return True
                dizer("Me enrolei nessa tarefa. Pode pedir de outro jeito?")
                return True
            except anthropic.APIError as e:
                del self.hist[inicio:]  # não deixa um turno pela metade no histórico
                print(f"   Claude falhou ({type(e).__name__}: {getattr(e, 'message', e)}); usando a IA local.")
                return bool(falou)

    def _gerar_claude(self, cancelar, dizer, sistema):
        buf = ""
        # shortcut: sem eager_input_streaming; as entradas das ferramentas são poucas palavras, chegam de uma vez
        with self.claude.messages.stream(
                model=self.modelo, max_tokens=2048, tools=FERRAMENTAS, messages=self.hist,
                system=[{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
                output_config={"effort": "low"}) as fluxo:  # low: respostas rápidas e curtas
            for t in fluxo.text_stream:
                if cancelar.is_set():
                    return None
                buf += t
                # fala cada frase assim que ela fica pronta
                while (x := re.search(r"[.!?…]+\s+|\n+", buf)):
                    frase, buf = buf[:x.end()], buf[x.end():]
                    if limpar(frase):
                        dizer(limpar(frase))
            msg = fluxo.get_final_message()
        if limpar(buf) and not any(b.type == "tool_use" for b in msg.content) and not cancelar.is_set():
            dizer(limpar(buf))
        return msg
