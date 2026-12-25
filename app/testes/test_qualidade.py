"""Trava de qualidade: planilha ruim é recusada com motivo claro; a dúvida vira aviso e aparece em Governança."""
import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from app.servidor import importar
from painel import qualidade

from .conftest import dados_exemplo

HOJE = date(2026, 12, 25)
PAINEL = Path("saida/inteligencia_jac.html")


def cnpj(raiz):
    """CNPJ de teste com dígito verificador calculado; a raiz 00000xxx não é de empresa."""
    c = f"{raiz:08d}0001"
    for pesos in ([5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2], [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]):
        r = sum(int(a) * b for a, b in zip(c, pesos)) % 11
        c += "0" if r < 2 else str(11 - r)
    return c


def planilha(n=240):
    datas = pd.date_range("2025-01-15", periods=20, freq="MS") + pd.Timedelta(days=9)
    return pd.DataFrame({
        "CHASSI": [f"T{i:05d}" for i in range(n)], "PREÇO": [400000.0] * n, "DATA_COMPLETA": [datas[i % 20] for i in range(n)],
        "TRAÇÃO": "4x2", "REDE/MONTADORA": "CONCESSIONÁRIO", "MODELO": "MODELO", "MARCA_COMPLETA": "MARCA A",
        "SEGMENTAÇÃO_1": "05 - 7,5 a 9,5 Ton", "MUNICIPIO": "BELO HORIZONTE", "C_CPFCNPJPROPRIETARIO": [cnpj(i + 1) for i in range(n)],
        "C_TIPOCNPJPROPRIETARIO": "JURIDICA", "C_NOMEPROPRIETARIO": [f"EMPRESA {i}" for i in range(n)],
    })


def avaliar(df, **k):
    return qualidade.avaliar(df, hoje=HOJE, **k)


def test_planilha_boa_passa_sem_aviso():
    assert avaliar(planilha()) == {"erros": [], "avisos": []}


def mudar(coluna, valor, quantos):
    df = planilha()
    df[coluna] = df[coluna].astype(object)
    df.loc[: quantos - 1, coluna] = valor
    return df


@pytest.mark.parametrize("coluna,valor,quantos,motivo", [
    ("DATA_COMPLETA", None, 1, "sem data"), ("DATA_COMPLETA", "15/01/2025", 1, "data em texto"),
    ("DATA_COMPLETA", pd.Timestamp("2027-02-01"), 1, "data futura"), ("PREÇO", "abc", 1, "preço em texto"),
    ("PREÇO", 400.0, 240, "preço fora"), ("SEGMENTAÇÃO_1", "Leve", 1, "faixa"), ("MODELO", None, 5, "sem modelo"),
    ("MARCA_COMPLETA", None, 5, "sem marca"), ("CHASSI", None, 1, "chassi"), ("TRAÇÃO", "tração X", 30, "tração"),
    ("C_CPFCNPJPROPRIETARIO", "1.23E+13", 30, "CNPJ inválido"), ("C_CPFCNPJPROPRIETARIO", None, 90, "sem CNPJ"),
    ("MUNICIPIO", "CIDADE INVENTADA", 30, "município"), ("MUNICIPIO", None, 100, "sem município"),
    ("DATA_COMPLETA", 46000, 1, "data em texto"), ("DATA_COMPLETA", pd.Timestamp("1905-01-01"), 1, "anteriores a 2022"),
    ("PREÇO", float("inf"), 1, "preço em texto"), ("SEGMENTAÇÃO_1", "99 - x", 1, "faixa"),
    ("MODELO", "-", 5, "sem modelo"), ("MARCA_COMPLETA", "#N/D", 5, "sem marca"), ("MUNICIPIO", "NÃO INFORMADO", 240, "sem município"),
    ("C_TIPOCNPJPROPRIETARIO", None, 240, "tipo de proprietário"), ("C_TIPOCNPJPROPRIETARIO", "FISICA", 240, "nenhuma linha de empresa"),
    ("C_NOMEPROPRIETARIO", None, 240, "sem nome"), ("C_NOMEPROPRIETARIO", "CONCESSIONÁRIA X", 240, "coluna trocada"),
])
def test_planilha_ruim_e_recusada_com_o_motivo(coluna, valor, quantos, motivo):
    r = avaliar(mudar(coluna, valor, quantos))
    assert any(motivo in e for e in r["erros"]), r


