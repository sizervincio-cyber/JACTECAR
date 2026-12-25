"""Carga: reaproveita a leitura do painel, valida e grava. Atividades registradas nunca são apagadas.

python -m app.servidor.importar base.xlsx,nacional.xlsx,municipios.csv [--areas areas.csv] [--forcar]
"""
import argparse
import importlib.util
import json
import sys
from pathlib import Path

from sqlalchemy import delete, func, insert, select, update

from . import banco, regras

RAIZ = Path(__file__).resolve().parents[2]


def gerador():
    spec = importlib.util.spec_from_file_location("gerar_painel", RAIZ / "painel" / "gerar_painel.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ler(planilhas: str, pasta_cache: Path):
    g = gerador()
    cnpj = g.carregar_json_opcional(pasta_cache / "cache_cnpj.json")
    ibge = g.carregar_json_opcional(pasta_cache / "cache_ibge_mg.json")
    df, extra = g.carregar(planilhas, cnpj)
    df["MUNICIPIO"] = df["MUNICIPIO"].map(lambda m: g.GRAFIAS.get(g.chave_mun(m), m), na_action="ignore")
    dados = g.montar(df, cnpj, ibge)
    painel = dict(dados)
    g.completar(painel, extra)  # mesmas telas do painel em arquivo
    painel.pop("_raizes")
    dados["meta"], dados["painel"] = painel["meta"], painel
    area = g.territorio()
    dados["area"] = {m for m in dados["dims"]["mun"] if g.chave_mun(m) in area}
    return g, dados


def validar(g, dados):
    erros = []
    if any(map(g.com_documento, dados["clientes"])):
        erros.append("há documento pessoal em nome de cliente")
    ruins = [s for s in dados["dims"]["seg"] if not s[:2].isdigit()]
    if ruins:
        erros.append(f"segmento fora do padrão: {ruins[:3]}")
    if dados["meta"]["refDia"] < 0 or not dados["linhas"]:
        erros.append("datas inválidas ou base vazia")
    if erros:
        raise ValueError("Carga rejeitada: " + "; ".join(erros))


def gravar(motor, dados, forcar: bool = False) -> int:
    base = regras.Base(dados)
    alvos = base.alvos()
    with motor.connect() as c:
        anteriores = c.scalar(select(func.count()).select_from(banco.clientes).where(banco.clientes.c.na_carga))
    if len(alvos) < anteriores * .8 and not forcar:
        raise ValueError(f"Carga rejeitada: clientes alvo caíram de {anteriores} para {len(alvos)}; confirme com --forcar")
    raizes = dados["_raizes"]
    linhas = [{
        "raiz": raizes[a["k"]], "nome": a["nome"], "cidade": a["cidade"], "na_area": a["cidade"] in dados["area"],
        **{c: a[c] for c in ("score", "faixa", "acao", "oferta", "unidades", "ciclo", "dias", "tipo", "sinais")},
        "segmento": regras.segmento(a["tipo"], base.info(a["k"]), a["unidades"], a["nome"]),
        "cadastro": base.info(a["k"]), "frota": base.frota(a["k"]), "na_carga": True,
    } for a in alvos]
    with motor.begin() as c:
        # quem saiu da base continua no histórico, fora das listas
        c.execute(update(banco.clientes).values(na_carga=False))
        existentes = set(c.scalars(select(banco.clientes.c.raiz)))
        novos = [x for x in linhas if x["raiz"] not in existentes]
        if novos:
            c.execute(insert(banco.clientes), novos)
        for x in linhas:
            if x["raiz"] in existentes:
                c.execute(update(banco.clientes).where(banco.clientes.c.raiz == x["raiz"]).values(**x))
        if dados.get("painel"):
            # chave estável de cada cliente na ordem do painel, para registrar visita a partir do dossiê
            c.execute(delete(banco.painel))
            c.execute(insert(banco.painel).values(id=1, dados=json.dumps(
                {**dados["painel"], "raizes": raizes, "tetoPeso": base.teto}, ensure_ascii=False, separators=(",", ":"))))
        c.execute(insert(banco.cargas).values(referencia=dados["meta"]["ref"], registros=dados["meta"]["total"],
                                              clientes=len(linhas)))
    return len(linhas)


def dividir_territorio(motor, areas_csv: str | None):
    """Sem arquivo de áreas, reparte as cidades da área entre os vendedores, equilibrando clientes A e A+."""
    U, T, C = banco.usuarios, banco.territorio, banco.clientes
    with motor.begin() as c:
        vend = c.execute(select(U.c.id, U.c.nome).where(U.c.papel == "vendedor", U.c.carteira == "rua", U.c.ativo).order_by(U.c.id)).all()
        if not vend:
            return
        cidades = c.execute(select(C.c.cidade, func.count().filter(C.c.faixa.like("A%")), func.count())
                            .where(C.c.na_area, C.c.na_carga, C.c.segmento == "rua").group_by(C.c.cidade)).all()
        if areas_csv:
            import pandas as pd
            t = pd.read_csv(areas_csv, sep=";", dtype=str, encoding="utf-8-sig").rename(columns=str.lower).dropna()
            chave = gerador().chave_mun
            por_nome = {chave(n): i for i, n in vend}
            mapa = {chave(m): por_nome.get(chave(v)) for m, v in zip(t["municipio"], t["vendedor"])}
            c.execute(delete(T))
            c.execute(insert(T), [{"cidade": x[0], "vendedor_id": mapa.get(chave(x[0]))} for x in cidades])
            return
        ja = set(c.scalars(select(T.c.cidade)))
        carga = {i: 0 for i, _ in vend}
        for cidade, fortes, total in sorted(cidades, key=lambda x: (-x[1], -x[2], x[0])):
            if cidade in ja:
                continue
            quem = min(carga, key=carga.get)
            carga[quem] += fortes * 10 + total
            c.execute(insert(T).values(cidade=cidade, vendedor_id=quem))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("planilhas")
    p.add_argument("--areas")
    p.add_argument("--cache", default="saida/enriquecimento")
    p.add_argument("--forcar", action="store_true")
    a = p.parse_args()
    motor = banco.conectar()
    g, dados = ler(a.planilhas, Path(a.cache))
    try:
        validar(g, dados)
        n = gravar(motor, dados, a.forcar)
    except ValueError as e:
        sys.exit(str(e))
    dividir_territorio(motor, a.areas)
    print(f"Carga concluída: {n} clientes alvo, referência {dados['meta']['ref']}.")


if __name__ == "__main__":
    main()
