"""Regras comerciais do sistema. Espelham o painel (painel/template.html); o teste de paridade compara os dois."""
import math
import re
from calendar import monthrange
from collections import Counter
from datetime import date

DIA, ANO, MES, CONC, CANAL, TIPO, MUN, MOD, SEG, TRA, CLI, PRECO, MARCA = range(13)

DIESEL = {"05": ("N 9.170", "4x2", "Direta"), "06": ("N 9.170", "4x2", "Aproximada"), "07": ("N 13.210", "4x2", "Direta"),
          "08": ("N 13.210", "4x2", "Aproximada"), "09": ("A 18.290", "4x2", "Direta"), "10": ("A 25.290", "6x2", "Direta")}
ELETRICO = {"05": ("E-JT 9.5", "4x2", "Direta"), "06": ("E-JT 9.5", "4x2", "Aproximada"), "07": ("E-JT 12.5", "4x2", "Direta"),
            "09": ("E-JT 18", "4x2", "Aproximada"), "01": ("E-JV (van)", "4x2", "Aproximada"), "02": ("E-JT 3.5", "4x2", "Aproximada")}
# nas faixas com diesel, o diesel dimensiona o alvo; vans e leves só têm elétrico
CATALOGO = {"ambas": {"01": ELETRICO["01"], "02": ELETRICO["02"], **DIESEL}, "eletrico": ELETRICO}

NAO_ALVO = {"CONCESSIONÁRIA", "MONTADORA", "BANCO", "BANCO MONTADORA", "CONSÓRCIO"}
VCICLO = {"Atrasado": 1, "Janela aberta": .85, "Adormecido": .4, "Lote único": .6, "No ritmo": .45,
          "Cliente novo": .3, "Histórico curto": .25}
TRIM = ["jan a mar", "abr a jun", "jul a set", "out a dez"]


CARTEIRAS = ("rua", "licitacao", "corporativo")
AMBULANCIA = re.compile(r"AMB(\d|\b)|AMBUL", re.I)
LOCADORA_NOME = re.compile(r"\bLOCA(CAO|ÇÃO|DORA)", re.I)
ORGAO_NOME = re.compile(r"^(MINISTERIO|MUNICIPIO|PREFEITURA|ESTADO|SECRETARIA|FUNDO)\b|\bCONS[OÓ]RCIO\b.*\bINTERMUNICIPAL\b", re.I)
GRANDE_CONTA = 10  # unidades registradas que a JAC pode disputar; corte assumido, ajustável


def segmento(tipo, cadastro, unidades, nome=""):
    """Quem atende: licitação (órgãos públicos), corporativo (locadoras e grandes contas) ou vendedor de rua."""
    i = cadastro or {}
    if tipo == "GOVERNO" or i.get("ehPublico") or i.get("vertical") == "Setor Público" or ORGAO_NOME.search(nome):
        return "licitacao"
    if tipo == "LOCADORA" or i.get("vertical") == "Locação de Veículos" or unidades >= GRANDE_CONTA or LOCADORA_NOME.search(nome):
        return "corporativo"
    return "rua"


def fora(tipo, cadastro, nome=""):
    """Revenda, montadora e banco não são alvo. Consórcio público compra por edital; só o financeiro fica fora."""
    return tipo in NAO_ALVO and not (tipo == "CONSÓRCIO" and ((cadastro or {}).get("ehPublico") or ORGAO_NOME.search(nome)))


def publicos(dados):
    """Público de cada cliente PJ (índice -> rua, corporativo, licitacao ou fora). Mesma regra do painel."""
    base, d = Base(dados), dados
    saida = {}
    for k, v in agrupar([r for r in d["linhas"] if r[CLI] >= 0], CLI).items():
        tipo = d["dims"]["tipo"][sorted(v, key=lambda r: r[DIA])[-1][TIPO]]
        unidades = sum(1 for r in v if base.oferta(r)[0])
        saida[k] = "fora" if fora(tipo, base.info(k), d["clientes"][k]) else segmento(tipo, base.info(k), unidades, d["clientes"][k])
    return saida


def mais_comum(valores):
    c = Counter(valores).most_common(1)  # empate: o primeiro que apareceu, como no painel
    return c[0][0] if c else None


def agrupar(linhas, i):
    g = {}
    for r in linhas:
        g.setdefault(r[i], []).append(r)
    return g