def test_motivo_diz_quantas_linhas_e_nao_mostra_documento():
    e = " ".join(avaliar(mudar("C_CPFCNPJPROPRIETARIO", "11222333" + "000100", 30))["erros"])
    assert "30" in e and "11222333" not in e


def test_todos_os_problemas_saem_de_uma_vez():
    df = mudar("MODELO", None, 20)
    df.loc[0, "SEGMENTAÇÃO_1"] = "Leve"
    assert len(avaliar(df)["erros"]) == 2


@pytest.mark.parametrize("coluna,valor,quantos,motivo", [
    ("C_CPFCNPJPROPRIETARIO", "11222333" + "000100", 5, "CNPJ inválido"), ("MUNICIPIO", "CIDADE INVENTADA", 3, "município"),
    ("PREÇO", 400.0, 3, "preço fora"), ("TRAÇÃO", "tração X", 3, "tração"),
])
def test_problema_pequeno_vira_aviso(coluna, valor, quantos, motivo):
    r = avaliar(mudar(coluna, valor, quantos))
    assert r["erros"] == [] and any(motivo in a for a in r["avisos"]), r


def test_pessoa_fisica_nao_conta_como_cnpj_invalido():
    df = mudar("C_CPFCNPJPROPRIETARIO", None, 100)
    df.loc[:99, "C_TIPOCNPJPROPRIETARIO"] = "FISICA"
    assert avaliar(df) == {"erros": [], "avisos": []}


def test_mes_sem_registro_e_ultimo_mes_fraco_viram_aviso():
    df = planilha()
    r = avaliar(df[df["DATA_COMPLETA"].dt.strftime("%Y-%m") != "2025-06"])
    assert r["erros"] == [] and any("06/2025" in a for a in r["avisos"])
    ultimo = df["DATA_COMPLETA"] == df["DATA_COMPLETA"].max()
    r = avaliar(df[~ultimo | (ultimo.cumsum() <= 2)])
    assert any("último mês" in a for a in r["avisos"])


def test_marca_trocada_com_modelo():
    df = planilha()
    df["MODELO"] = [f"MODELO {i % 9}" for i in range(len(df))]
    assert avaliar(df)["erros"] == []
    assert any("trocad" in e for e in avaliar(df.rename(columns={"MODELO": "MARCA_COMPLETA", "MARCA_COMPLETA": "MODELO"}))["erros"])


def test_chassi_repetido_com_espaco_ou_minuscula():
    df = planilha()
    copia = df.assign(CHASSI=df["CHASSI"].str.lower() + " ")
    assert any("repetido" in e for e in avaliar(pd.concat([df, copia], ignore_index=True))["erros"])


def test_emplacamento_de_hoje_com_hora_passa():
    r = avaliar(mudar("DATA_COMPLETA", pd.Timestamp(HOJE) + pd.Timedelta(hours=9), 1))
    assert not r["erros"]


def test_planilha_vazia():
    assert avaliar(planilha().iloc[:0])["erros"] == ["planilha sem nenhum registro"]


# ---------- comparação com a carga anterior ----------
def carga(motor, **meta):
    d = dados_exemplo()
    d["meta"].update(meta)
    return importar.gravar(motor, d), d


def test_carga_mais_antiga_que_a_atual_e_recusada(motor):
    with pytest.raises(ValueError, match="30/09/2026"):
        carga(motor, ref="31/08/2026")


def test_carga_com_queda_de_registros_e_recusada_e_nada_muda(motor):
    from sqlalchemy import func, select

    from app.servidor import banco
    with motor.connect() as c:
        total = c.scalar(select(banco.cargas.c.registros).order_by(banco.cargas.c.id.desc()))
    with pytest.raises(ValueError, match="registros"):
        carga(motor, total=int(total * .7))
    with motor.connect() as c:
        assert c.scalar(select(func.count()).select_from(banco.cargas)) == 1


def test_forcar_aceita_a_queda(motor):
    d = dados_exemplo()
    d["meta"]["ref"] = "31/08/2026"
    assert importar.gravar(motor, d, forcar=True)


