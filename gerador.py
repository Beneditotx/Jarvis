"""Cria imagens e vídeos no próprio PC com os modelos SANA da NVIDIA (pasta modelos/sana).

Roda num processo separado (`python -c "import gerador; gerador.principal()"`), que só existe enquanto trabalha: fecha sozinho depois de
OCIOSO_S sem pedidos e o modo jogo o mata na hora. Assim o jarvis.py nunca importa o torch e, parado, o gerador
ocupa 0 de RAM e de VRAM. Conversa por linhas JSON: pedido no stdin, resposta no stdout.

modelos/sana/imagem = Sana Sprint 1.6B (1024 px em 2 passos) + o leitor de texto Gemma 2 (5 GB), que o vídeo
também usa; modelos/sana/video = SANA-Video 2B 480p sem leitor de texto, convertido para bf16 (preparar_video).
"""
import json, os, subprocess, sys, threading, time
from pathlib import Path

PASTA = Path(__file__).resolve().parent
MODELOS = PASTA / "modelos" / "sana"
OCIOSO_S = 120  # parado mais que isso, o processo sai e devolve a memória
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# largura x altura (só na GPU: no processador, 768 px levou 25 min e 512 px passou de 15 min)
TAMANHOS = {"imagem": {"quadrada": (1024, 1024), "paisagem": (1344, 768), "retrato": (768, 1344)},
            "video": {"paisagem": (832, 480), "retrato": (480, 832)}}


def instalado(tipo):
    return (MODELOS / tipo / "model_index.json").exists() and (MODELOS / "imagem" / "text_encoder").is_dir()


class Gerador:
    """Lado do Jarvis: abre o processo quando precisa e espera a resposta (chame numa thread)."""

    def __init__(self):
        self.proc, self.trava, self.cancelado = None, threading.Lock(), False

    def pedir(self, pedido):
        with self.trava:  # um pedido por vez; o segundo espera na fila
            self.cancelado = False
            if not self.proc or self.proc.poll() is not None:
                log = open(PASTA / "gerador.log", "a", encoding="utf-8")
                self.proc = subprocess.Popen([sys.executable, "-c", "import gerador; gerador.principal()"], stdin=subprocess.PIPE,
                                             stdout=subprocess.PIPE, stderr=log, text=True, encoding="utf-8",
                                             cwd=PASTA, creationflags=SEM_JANELA)
                log.close()  # o filho ficou com a própria cópia
            proc = self.proc
            try:
                proc.stdin.write(json.dumps(pedido) + "\n")  # ASCII: o filho pode ler/escrever em cp1252
                proc.stdin.flush()
                linha = proc.stdout.readline()
            except (OSError, ValueError):
                linha = ""
            if self.cancelado:
                return {"cancelado": True}
            if not linha:
                return {"erro": "o gerador fechou sem responder (detalhes em gerador.log)"}
            return json.loads(linha)

    def encerrar(self):
        """Modo jogo: mata o processo no meio do que estiver fazendo (RAM e VRAM voltam na hora)."""
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            self.cancelado = True
            import psutil  # o python.exe do venv é um lançador: o Python de verdade é um processo filho dele
            try:
                filhos = psutil.Process(p.pid).children(recursive=True)
            except psutil.Error:
                filhos = []
            for f in filhos:
                try:
                    f.kill()
                except psutil.Error:
                    pass
            p.kill()


