"""Trava de qualidade da carga. Erro recusa a planilha; aviso deixa passar e aparece em Governança.

Os limites partem da base conferida em 25/12/2026, com folga. As mensagens trazem contagem, nunca nome ou documento.
"""
import json
import re
import unicodedata
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

TRACOES = {"4X2", "4X4", "6X2", "6X4", "8X2", "8X4"}
PRECO = (30_000, 5_000_000)
# verificação: (vira aviso acima de, recusa acima de), em parte das linhas
LIMITES = {"modelo": (0, .01), "marca": (0, .01), "tração": (0, .1), "cnpj": (.001, .05), "sem_cnpj": (.1, .25),
           "município": (0, .05), "sem_município": (.15, .35), "tipo": (.01, .1), "sem_nome": (.01, .05), "faixa": (0, .05),
           "preço": (.001, .1), "sem_preço": (.2, 1)}
FORA = {"SEDE FORA DE MG"}
VAZIOS = {"", "NAO INFORMADO", "NAO INFORMADA", "N D", "N A", "NAN", "NONE", "NULL"}  # já sem acento e pontuação
TIPOS = {"JURIDICA", "FISICA", "GOVERNO", "LOCADORA", "BANCO", "BANCO MONTADORA", "MONTADORA", "CONCESSIONARIA", "CONSORCIO"}
DESCARTE_NACIONAL = .05
SEM_FAIXA = "99 - Não classificado"  # dado pelo sistema quando o modelo da exportação nacional não diz o peso
UFS = set("AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split())


def _chave(t):
    t = unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9]+", " ", t).strip()


def chassi(v):
    """Mesmo chassi com espaço ou minúscula continua sendo o mesmo veículo."""
    return v if pd.isna(v) else str(v).strip().upper()


def limpar(df, colunas):
    """Traço, #N/D e NÃO INFORMADO viram célula vazia, para não entrarem como cidade, cliente ou modelo."""
    for c in colunas:
        df[c] = df[c].mask(df[c].map(_chave).isin(VAZIOS))
    return df


def uf(v):
    s = _chave(v)
    return s if s in UFS else None


def _municipios():
    arq = Path(__file__).parent / "municipios_ibge.json"
    return {_chave(m["nome"]) for m in json.loads(arq.read_text(encoding="utf-8"))} if arq.exists() else set()


def cnpj_valido(doc):
    """Confere os dígitos verificadores. Repõe zeros à esquerda que o Excel perde."""
    if isinstance(doc, float):
        doc = int(doc)
    c = re.sub(r"[.\-/\s]", "", str(doc))
    if not c.isdigit() or len(c) > 14 or not int(c):
        return False
    c = c.zfill(14)
    pesos = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    for n in (12, 13):
        r = sum(int(a) * b for a, b in zip(c, pesos[13 - n:])) % 11
        if int(c[n]) != (0 if r < 2 else 11 - r):
            return False
    return True