def test_base_sem_cliente_alvo_e_recusada_mesmo_com_forcar(motor):
    d = dados_exemplo()
    d["linhas"], d["clientes"], d["_raizes"] = d["linhas"][:1], d["clientes"][:1], d["_raizes"][:1]
    d["dims"]["tipo"] = ["FISICA"]
    d["linhas"][0][10] = -1
    with pytest.raises(ValueError, match="nenhum cliente alvo"):
        importar.gravar(motor, d, forcar=True)


# ---------- a importação inteira, com arquivos de verdade ----------
def detalhada(n=240):
    return planilha(n).assign(**{"RAZAO_SOCIAL": "LOJA", "CNPJ_RAZAO SOCIAL": cnpj(999)})


def nacional(n=100):
    d = planilha(n)
    return pd.DataFrame({
        "Data": d["DATA_COMPLETA"], "UF": "MG", "Marca": "MARCA A", "Modelo": "MODELO", "Classificação": "LEVES", "Tração": "4x2",
        "Chassi": [f"N{i:05d}" for i in range(n)], "Preço": 400000.0, "Tipo": "JURIDICA",
        "C_CPFCNPJPROPRIETARIO": d["C_CPFCNPJPROPRIETARIO"], "Cliente": d["C_NOMEPROPRIETARIO"]})


@pytest.fixture
def carga_real(tmp_path, monkeypatch, capsys):
    """Roda o comando de importação como o usuário roda e devolve (texto, cargas gravadas)."""
    from sqlalchemy import func, select

    from app.servidor import banco
    demo, original = Path("homologacao/territorio_demo.txt").resolve(), importar.gerador

    def gerador():
        g = original()
        g.TERRITORIO = demo
        return g
    monkeypatch.setattr(importar, "gerador", gerador)
    arq_banco = tmp_path / "t.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{arq_banco}")

    def rodar(*tabelas, opcoes=()):
        nomes = []
        for i, t in enumerate(tabelas):
            if isinstance(t, pd.DataFrame):
                nomes.append(str(tmp_path / f"{i}.xlsx"))
                t.to_excel(nomes[-1], index=False, sheet_name="Planilha2" if "CHASSI" in t else "Dados")
            else:
                nomes.append(str(t))
        monkeypatch.setattr("sys.argv", ["importar", ",".join(nomes), "--cache", str(tmp_path), *opcoes])
        fim = ""
        try:
            importar.main()
        except SystemExit as e:
            fim = str(e.code)
        texto = capsys.readouterr().out + fim
        if not arq_banco.exists():
            return texto, 0
        with banco.conectar().connect() as c:
            return texto, c.scalar(select(func.count()).select_from(banco.cargas))
    rodar.pasta, rodar.banco = tmp_path, arq_banco
    return rodar


def test_carga_boa_com_nacional_entra(carga_real):
    texto, cargas = carga_real(detalhada(), nacional())
    assert "Carga concluída" in texto and cargas == 1, texto


@pytest.mark.parametrize("valor", ["05/03/2026", 46000, "FULANO DE TAL"])
def test_nacional_nao_desliga_a_checagem_de_data(carga_real, valor):
    d = detalhada()
    d["DATA_COMPLETA"] = d["DATA_COMPLETA"].astype(object)
    d.loc[:4, "DATA_COMPLETA"] = valor
    texto, cargas = carga_real(d, nacional())
    assert "data em texto" in texto and cargas == 0 and "FULANO" not in texto


def nac(**muda):
    d = nacional()
    for coluna, valor in muda.items():
        d[coluna] = valor
    return d


@pytest.mark.parametrize("ruim,motivo", [
    (lambda: [nac(Data="05/03/2026")], "descartadas"), (lambda: [nac(UF="SP")], "UF igual a MG"), (lambda: [nac(UF="Minas Gerais")], "UF válida"),
    (lambda: [nacional(), nacional()], "mais de um arquivo"), (lambda: [nacional().drop(columns="UF")], "UF"),
])
def test_problema_na_nacional_recusa(carga_real, ruim, motivo):
    texto, cargas = carga_real(detalhada(), *ruim())
    assert motivo in texto and cargas == 0, texto


def test_nacional_sem_chassi_em_uma_linha_vira_aviso(carga_real):
    n = nacional()
    n.loc[0, "Chassi"] = None
    texto, cargas = carga_real(detalhada(), n)
    assert cargas == 1 and "sem chassi" in texto, texto