# ======================= daqui para baixo só roda no processo do gerador =======================
class Motor:
    def __init__(self):
        import torch
        self.torch, self.tipo, self.pipe, self.disp = torch, None, None, None
        if self._gpu():  # passou disso, erro na hora: sem a trava o Windows usa a RAM como VRAM e fica 25x mais lento
            torch.cuda.set_per_process_memory_fraction(0.93)

    def _gpu(self):
        try:
            return self.torch.cuda.is_available()
        except Exception:
            return False

    def _soltar(self):
        self.pipe, self.tipo, self.disp = None, None, None
        self._limpar()

    def _limpar(self):
        import gc
        gc.collect()
        if self._gpu():
            self.torch.cuda.empty_cache()

    def _classe(self, tipo):
        from diffusers import SanaSprintPipeline, SanaVideoPipeline
        return SanaSprintPipeline if tipo == "imagem" else SanaVideoPipeline

    def _ler_texto(self, tipo, prompt, disp, cfg):
        """Passa o pedido pelo leitor de texto e o descarta em seguida: ele e o desenhista nunca ocupam a memória
        juntos (5 GB + 3-4 GB não caberiam em 8 GB de VRAM, nem folgados em 16 GB de RAM)."""
        import inspect
        from transformers import AutoTokenizer, Gemma2Model
        t, classe = self.torch, self._classe(tipo)
        padrao = inspect.signature(classe.__call__).parameters  # a instrução que enriquece o pedido, como no pipe()
        cfg = {k: padrao[k].default for k in ("complex_human_instruction", "max_sequence_length")} | cfg
        leitor = Gemma2Model.from_pretrained(MODELOS / "imagem" / "text_encoder", torch_dtype=t.bfloat16)
        pipe = classe.from_pretrained(MODELOS / tipo, text_encoder=leitor, transformer=None, vae=None,
                                      tokenizer=AutoTokenizer.from_pretrained(MODELOS / tipo / "tokenizer"),
                                      torch_dtype=t.bfloat16).to(disp)
        del leitor
        with t.no_grad():
            r = pipe.encode_prompt(prompt, device=disp, **cfg)
        del pipe
        self._limpar()
        return r

    def _desenhista(self, tipo, disp):
        if self.tipo != tipo:  # troca de imagem para vídeo (ou o contrário): um só modelo na memória
            self._soltar()
            pipe = self._classe(tipo).from_pretrained(MODELOS / tipo, text_encoder=None, tokenizer=None,
                                                      torch_dtype=self.torch.bfloat16)
            if tipo == "video" and disp == "cuda":
                # o vídeo precisa de ~5 GB só para as contas: os pesos (4 GB) ficam na RAM e cada camada vai para a
                # placa na hora de usar (medido: 832x480x81 com pico de 4,8 GB e ~12 s por passo)
                pipe.vae.to(disp).enable_tiling()
                pipe.transformer.enable_group_offload(onload_device=self.torch.device(disp),
                                                      offload_device=self.torch.device("cpu"),
                                                      offload_type="leaf_level", use_stream=True)
            else:
                pipe.to(disp)
            self.pipe, self.tipo, self.disp = pipe, tipo, disp
        return self.pipe

    def fazer(self, p):
        tipo, prompt, saida = p["tipo"], str(p["prompt"])[:1500], Path(p["saida"])
        gpu = self._gpu()
        if not gpu:  # o notebook desliga a NVIDIA: sem ela o processador levaria mais de 15 min por imagem
            return {"erro": f"{'a imagem' if tipo == 'imagem' else 'o vídeo'} precisa da placa de vídeo NVIDIA ligada; "
                            "no processador levaria mais de 15 minutos"}
        disp = "cuda" if gpu else "cpu"
        if self.pipe is not None and self.disp != disp:
            self._soltar()  # a GPU ligou ou desligou desde o último pedido
        t0 = time.time()
        if tipo == "imagem":
            w, h = TAMANHOS["imagem"].get(p.get("formato"), (1024, 1024))
            emb, mask = self._ler_texto(tipo, prompt, disp, {})[:2]
            pipe = self._desenhista(tipo, disp)
            with self.torch.no_grad():
                img = pipe(prompt_embeds=emb, prompt_attention_mask=mask, width=w, height=h,
                           num_inference_steps=2).images[0]
            img.save(saida, quality=92)
        else:
            w, h = TAMANHOS["video"].get(p.get("formato"), (832, 480))
            emb, mask, neg, neg_mask = self._ler_texto(tipo, prompt, disp, {"do_classifier_free_guidance": True,
                                                                             "negative_prompt": ""})
            pipe = self._desenhista(tipo, disp)
            with self.torch.no_grad():
                quadros = pipe(negative_prompt=None, prompt_embeds=emb, prompt_attention_mask=mask,
                               negative_prompt_embeds=neg, negative_prompt_attention_mask=neg_mask,
                               width=w, height=h, frames=81, num_inference_steps=30,  # 50 (padrão) levava 11 min
                               output_type="np").frames[0]
            _gravar_mp4(quadros, saida, 16)
        print(f"{tipo} pronto em {time.time() - t0:.0f} s ({disp})", file=sys.stderr, flush=True)
        return {"arquivo": str(saida)}


