"""Carga: reaproveita a leitura do painel, valida e grava. Atividades registradas nunca são apagadas.

python -m app.servidor.importar base.xlsx,nacional.xlsx,municipios.csv [--areas areas.csv] [--forcar]
"""
import argparse
import importlib.util
import json
import sys
from datetime import datetime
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
    avisos = g.conferir(df, extra)
    dados = g.montar(df, cnpj, ibge)
    dados["meta"]["qualidade"] = avisos
    painel = dict(dados)
    g.completar(painel, extra)  # mesmas telas do painel em arquivo
    painel.pop("_raizes")
    dados["meta"], dados["painel"] = painel["meta"], painel
    area = g.territorio()
    dados["area"] = {m for m in dados["dims"]["mun"] if g.chave_mun(m) in area}
    return g, dados


def inesperado(e):
    return f"Falha inesperada na importação ({type(e).__name__}). Nada foi alterado."


def validar(g, dados):
    erros = []
    if any(map(g.com_documento, dados["clientes"])):
        erros.append("há documento pessoal em nome de cliente")
    ruins = [s for s in dados["dims"]["seg"] if not s[:2].isdigit()]
    if ruins:
        erros.append(f"{len(ruins)} faixas de peso fora do padrão")
    if dados["meta"]["refDia"] < 0 or not dados["linhas"]:
        erros.append("datas inválidas ou base vazia")
    if erros:
        raise ValueError("Carga rejeitada: " + "; ".join(erros))


def comparar(motor, meta, alvos: int):
    """Carga mais velha ou bem menor que a atual costuma ser arquivo trocado. Só lê o banco; devolve se havia carga."""
    K = banco.cargas.c
    with motor.connect() as c:
        atual = c.execute(select(K.referencia, K.registros).order_by(K.id.desc()).limit(1)).first()
        anteriores = c.scalar(select(func.count()).select_from(banco.clientes).where(banco.clientes.c.na_carga))
    if not atual:
        return False
    dia = lambda t: datetime.strptime(t, "%d/%m/%Y")
    if dia(meta["ref"]) < dia(atual.referencia):
        raise ValueError(f"Carga rejeitada: a planilha vai até {meta['ref']} e a base atual até {atual.referencia}; confirme com --forcar")
    if meta["total"] < atual.registros * .8:
        raise ValueError(f"Carga rejeitada: registros caíram de {atual.registros} para {meta['total']}; confirme com --forcar")
    if alvos < anteriores * .8:
        raise ValueError(f"Carga rejeitada: clientes alvo caíram de {anteriores} para {alvos}; confirme com --forcar")
    return True


def contar_alvos(dados):
    base = regras.Base(dados)
    alvos = base.alvos()
    if not alvos:
        raise ValueError("Carga rejeitada: nenhum cliente alvo; confira tipo, nome, CNPJ e faixa de peso na planilha")
    return base, alvos


def cidades_de_rua(dados, base, alvos):
    return {a["cidade"] for a in alvos if a["cidade"] in dados["area"]
            and regras.segmento(a["tipo"], base.info(a["k"]), a["unidades"], a["nome"]) == "rua"}


def gravar(motor, dados, forcar: bool = False, dividir: bool = False, areas: dict | None = None) -> int:
    base, alvos = contar_alvos(dados)
    if not forcar:
        comparar(motor, dados["meta"], len(alvos))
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
        if dividir:
            _dividir(c, areas)  # na mesma transação: ou entra tudo, ou nada
    return len(linhas)