def test_arquivo_ruim_tem_motivo_e_nao_traceback(carga_real):
    ruim = carga_real.pasta / "ruim.xlsx"
    ruim.write_bytes(b"isto nao e planilha")
    csv = carga_real.pasta / "mun.csv"
    csv.write_text("a;b\n1;2\n", encoding="utf-8")
    for arquivo, motivo in ((ruim, "ruim.xlsx"), (carga_real.pasta / "falta.xlsx", "não encontrado"), (csv, "cnpj")):
        texto, cargas = carga_real(detalhada(), arquivo)
        assert motivo in texto and cargas == 0, texto


def test_erro_inesperado_nao_mostra_o_conteudo(carga_real, monkeypatch):
    def quebra(*a):
        raise RuntimeError("FULANO DE TAL 11122233344")
    monkeypatch.setattr(importar, "validar", quebra)
    texto, cargas = carga_real(detalhada())
    assert "FULANO" not in texto and "Nada foi alterado" in texto and cargas == 0


def test_areas_ruim_recusa_antes_de_gravar(carga_real):
    from app.servidor import banco, usuarios
    m = banco.conectar()
    usuarios.criar(m, "ana", "vendedor", "Ana", "senha-da-ana")
    ar = carga_real.pasta / "areas.csv"
    ar.write_text("cidade;quem\nBELO HORIZONTE;Ana\n", encoding="utf-8")
    for arquivo, motivo in ((ar, "municipio"), (carga_real.pasta / "nada.csv", "não encontrado")):
        texto, cargas = carga_real(detalhada(), opcoes=["--areas", str(arquivo)])
        assert motivo in texto and cargas == 0, texto
    ar.write_text("municipio;vendedor\nBELO HORIZONTE;Ninguém\n", encoding="utf-8")
    texto, cargas = carga_real(detalhada(), opcoes=["--areas", str(ar)])
    assert "vendedor" in texto and cargas == 0, texto
    ar.write_text("municipio;vendedor\nBELO HORIZONTE;Ana\n", encoding="utf-8")
    texto, cargas = carga_real(detalhada(), opcoes=["--areas", str(ar)])
    assert cargas == 1, texto


def test_conferir_diz_o_mesmo_que_a_importacao_e_nao_grava(carga_real):
    texto, _ = carga_real(detalhada(), opcoes=["--conferir"])
    assert "aprovada" in texto and "sem carga anterior" in texto and not carga_real.banco.exists()
    assert carga_real(detalhada())[1] == 1
    texto, cargas = carga_real(detalhada(160), opcoes=["--conferir"])
    assert "registros caíram" in texto and "aprovada" not in texto and cargas == 1


def test_falta_de_municipio_explica_o_arquivo_que_falta(carga_real):
    d = detalhada()
    d.loc[:99, "MUNICIPIO"] = None
    assert "CSV de municípios" in carga_real(d)[0]


def test_linha_sem_faixa_reconhecida_na_nacional_vira_aviso(carga_real):
    n = nacional()
    n.loc[0, "Tração"] = "4x4"
    texto, cargas = carga_real(detalhada(), n)
    assert cargas == 1 and "sem faixa de peso reconhecida" in texto, texto
    n["Tração"] = "4x4"
    texto, cargas = carga_real(detalhada(), n)
    assert cargas == 1 and "Planilha recusada" in texto, texto


@pytest.mark.parametrize("coluna", ["PREÇO", "MODELO", "MARCA_COMPLETA", "MUNICIPIO", "C_NOMEPROPRIETARIO", "C_CPFCNPJPROPRIETARIO", "C_TIPOCNPJPROPRIETARIO"])
def test_traco_vale_como_vazio_e_nao_vira_valor(carga_real, coluna):
    d = detalhada()
    d[coluna] = d[coluna].astype(object)
    d.loc[0, coluna] = "-"
    texto, cargas = carga_real(d, nacional())
    assert cargas == 1, texto
    from sqlalchemy import select

    from app.servidor import banco
    with banco.conectar().connect() as c:
        assert not [x for x in c.execute(select(banco.clientes.c.nome, banco.clientes.c.cidade)) if {"-", "nan", "NAN", "None"} & set(x)]
        painel = c.scalar(select(banco.painel.c.dados))
        assert not [t for t in ('"-"', '"nan"', '"NAN"', '"None"') if t in painel]