def _gravar_mp4(quadros, saida, fps):
    """H.264 pelo ffmpeg do sistema (o mesmo do conversor): toca no navegador e no Windows."""
    import shutil
    import numpy as np
    ff = shutil.which("ffmpeg")
    if not ff:
        raise RuntimeError("ffmpeg não encontrado")
    q = (np.clip(quadros, 0, 1) * 255).astype(np.uint8)
    n, h, w = q.shape[:3]
    r = subprocess.run([ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                        "-r", str(fps), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
                        "-movflags", "+faststart", str(saida)], input=q.tobytes(), capture_output=True,
                       creationflags=SEM_JANELA)
    if r.returncode:
        raise RuntimeError(r.stderr.decode(errors="ignore")[-300:])


def baixar_modelos():
    """Instalação (requirements-gerador.txt): baixa os dois modelos sem duplicar o leitor de texto e converte o vídeo."""
    from huggingface_hub import snapshot_download
    snapshot_download("Efficient-Large-Model/Sana_Sprint_1.6B_1024px_diffusers", local_dir=MODELOS / "imagem")
    snapshot_download("Efficient-Large-Model/SANA-Video_2B_480p_diffusers", local_dir=MODELOS / "video",
                      ignore_patterns=["text_encoder/*.safetensors"])  # é o mesmo Gemma 2 da imagem
    preparar_video()


def preparar_video():
    """Uma vez só, depois de baixar: o SANA-Video vem em fp32 (7,7 GB); em bf16 fica com metade e é o que se usa."""
    import shutil, torch
    from diffusers import SanaVideoTransformer3DModel
    pasta = MODELOS / "video" / "transformer"
    m = SanaVideoTransformer3DModel.from_pretrained(pasta, torch_dtype=torch.bfloat16)
    nova = pasta.with_name("transformer_bf16")
    m.save_pretrained(nova, max_shard_size="10GB")
    del m
    shutil.rmtree(pasta)
    nova.rename(pasta)


def servir():
    # o laço principal lê o stdin; uma thread de leitura travava (os imports do torch também mexem no stdin)
    estado = {"ultimo": time.time(), "ocupado": False}

    def vigiar_ocio():
        while True:
            time.sleep(5)
            if not estado["ocupado"] and time.time() - estado["ultimo"] > OCIOSO_S:
                os._exit(0)  # parado demais: sai e devolve a memória
    threading.Thread(target=vigiar_ocio, daemon=True).start()
    canal, sys.stdout = sys.stdout, sys.stderr  # avisos das bibliotecas não podem sujar o canal das respostas
    motor = Motor()
    for linha in sys.stdin:  # acaba quando o Jarvis fecha
        estado["ocupado"] = True
        try:
            r = motor.fazer(json.loads(linha))
        except Exception as e:
            import traceback
            traceback.print_exc()
            erro = str(e)
            r = {"erro": "faltou memória na placa de vídeo" if "out of memory" in erro.lower() else erro[:200]}
            motor._soltar()
        canal.write(json.dumps(r) + "\n")
        canal.flush()
        estado["ultimo"], estado["ocupado"] = time.time(), False


def principal():  # entra por "-c import gerador": rodar um .py novo como script o antivírus bloqueia
    os.environ.setdefault("HF_HUB_OFFLINE", "1")  # tudo já está em modelos/: nada de internet na hora de gerar
    servir()
