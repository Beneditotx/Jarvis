"""Lembretes salvos em disco: sobrevivem a fechar o programa."""
import json, os, threading
from datetime import datetime, timedelta

import cofre

FMT = "%Y-%m-%d %H:%M:%S"
DIAS = {"nenhum": None, "diario": 1, "semanal": 7}


class Lembretes:
    def __init__(self, arquivo):
        self.arquivo, self.trava = arquivo, threading.RLock()
        self.itens = []
        self.ativos = []  # vencidos que ainda apitam, até o usuário dizer OK ou adiar
        try:
            self.itens = json.loads(cofre.ler(arquivo) or "[]")
        except (OSError, ValueError) as e:  # guarda o arquivo: gravar por cima perderia os lembretes
            print(f"   Lembretes: não abri o arquivo ({e}); guardei uma cópia e comecei uma lista nova.")
            os.replace(arquivo, str(arquivo) + ".ilegivel")

    def _salvar(self):
        cofre.gravar(self.arquivo, json.dumps(self.itens, ensure_ascii=False))

    def criar(self, texto, em_minutos=None, data_hora=None, repetir="nenhum", urgente=False):
        agora = datetime.now()
        if em_minutos is not None:
            quando = agora + timedelta(minutes=float(em_minutos))
        elif data_hora:
            quando = datetime.fromisoformat(str(data_hora)).replace(tzinfo=None)
        else:
            return "ERRO: faltou dizer quando. Pergunte o horário."
        if quando <= agora:
            return f"ERRO: {quando:%d/%m %H:%M} já passou. Confira a data com o usuário."
        if repetir not in DIAS:
            return "ERRO: repetir deve ser nenhum, diario ou semanal."
        with self.trava:
            novo = {"id": max((i["id"] for i in self.itens), default=0) + 1,
                    "texto": texto, "quando": quando.strftime(FMT), "repetir": repetir,
                    "urgente": bool(urgente)}
            self.itens.append(novo)
            self._salvar()
        return f"Lembrete {novo['id']} criado para {quando:%d/%m/%Y às %H:%M}: {texto}"

    def listar(self):
        with self.trava:
            itens = sorted(self.itens, key=lambda i: i["quando"])
        return "\n".join(f"{i['id']}: {i['texto']} em {i['quando'][:16]} (repete: {i['repetir']})"
                         for i in itens) or "Nenhum lembrete."

    def cancelar(self, id):
        with self.trava:
            antes = len(self.itens)
            self.itens = [i for i in self.itens if i["id"] != int(id)]
            self._salvar()
            return "Lembrete cancelado." if len(self.itens) < antes else "ERRO: não existe lembrete com esse número."

    def vencidos(self):
        """Retira e devolve os lembretes cuja hora chegou (reagenda os repetidos)."""
        agora, saida = datetime.now(), []
        with self.trava:
            for i in list(self.itens):
                q = datetime.strptime(i["quando"], FMT)
                if q > agora:
                    continue
                saida.append(dict(i))
                passo = DIAS[i["repetir"]]
                if passo:
                    while q <= agora:
                        q += timedelta(days=passo)
                    i["quando"] = q.strftime(FMT)
                else:
                    self.itens.remove(i)
            if saida:
                self.ativos += saida
                self._salvar()
        return saida

    def atender(self, adiar_min=0):
        """OK (ou +N min) nos lembretes que estão apitando. Devolve o que dizer, ou None se nenhum apitava."""
        with self.trava:
            ativos, self.ativos = self.ativos, []
            if not ativos:
                return None
            for i in ativos if adiar_min else ():
                self.criar(i["texto"], em_minutos=adiar_min, urgente=i.get("urgente", False))
        return f"Lembro de novo em {adiar_min} minutos." if adiar_min else "Certo, lembrete encerrado."