def test_chassi_com_traco_na_nacional_vira_aviso(carga_real):
    n = nacional()
    n.loc[0, "Chassi"] = "-"
    texto, cargas = carga_real(detalhada(), n)
    assert cargas == 1 and "sem chassi" in texto, texto


def test_uf_por_extenso_misturada_recusa(carga_real):
    n = nacional()
    n.loc[:89, "UF"] = "Minas Gerais"
    texto, cargas = carga_real(detalhada(), n)
    assert cargas == 0 and "descartadas" in texto, texto


def test_uf_com_espaco_ou_minuscula_vale(carga_real):
    texto, cargas = carga_real(detalhada(), nac(UF=" mg "))
    assert cargas == 1 and "descartadas" not in texto, texto


def test_nacional_que_nao_acrescenta_nada_avisa(carga_real):
    texto, cargas = carga_real(detalhada(), nac(Data=pd.Timestamp("2022-05-05")))
    assert cargas == 1 and "não acrescentou" in texto, texto


@pytest.fixture
def com_vendedor(carga_real):
    from app.servidor import banco, usuarios
    usuarios.criar(banco.conectar(), "ana", "vendedor", "Ana", "senha-da-ana")
    ar = carga_real.pasta / "areas.csv"

    def rodar(texto, d=None, codigo="utf-8"):
        ar.write_text("municipio;vendedor\n" + texto, encoding=codigo)
        return carga_real(detalhada() if d is None else d, opcoes=["--areas", str(ar)])
    return rodar


@pytest.mark.parametrize("linhas,motivo", [
    ("CIDADE QUE NAO EXISTE;Ana\n", "nenhuma cidade"), ("BELO HORIZONTE;Ana\nBelo Horizonte;Beto\n", "repetida"),
])
def test_areas_que_apagariam_o_territorio_sao_recusadas(com_vendedor, linhas, motivo):
    texto, cargas = com_vendedor(linhas)
    assert motivo in texto and cargas == 0, texto


def test_areas_sem_vendedor_cadastrado_e_recusada(carga_real):
    ar = carga_real.pasta / "areas.csv"
    ar.write_text("municipio;vendedor\nBELO HORIZONTE;Ana\n", encoding="utf-8")
    texto, cargas = carga_real(detalhada(), opcoes=["--areas", str(ar)])
    assert "cadastre" in texto and cargas == 0, texto


def test_areas_avisa_cidade_sem_dono_e_aceita_csv_do_excel(com_vendedor):
    d = detalhada()
    d.loc[:59, "MUNICIPIO"] = "CONTAGEM"
    texto, cargas = com_vendedor("BELO HORIZONTE;Ana\nSÃO JOÃO DEL REI;Ana\n", d, "cp1252")
    assert cargas == 1 and "1 cidades da área ficaram sem vendedor" in texto, texto


def donos():
    from sqlalchemy import select

    from app.servidor import banco
    T, U = banco.territorio, banco.usuarios
    with banco.conectar().connect() as c:
        return dict(c.execute(select(T.c.cidade, U.c.nome).join(U, U.c.id == T.c.vendedor_id)).all())


def test_areas_parciais_mantem_o_vendedor_das_outras_cidades(com_vendedor, carga_real):
    from app.servidor import banco, usuarios
    usuarios.criar(banco.conectar(), "beto", "vendedor", "Beto", "senha-do-beto")
    d = detalhada()
    d.loc[:59, "MUNICIPIO"] = "CONTAGEM"
    com_vendedor("BELO HORIZONTE;Ana\nCONTAGEM;Ana\n", d)
    texto, _ = com_vendedor("CONTAGEM;Beto\n", d)
    assert donos() == {"BELO HORIZONTE": "Ana", "CONTAGEM": "Beto"} and "sem vendedor" not in texto, texto


def test_areas_so_com_cidade_sem_cliente_de_rua_e_recusada(com_vendedor, carga_real):
    d = detalhada()
    d.loc[:9, "MUNICIPIO"] = "CONTAGEM"
    d.loc[:9, "C_TIPOCNPJPROPRIETARIO"] = "FISICA"
    carga_real(d)
    texto, cargas = com_vendedor("CONTAGEM;Ana\n", d)
    assert cargas == 1 and "nenhuma cidade" in texto and donos() == {"BELO HORIZONTE": "Ana"}, texto
    texto, cargas = com_vendedor("CONTAGEM;Ana\nBELO HORIZONTE;Ana\n", d)
    assert cargas == 2 and "1 cidades do arquivo" in texto, texto


