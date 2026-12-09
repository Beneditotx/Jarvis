"""HUD do Jarvis: painel futurista sempre por cima, que não captura cliques (estilo OSD).

Núcleo de energia animado (cor e ritmo mudam com o estado), medidores circulares de CPU/GPU/RAM,
disco, rede, ventoinhas, bateria, hora. Desenhado com Pillow (bordas suaves e brilho) e mostrado com Tk.
Atalho padrão: Ctrl+Shift+H mostra/esconde. Também por voz: "mostra/esconde o HUD".
Aparece por cima de jogos em janela ou "tela cheia sem bordas"; em tela cheia exclusiva, o Windows não deixa.
"""
import ctypes, ctypes.wintypes as w, math, queue, threading, time

from PIL import Image, ImageDraw, ImageFilter, ImageFont

CHAVE = (1, 2, 3)  # cor que vira transparente na janela
FUNDO = (4, 12, 18)
CIANO, CLARO, ESCURO = (0, 216, 255), (160, 240, 255), (14, 52, 68)
AMBAR, VERMELHO, CINZA, BRANCO = (255, 176, 32), (255, 70, 70), (90, 112, 124), (225, 245, 255)
ESTADOS = {  # texto, cor, giro do anel (graus/s), pulso do núcleo
    "pronto": ("ONLINE", CIANO, 25, 0.05), "ouvindo": ("OUVINDO", CLARO, 70, 0.18),
    "pensando": ("PROCESSANDO", AMBAR, 160, 0.08), "falando": ("FALANDO", CIANO, 70, 0.15),
    "jogo": ("MODO JOGO · STANDBY", CINZA, 0, 0.0), "carregando": ("INICIALIZANDO", AMBAR, 220, 0.1),
    "iniciando": ("INICIALIZANDO", AMBAR, 220, 0.1)}
MODS = {"ctrl": 0x2, "shift": 0x4, "alt": 0x1, "win": 0x8}


def _taxa(b):
    return f"{b / 1048576:.1f} MB/s" if b >= 1048576 else f"{b / 1024:.0f} KB/s"


def _cor(v, atencao, alto):
    return CINZA if v is None else VERMELHO if v >= alto else AMBAR if v >= atencao else CIANO


def _fonte(arquivo, tam):
    try:
        return ImageFont.truetype(arquivo, tam)
    except OSError:
        return ImageFont.load_default()