def ler_areas(g, motor, arquivo: str, da_carga):
    """Divisão de áreas conferida antes de gravar a carga: {cidade: vendedor}. da_carga: cidades da área com cliente de rua."""
    nome, U = Path(arquivo).name, banco.usuarios
    if not Path(arquivo).is_file():
        raise ValueError(f"Carga rejeitada: {nome}: arquivo de áreas não encontrado")
    t = g.qualidade.csv(arquivo).rename(columns=str.lower)
    if not {"municipio", "vendedor"} <= set(t.columns):
        raise ValueError(f"Carga rejeitada: {nome}: use as colunas municipio e vendedor, separadas por ponto e vírgula")
    t = t.dropna(subset=["municipio", "vendedor"])
    areas = {g.chave_mun(m): g.chave_mun(v) for m, v in zip(t["municipio"], t["vendedor"])}
    if len(areas) < len(t):
        raise ValueError(f"Carga rejeitada: {nome}: há cidade repetida; deixe uma linha por cidade")
    da_carga = {g.chave_mun(m) for m in da_carga}
    if not areas.keys() & da_carga:
        raise ValueError(f"Carga rejeitada: {nome}: nenhuma cidade do arquivo tem cliente de rua na área")
    if motor:
        with motor.connect() as c:
            nomes = [g.chave_mun(n) for n in c.scalars(select(U.c.nome).where(U.c.papel == "vendedor", U.c.carteira == "rua", U.c.ativo))]
        vend = set(nomes)
        if not vend:
            raise ValueError(f"Carga rejeitada: {nome}: cadastre os vendedores antes de informar a divisão de áreas")
        if any(nomes.count(v) > 1 for v in areas.values()):
            raise ValueError(f"Carga rejeitada: {nome}: há dois vendedores ativos com o mesmo nome; diferencie os nomes antes de dividir")
        if (q := sum(v not in vend for v in areas.values())):
            raise ValueError(f"Carga rejeitada: {nome}: {q} cidades com vendedor que não é usuário ativo da carteira de rua")
    if q := len(areas.keys() - da_carga):
        print(f"Aviso: {q} cidades do arquivo {nome} não têm cliente de rua na área e foram ignoradas.")
    return areas


def dividir_territorio(motor, areas: dict | None):
    with motor.begin() as c:
        _dividir(c, areas)


def _dividir(c, areas: dict | None):
    """Sem arquivo de áreas, reparte as cidades da área entre os vendedores, equilibrando clientes A e A+."""
    U, T, C = banco.usuarios, banco.territorio, banco.clientes
    vend = c.execute(select(U.c.id, U.c.nome).where(U.c.papel == "vendedor", U.c.carteira == "rua", U.c.ativo).order_by(U.c.id)).all()
    if not vend:
        return
    cidades = c.execute(select(C.c.cidade, func.count().filter(C.c.faixa.like("A%")), func.count())
                        .where(C.c.na_area, C.c.na_carga, C.c.segmento == "rua").group_by(C.c.cidade)).all()
    if not cidades:
        return
    if areas:
        chave = gerador().chave_mun
        por_nome = {chave(n): i for i, n in vend}
        mapa = {m: por_nome.get(v) for m, v in areas.items()}
        for cidade, *_ in cidades:  # quem não está no arquivo continua com o vendedor atual
            if chave(cidade) in mapa:
                c.execute(delete(T).where(T.c.cidade == cidade))
                c.execute(insert(T).values(cidade=cidade, vendedor_id=mapa[chave(cidade)]))
        com_dono = set(c.scalars(select(T.c.cidade).where(T.c.vendedor_id.in_([i for i, _ in vend]))))
        if q := sum(x[0] not in com_dono for x in cidades):
            print(f"Aviso: {q} cidades da área ficaram sem vendedor. Atribua na tela Áreas.")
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
    p.add_argument("--forcar", action="store_true", help="aceita carga menor ou mais antiga; não ignora planilha com erro")
    p.add_argument("--conferir", action="store_true", help="só avalia a planilha, sem gravar")
    a = p.parse_args()
    try:
        g, dados = ler(a.planilhas, Path(a.cache))
        validar(g, dados)
        base, alvos = contar_alvos(dados)
        rua = cidades_de_rua(dados, base, alvos)
        if a.conferir:
            motor = banco.existente()
            if a.areas:
                ler_areas(g, motor, a.areas, rua)
            comparada = motor is not None and not a.forcar and comparar(motor, dados["meta"], len(alvos))
            print(f"Planilha aprovada: {dados['meta']['total']} registros até {dados['meta']['ref']}. Nada foi gravado. "
                  + ("Comparada com a carga atual." if comparada else "A comparação com a carga atual foi dispensada por --forcar."
                     if motor is not None and a.forcar else "Ainda sem carga anterior para comparar."))
            return
        motor = banco.conectar()
        areas = ler_areas(g, motor, a.areas, rua) if a.areas else None
        n = gravar(motor, dados, a.forcar, dividir=True, areas=areas)
    except ValueError as e:
        # só as recusas desta importação têm texto seguro para mostrar
        sys.exit(str(e) if str(e).startswith("Carga rejeitada") else inesperado(e))
    except Exception as e:
        sys.exit(inesperado(e))
    print(f"Carga concluída: {n} clientes alvo, referência {dados['meta']['ref']}.")


if __name__ == "__main__":
    main()