def test_painel_em_arquivo_le_areas_do_excel(tmp_path):
    from painel import gerar_painel as g
    ar = tmp_path / "areas.csv"
    ar.write_text("municipio;vendedor\nSÃO JOÃO DEL REI;Zoé\n", encoding="cp1252")
    nomes, indices = g.areas(str(ar), ["SÃO JOÃO DEL REI", "OUTRA"])
    assert [nomes[i] for i in indices] == ["Zoé", "Sem vendedor"]
    ar.write_text("municipio;vendedor\nBELO HORIZONTE;Ana\nBelo Horizonte;Beto\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="repetida"):
        g.areas(str(ar), ["BELO HORIZONTE"])
    with pytest.raises(SystemExit, match="não encontrado"):
        g.areas(str(tmp_path / "nada.csv"), [])


def test_carga_fora_da_area_nao_quebra_nem_grava_pela_metade(com_vendedor, carga_real):
    d = detalhada()
    d["MUNICIPIO"] = "UBERLANDIA"
    texto, cargas = carga_real(d)
    assert cargas == 1 and "Carga concluída" in texto, texto


def test_falha_na_divisao_desfaz_a_carga(com_vendedor, carga_real, monkeypatch):
    def quebra(*a):
        raise RuntimeError("x")
    monkeypatch.setattr(importar, "_dividir", quebra, raising=False)
    texto, cargas = carga_real(detalhada())
    assert cargas == 0 and "Nada foi alterado" in texto, texto


# ---------- na tela ----------
@pytest.fixture(scope="module")
def pg():
    api = pytest.importorskip("playwright.sync_api")
    if not PAINEL.exists():
        pytest.skip("painel não gerado")
    fixo = Path("/opt/pw-browsers/chromium")
    with api.sync_playwright() as p:
        b = p.chromium.launch(executable_path=str(fixo) if fixo.exists() else None)
        pagina = b.new_page()
        pagina.goto(PAINEL.resolve().as_uri())
        yield pagina
        b.close()


def test_governanca_mostra_os_avisos_da_carga(pg):
    pg.evaluate("()=>{D.meta.qualidade={avisos:['aviso <b>um</b>']};aba=ABAS.indexOf('Governança');render()}")
    assert "aviso <b>um</b>" in pg.inner_text("#avisos-carga")
    pg.evaluate("()=>{D.meta.qualidade={avisos:[]};render()}")
    assert "Nenhum aviso" in pg.inner_text("#avisos-carga")
    pg.evaluate("()=>{delete D.meta.qualidade;render()}")
    assert "Importe a base de novo" in pg.inner_text("#avisos-carga")


def test_painel_gerado_ja_traz_a_avaliacao():
    if not PAINEL.exists():
        pytest.skip("painel não gerado")
    d = json.loads(PAINEL.read_text(encoding="utf-8").split("const D=", 1)[1].split(";\n", 1)[0])
    assert isinstance(d["meta"]["qualidade"]["avisos"], list)


def test_areas_dono_inativo_conta_como_sem_vendedor_e_homonimo_e_recusado(com_vendedor):
    from sqlalchemy import update

    from app.servidor import banco, usuarios
    m = banco.conectar()
    usuarios.criar(m, "beto", "vendedor", "Beto", "senha-do-beto")
    d = detalhada()
    d.loc[:59, "MUNICIPIO"] = "CONTAGEM"
    com_vendedor("BELO HORIZONTE;Ana\nCONTAGEM;Beto\n", d)
    with m.begin() as c:
        c.execute(update(banco.usuarios).where(banco.usuarios.c.nome == "Beto").values(ativo=False))
    texto, _ = com_vendedor("BELO HORIZONTE;Ana\n", d)
    assert "1 cidades da área ficaram sem vendedor" in texto, texto
    usuarios.criar(m, "ana2", "vendedor", "ANÁ", "senha-da-ana2")
    texto, cargas = com_vendedor("BELO HORIZONTE;Ana\n", d)
    assert "mesmo nome" in texto and cargas == 2, texto