def avaliar(df, hoje=None, conferir_cnpj=True):
    erros, avisos = [], []
    if df.empty:
        return {"erros": ["planilha sem nenhum registro"], "avisos": []}
    total, hoje = len(df), pd.Timestamp(hoje or date.today())

    def medir(regra, ruins, texto, de=None):
        ruins, de = int(ruins), de or total
        aviso, erro = LIMITES[regra]
        if ruins and ruins / de > aviso:
            pct = f"{100 * ruins / de:.1f}".replace(".", ",")
            (erros if ruins / de > erro else avisos).append(f"{ruins} de {de} linhas {texto} ({pct}%)")

    vazio = lambda c: df[c].isna() | df[c].map(_chave).isin(VAZIOS)
    if q := int(vazio("CHASSI").sum()):
        erros.append(f"{q} linhas sem chassi")
    elif q := int(df["CHASSI"].map(chassi).duplicated().sum()):
        erros.append(f"{q} linhas com chassi repetido")

    # data: um texto pode trocar dia e mês sem avisar, então não é convertido
    datas, falta = df["DATA_COMPLETA"], vazio("DATA_COMPLETA")
    texto = ~falta & ~datas.map(lambda v: hasattr(v, "year"))
    if falta.any():
        erros.append(f"{int(falta.sum())} linhas sem data")
    if texto.any():
        erros.append(f"{int(texto.sum())} linhas com data em texto; formate a coluna DATA_COMPLETA como data no Excel")
    if not (falta.any() or texto.any()):
        datas = pd.to_datetime(datas)
        if q := int((datas.dt.normalize() > hoje).sum()):
            erros.append(f"{q} linhas com data futura")
        if q := int((datas < pd.Timestamp("2022-01-01")).sum()):
            erros.append(f"{q} linhas anteriores a 2022, início da base")
        _meses(datas, avisos)

    precos = pd.to_numeric(df["PREÇO"], errors="coerce")
    if q := int((~np.isfinite(precos) & ~vazio("PREÇO")).sum()):
        erros.append(f"{q} linhas com preço em texto")
    medir("sem_preço", vazio("PREÇO").sum(), "sem preço")
    medir("preço", (precos.notna() & ~precos.between(*PRECO)).sum(), "com preço fora de R$ 30 mil a R$ 5 milhões")

    faixas = df["SEGMENTAÇÃO_1"].astype(str).str.strip()
    faixa = ~faixas.str.match(r"(0[1-9]|1[0-5]) - ") & (faixas != SEM_FAIXA)
    medir("faixa", (faixas == SEM_FAIXA).sum(), "sem faixa de peso reconhecida")
    if faixa.any():
        erros.append(f"{int(faixa.sum())} linhas com faixa de peso fora do padrão, como \"05 - 7,5 a 9,5 Ton\"")
    medir("modelo", vazio("MODELO").sum(), "sem modelo")
    medir("marca", vazio("MARCA_COMPLETA").sum(), "sem marca")
    if df["MARCA_COMPLETA"].nunique() > df["MODELO"].nunique():
        erros.append("há mais marcas do que modelos: MARCA_COMPLETA e MODELO parecem trocadas")
    medir("tração", (~df["TRAÇÃO"].astype(str).str.strip().str.upper().isin(TRACOES)).sum(), "com tração desconhecida")

    sem_tipo, tipo = vazio("C_TIPOCNPJPROPRIETARIO"), df["C_TIPOCNPJPROPRIETARIO"].map(_chave)
    pj, doc = ~tipo.str.contains("FIS") & ~sem_tipo, ~vazio("C_CPFCNPJPROPRIETARIO")
    medir("tipo", (~tipo.isin(TIPOS) & ~tipo.str.startswith("PARCEIRO")).sum(), "com tipo de proprietário vazio ou desconhecido")
    if not pj.any():
        erros.append("nenhuma linha de empresa; confira a coluna C_TIPOCNPJPROPRIETARIO")
    else:
        medir("sem_nome", (pj & vazio("C_NOMEPROPRIETARIO")).sum(), "de empresa sem nome", int(pj.sum()))
        com_nome = pj & doc & ~vazio("C_NOMEPROPRIETARIO")
        raizes = df.loc[com_nome, "C_CPFCNPJPROPRIETARIO"].map(lambda d: re.sub(r"\D", "", str(d)).zfill(14)[:8]).nunique()
        if raizes >= 50 and df.loc[com_nome, "C_NOMEPROPRIETARIO"].map(_chave).nunique() < raizes / 2:
            erros.append("poucos nomes para muitos CNPJ: C_NOMEPROPRIETARIO parece ser coluna trocada")
        medir("sem_cnpj", (pj & ~doc).sum(), "de empresa sem CNPJ", int(pj.sum()))
        if conferir_cnpj:
            medir("cnpj", (~df.loc[pj & doc, "C_CPFCNPJPROPRIETARIO"].map(cnpj_valido).astype(bool)).sum(),
                  "de empresa com CNPJ inválido", int(pj.sum()))

    sem = vazio("MUNICIPIO")
    medir("sem_município", sem.sum(), "sem município")
    if conhecidos := _municipios():
        chaves = df.loc[~sem, "MUNICIPIO"].map(_chave)
        medir("município", (~chaves.isin(conhecidos | FORA)).sum(), "com município que não existe em Minas Gerais")
    return {"erros": erros, "avisos": avisos}


def _meses(datas, avisos):
    por_mes = datas.dt.to_period("M").value_counts().sort_index()
    todos = pd.period_range(por_mes.index[0], por_mes.index[-1], freq="M")
    vazios = [p.strftime("%m/%Y") for p in todos if p not in por_mes.index]
    if vazios:
        avisos.append(f"{len(vazios)} meses sem nenhum registro: {', '.join(vazios[:6])}{' e outros' if len(vazios) > 6 else ''}")
    antes = por_mes.iloc[-13:-1]
    if len(antes) >= 6 and por_mes.iloc[-1] < .4 * antes.median():
        avisos.append(f"o último mês ({por_mes.index[-1].strftime('%m/%Y')}) tem {por_mes.iloc[-1]} registros, contra {antes.median():.0f} "
                      "num mês típico: pode estar incompleto")


def mensagem(erros):
    return "Planilha recusada. Nada foi alterado. Corrija e tente de novo:\n" + "\n".join(f"  - {e}" for e in erros)


def inesperado(e):
    return f"Falha inesperada ao ler as planilhas ({type(e).__name__}). Nada foi alterado."


def csv(arq):
    """CSV com ponto e vírgula. O Excel em português costuma salvar em cp1252."""
    try:
        return pd.read_csv(arq, sep=";", dtype=str, encoding="utf-8-sig")
    except UnicodeDecodeError:
        return pd.read_csv(arq, sep=";", dtype=str, encoding="cp1252")