class Base:
    def __init__(self, dados):
        self.d = dados
        self.ref = dados["meta"]["refDia"]
        self.cortado = bool(dados["meta"].get("cortado"))

    def oferta(self, r, linha="ambas"):
        dims = self.d["dims"]
        if dims["marca"][r[MARCA]].startswith("JAC"):
            return None, "Já é JAC"
        faixa = dims["seg"][r[SEG]][:2]
        c = CATALOGO[linha].get(faixa)
        if not c:
            return None, "Sem oferta"
        if faixa == "01" and AMBULANCIA.search(dims["modelo"][r[MOD]]):
            return None, "Sem oferta"
        tracao = dims["tracao"][r[TRA]]
        if tracao == c[1]:
            return c[0], c[2]
        if c[1] == "4x2" and tracao == "6x2" and faixa in ("07", "08"):
            return c[0], "Aproximada"
        return None, "Sem oferta"

    def info(self, k):
        lista = self.d.get("clientesInfo") or []
        return lista[k] if k < len(lista) else None

    def mensal(self, r):
        """A exportação nacional traz só o mês: tudo cai no dia 1."""
        canal = self.d["dims"].get("canal")
        return bool(canal) and canal[r[CANAL]] == "NÃO INFORMADO" and date.fromordinal(date(2022, 1, 1).toordinal() + r[DIA]).day == 1

    @staticmethod
    def fim_do_mes(r):
        return date(r[ANO], r[MES], monthrange(r[ANO], r[MES])[1]).toordinal() - date(2022, 1, 1).toordinal()

    def perfil(self, v):
        c = sorted(v, key=lambda r: r[DIA])
        eventos, antes = [], None
        for r in c:
            if antes is None:
                novo = True
            elif self.mensal(r) or self.mensal(antes):
                novo = (r[ANO], r[MES]) != (antes[ANO], antes[MES])
            else:
                novo = r[DIA] - antes[DIA] > 30
            if novo:
                eventos.append([r[DIA], 0])
            eventos[-1][1] += 1
            antes = r
        ult = c[-1]
        sem = self.ref - (min(self.ref, self.fim_do_mes(ult)) if self.mensal(ult) else ult[DIA])
        if self.ref - c[0][DIA] < 365:
            ciclo = "Cliente novo"
        elif len(eventos) < 3:
            ciclo = "Lote único" if len(eventos) == 1 and eventos[0][1] >= 5 else "Histórico curto"
        else:
            difs = sorted(b[0] - a[0] for a, b in zip(eventos, eventos[1:]))
            m = len(difs) // 2
            mediana = difs[m] if len(difs) % 2 else (difs[m - 1] + difs[m]) / 2
            q = sem / mediana
            ciclo = "Adormecido" if q >= 3 else "Atrasado" if q >= 1.5 else "Janela aberta" if q >= .8 else "No ritmo"
        return {"c": c, "ev": len(eventos), "sem": sem, "ciclo": ciclo}

    def sinais(self, p):
        tags, c = [], p["c"]
        anos = {r[ANO] for r in c}
        eventos = {}
        for r in c:
            eventos[(r[ANO], r[MES])] = (r[MES] - 1) // 3
        if len(eventos) >= 3 and len(anos) >= 2:
            q = [0, 0, 0, 0]
            for t in eventos.values():
                q[t] += 1
            i = q.index(max(q))
            if q[i] >= len(eventos) * .5:
                tags.append("Compra mais de " + TRIM[i])
        if len(c) >= 3 and len({r[MOD] for r in c}) == 1:
            tags.append("Monomodelo")
        if len(anos) >= 3:
            tags.append("Renovador recorrente")
        elif p["ev"] == 1 and len(c) >= 3:
            tags.append("Lote único")
        return tags

    def alvos(self):
        """Lista priorizada de clientes PJ, na mesma ordem do painel."""
        d = self.d
        base = []
        todos = agrupar([r for r in d["linhas"] if r[CLI] >= 0], CLI)
        for k in sorted(todos):
            p = self.perfil(todos[k])
            alvo = [r for r in todos[k] if self.oferta(r)[0]]
            info = self.info(k)
            if not alvo or (info and not info["ativa"]) or fora(d["dims"]["tipo"][p["c"][-1][TIPO]], info, d["clientes"][k]):
                continue
            base.append((k, p, alvo))
        peso = lambda al: sum(.5 ** ((self.ref - r[DIA]) / 365) for r in al)
        pesos = sorted(peso(x[2]) for x in base)
        self.teto = teto = max(1, pesos[int(.99 * (len(pesos) - 1))] if pesos else 1)
        saida = []
        for k, p, alvo in base:
            incerto = self.cortado and p["ciclo"] in ("Atrasado", "Adormecido")
            bruto = (40 * min(1, math.log(1 + peso(alvo)) / math.log(1 + teto)) + 30 * VCICLO[p["ciclo"]] * (.7 if incerto else 1)
                     + 20 * len(alvo) / len(p["c"]) + 10 * min(1, p["ev"] / 6))
            score = math.floor(bruto * 10 + .5) / 10
            faixa = "A+" if score >= 80 else "A" if score >= 65 else "B" if score >= 45 else "C"
            velhas = sum(1 for r in alvo if r[DIA] <= self.ref - 1095)
            if not faixa.startswith("A"):
                acao = "Nutrir"
            elif p["ciclo"] == "Janela aberta" or (p["ciclo"] == "Atrasado" and not incerto):
                acao = "Visitar agora"
            else:
                acao = "Propor renovação" if velhas else "Visitar"
            saida.append({
                "k": k, "nome": d["clientes"][k], "score": score, "faixa": faixa, "acao": acao,
                "oferta": mais_comum(self.oferta(r)[0] for r in alvo), "unidades": len(alvo), "velhas": velhas,
                "ciclo": "Sem registro recente" if incerto else p["ciclo"], "dias": p["sem"],
                "cidade": d["dims"]["mun"][mais_comum(r[MUN] for r in p["c"])],
                "tipo": d["dims"]["tipo"][p["c"][-1][TIPO]], "sinais": self.sinais(p),
            })
        saida.sort(key=lambda a: (-a["score"], -a["unidades"], a["dias"]))
        return saida

    def frota(self, k):
        d = self.d["dims"]
        v = [r for r in self.d["linhas"] if r[CLI] == k]
        saida = []
        for m, l in agrupar(v, MOD).items():
            o, ader = self.oferta(l[0])
            saida.append({"modelo": d["modelo"][m], "marca": d["marca"][l[0][MARCA]], "unidades": len(l),
                          "ultimo": max(r[ANO] for r in l), "faixa": d["seg"][l[0][SEG]][5:], "tracao": d["tracao"][l[0][TRA]],
                          "oferta": o, "aderencia": ader})
        return sorted(saida, key=lambda x: (-x["ultimo"], -x["unidades"]))