class Pintor:
    """Desenha um quadro do HUD como imagem (sem janela: dá para testar salvando em PNG)."""
    BASE_W, BASE_H = 400, 336

    def __init__(self, escala=1.0):
        self.k = escala
        self.W, self.H = round(self.BASE_W * escala), round(self.BASE_H * escala)
        f = lambda arq, t: _fonte(arq, round(t * escala))
        self.f_titulo, self.f_estado = f("bahnschrift.ttf", 20), f("bahnschrift.ttf", 13)
        self.f_hora, self.f_num = f("bahnschrift.ttf", 19), f("bahnschrift.ttf", 18)
        self.f_peq, self.f_linha = f("bahnschrift.ttf", 12), f("seguisb.ttf", 12)

    def _s(self, *v):
        return [round(x * self.k) for x in v]

    def quadro(self, d, estado, t):
        s, k = self._s, self.k
        W, H = self.W, self.H
        txt_estado, cor_estado, giro, pulso = ESTADOS.get(estado, (estado.upper(), CIANO, 25, 0.05))
        base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        brilho = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        nitido = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        db, dg, dn = ImageDraw.Draw(base), ImageDraw.Draw(brilho), ImageDraw.Draw(nitido)

        def ambos(fn):  # desenha no brilho (vai ser desfocado) e por cima, nítido
            fn(dg)
            fn(dn)

        # painel com linhas de varredura discretas
        db.rounded_rectangle(s(2, 2, 398, 334), radius=s(16)[0], fill=FUNDO + (235,), outline=ESCURO + (255,),
                             width=max(1, s(1)[0]))
        for y in range(s(6)[0], H - s(6)[0], max(2, s(3)[0])):
            # cor opaca já misturada: o ImageDraw troca o pixel (não mistura), e alpha baixo virava buraco na janela
            db.line([(s(8)[0], y), (W - s(8)[0], y)], fill=(6, 17, 25, 255))
        # cantos em colchete
        for x0, y0, sx, sy in ((8, 8, 1, 1), (392, 8, -1, 1), (8, 328, 1, -1), (392, 328, -1, -1)):
            ambos(lambda dd: dd.line(s(x0, y0 + 22 * sy, x0, y0, x0 + 22 * sx, y0), fill=CIANO, width=max(1, s(2)[0])))

        # ---------- núcleo de energia ----------
        cx, cy = 62, 64
        ang = (t * giro) % 360
        resp = 1 + pulso * math.sin(t * (6 if estado in ("ouvindo", "falando") else 2))
        caixa = lambda r: s(cx - r, cy - r, cx + r, cy + r)
        db.ellipse(caixa(42), outline=ESCURO + (255,), width=s(2)[0])
        for i in range(10):
            a0 = ang + i * 36
            ambos(lambda dd: dd.arc(caixa(36), a0, a0 + 22, fill=cor_estado, width=s(5)[0]))
        for i in range(3):
            a0 = -ang * 1.5 + i * 120
            ambos(lambda dd: dd.arc(caixa(27), a0, a0 + 70, fill=CLARO if estado != "jogo" else CINZA,
                                    width=s(2)[0]))
        r = 15 * resp
        dg.ellipse(caixa(r + 5), fill=cor_estado)
        dn.ellipse(caixa(r), fill=cor_estado, outline=BRANCO if estado != "jogo" else CINZA, width=s(1)[0])
        dn.ellipse(caixa(r * 0.45), fill=BRANCO if estado != "jogo" else CINZA)

        # ---------- título, estado e hora ----------
        dg.text(s(118, 30), "J.A.R.V.I.S.", font=self.f_titulo, fill=CIANO)
        dn.text(s(118, 30), "J.A.R.V.I.S.", font=self.f_titulo, fill=CLARO)
        dn.ellipse(s(119, 61, 126, 68), fill=cor_estado)
        dn.text(s(132, 58), txt_estado, font=self.f_estado, fill=cor_estado)
        dn.text(s(118, 78), d.get("cerebro", "ASSISTENTE PESSOAL · SISTEMA LOCAL"), font=self.f_peq, fill=CINZA)
        dn.text(s(388, 30), time.strftime("%H:%M:%S"), font=self.f_hora, fill=BRANCO, anchor="ra")
        dn.text(s(388, 56), time.strftime("%d/%m/%Y"), font=self.f_peq, fill=CINZA, anchor="ra")
        db.line(s(16, 110, 384, 110), fill=ESCURO + (255,), width=max(1, s(1)[0]))
        for x in (16, 200, 384):
            dn.line(s(x - 6, 110, x + 6, 110), fill=CIANO, width=max(1, s(2)[0]))

        # ---------- medidores ----------
        def medidor(x, nome, pct, centro, legenda, cor):
            gc, gr = (x, 172), 44
            g = s(gc[0] - gr, gc[1] - gr, gc[0] + gr, gc[1] + gr)
            db.arc(g, 135, 405, fill=ESCURO + (255,), width=s(6)[0])
            db.arc(s(gc[0] - 35, gc[1] - 35, gc[0] + 35, gc[1] + 35), 135, 405, fill=(14, 40, 52, 255),
                   width=max(1, s(1)[0]))
            if pct is not None:
                fim = 135 + 270 * max(0.0, min(pct, 100)) / 100
                ambos(lambda dd: dd.arc(g, 135, fim, fill=cor, width=s(6)[0]))
            dn.text(s(*gc), centro, font=self.f_num, fill=BRANCO if pct is not None else CINZA, anchor="mm")
            dn.text(s(gc[0], gc[1] + 18), nome, font=self.f_peq, fill=cor if pct is not None else CINZA, anchor="mm")
            dn.text(s(gc[0], gc[1] + 56), legenda, font=self.f_peq, fill=CINZA, anchor="mm")

        cpu = d.get("cpu") or 0
        leg = " · ".join(x for x in (f"{d['mhz'] / 1000:.1f} GHz" if d.get("mhz") else "",
                                     f"{d['cpu_temp']:.0f}°C" if d.get("cpu_temp") is not None else "",
                                     f"{d['cpu_watts']:.0f} W" if d.get("cpu_watts") else "") if x)
        medidor(72, "CPU", cpu, f"{cpu:.0f}%", leg, _cor(max(cpu, d.get("cpu_temp") or 0), 70, 90))
        g = d.get("gpu")
        if g:
            medidor(200, "GPU", g["uso"], f"{g['uso']:.0f}%", f"{g['temp']:.0f}°C · {g['vram']:.1f}/{g['vram_total']:.0f} GB",
                    _cor(max(g["uso"], g["temp"]), 75, 87))
        else:
            tl = d.get("gpu_temp_lhm")
            medidor(200, "GPU", None, "OFF", f"{tl:.0f}°C" if tl is not None else "NVIDIA desligada", CINZA)
        medidor(328, "RAM", d.get("ram_pct"), f"{d.get('ram_pct', 0):.0f}%",
                f"{d.get('ram', 0):.1f} / {d.get('ram_total', 0):.1f} GB", _cor(d.get("ram_pct"), 80, 92))

        # ---------- linhas de baixo ----------
        linhas = [("DISCO", f"L {_taxa(d.get('disco_l', 0))}   E {_taxa(d.get('disco_e', 0))}"
                   + (f"   {d['disco_temp']:.0f}°C" if d.get("disco_temp") is not None else ""), BRANCO),
                  ("REDE", f"↓ {_taxa(d.get('rede_d', 0))}   ↑ {_taxa(d.get('rede_u', 0))}", BRANCO)]
        if d.get("fans"):
            linhas.append(("FANS", "   ".join(f"{f:.0f} rpm" for f in d["fans"][:3]), BRANCO))
        elif not d.get("lhm"):
            linhas.append(("SENSOR", "abra o LibreHardwareMonitor para temperaturas", CINZA))
        if d.get("bateria"):
            pct, tomada = d["bateria"]
            linhas.append(("BATERIA", f"{pct:.0f}%" + ("   na tomada" if tomada else ""),
                           BRANCO if tomada or pct > 30 else VERMELHO))
        for i, (rot, val, cor) in enumerate(linhas[:4]):
            y = 250 + i * 20
            dn.rectangle(s(18, y + 3, 21, y + 13), fill=CIANO)
            dn.text(s(28, y), rot, font=self.f_peq, fill=CIANO)
            dn.text(s(92, y - 1), val, font=self.f_linha, fill=cor)

        # brilho: desfoca numa imagem menor (mais barato) e junta tudo
        pequeno = brilho.resize((W // 2, H // 2)).filter(ImageFilter.GaussianBlur(max(2, 3 * k)))
        final = Image.alpha_composite(base, pequeno.resize((W, H)))
        final = Image.alpha_composite(final, nitido)
        fundo = Image.new("RGB", (W, H), CHAVE)
        mascara = base.getchannel("A").point(lambda a: 255 if a > 128 else 0)  # cantos: sem franja
        fundo.paste(final.convert("RGB"), mask=mascara)
        return fundo


class HUD:
    def __init__(self, cfg, sensores):
        self.sens = sensores
        self.visivel = cfg.get("hud", True)
        self.posicao = cfg.get("hud_posicao", "superior_esquerdo")
        self.atalho = cfg.get("hud_atalho", "ctrl+shift+h")
        self.estado = "iniciando"
        self.cerebro = "ASSISTENTE PESSOAL · SISTEMA LOCAL"
        self.escala = cfg.get("hud_escala", 1.0)
        self.dados = {}
        self.pedidos = queue.Queue()
        threading.Thread(target=self._ler, daemon=True, name="hud-dados").start()
        threading.Thread(target=self._rodar, daemon=True, name="hud").start()
        threading.Thread(target=self._ouvir_atalho, daemon=True, name="hud-atalho").start()

    # chamados de qualquer thread
    def mostrar(self):
        self.pedidos.put(True)

    def esconder(self):
        self.pedidos.put(False)

    def alternar(self):
        self.pedidos.put(None)

    def _ler(self):  # sensores fora da thread da janela, para a animação não engasgar
        while True:
            try:
                self.dados = self.sens.leitura()
            except Exception as e:
                print("   HUD: erro lendo sensores:", e)
            time.sleep(1)

    # ---------- atalho global ----------
    def _ouvir_atalho(self):
        partes = self.atalho.lower().replace(" ", "").split("+")
        mods = sum(MODS.get(p, 0) for p in partes[:-1]) | 0x4000  # MOD_NOREPEAT
        tecla = partes[-1].upper()
        vk = ord(tecla) if len(tecla) == 1 else {"F" + str(i): 0x6F + i for i in range(1, 13)}.get(tecla)
        user32 = ctypes.windll.user32
        # ao reiniciar, o Jarvis antigo ainda segura o atalho por alguns segundos: tenta por até 15 s
        for _ in range(15):
            if vk and user32.RegisterHotKey(None, 1, mods, vk):
                break
            time.sleep(1)
        else:
            print(f"   HUD: não consegui registrar o atalho {self.atalho} (talvez outro programa use).")
            return
        msg = w.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312:  # WM_HOTKEY
                self.alternar()

    # ---------- janela (tudo de Tk fica nesta thread) ----------
    def _rodar(self):
        import tkinter as tk
        from PIL import ImageTk
        try:
            escala = ctypes.windll.user32.GetDpiForSystem() / 96
        except Exception:
            escala = 1.0
        pintor = Pintor(escala * self.escala)
        chave = "#%02x%02x%02x" % CHAVE
        raiz = tk.Tk()
        raiz.title("Jarvis HUD")
        raiz.overrideredirect(True)
        raiz.attributes("-topmost", True)
        raiz.configure(bg=chave)
        raiz.attributes("-transparentcolor", chave)
        tela = tk.Label(raiz, bg=chave, bd=0)
        tela.pack()
        inicio = time.time()

        def atravessar_cliques():
            hwnd = ctypes.windll.user32.GetParent(raiz.winfo_id())
            estilo = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
            # LAYERED | TRANSPARENT (cliques passam) | TOOLWINDOW (fora da barra) | NOACTIVATE
            ctypes.windll.user32.SetWindowLongW(hwnd, -20, estilo | 0x80000 | 0x20 | 0x80 | 0x08000000)

        def posicionar():
            lw, lh = raiz.winfo_screenwidth(), raiz.winfo_screenheight()
            x = 12 if "esquerdo" in self.posicao else lw - pintor.W - 12
            y = 12 if "superior" in self.posicao else lh - pintor.H - 60
            raiz.geometry(f"{pintor.W}x{pintor.H}+{x}+{y}")

        def desenhar():
            espera = 1000 if self.estado == "jogo" else 150  # no modo jogo: 1 quadro/s, quase sem CPU
            if self.visivel:
                try:
                    foto = ImageTk.PhotoImage(pintor.quadro(dict(self.dados, cerebro=self.cerebro), self.estado,
                                                              time.time() - inicio))
                    tela.configure(image=foto)
                    tela.imagem = foto  # sem esta referência o Tk apaga a imagem
                except Exception as e:
                    print("   HUD: erro ao desenhar:", e)
                    espera = 2000
            raiz.after(espera, desenhar)

        def ver_pedidos():
            while not self.pedidos.empty():
                p = self.pedidos.get_nowait()
                self.visivel = (not self.visivel) if p is None else p
                if self.visivel:
                    raiz.deiconify()
                    raiz.attributes("-topmost", True)
                    atravessar_cliques()
                else:
                    raiz.withdraw()
            raiz.after(150, ver_pedidos)

        posicionar()
        raiz.update_idletasks()
        atravessar_cliques()
        if not self.visivel:
            raiz.withdraw()
        desenhar()
        ver_pedidos()
        raiz.mainloop()
