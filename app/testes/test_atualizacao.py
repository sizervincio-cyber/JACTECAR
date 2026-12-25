"""Licitações se atualizam em segundo plano quando o sistema é aberto."""
import json
import threading
from datetime import date

from app.servidor import atualizacao


def coleta(editais, falhas=()):
    return {"coletado": date.today().isoformat(), "uf": "MG", "falhas": list(falhas), "editais": editais}


def esperar():
    for t in threading.enumerate():
        if t.name == "licitacoes":
            t.join(5)


def test_arquivo_velho_e_renovado_sem_travar_quem_abriu(tmp_path):
    arq = tmp_path / "l.json"
    arq.write_text(json.dumps({"coletado": "2000-01-01", "uf": "MG", "falhas": [], "editais": []}))
    libera = threading.Event()

    def lenta(ate):
        libera.wait(5)
        return coleta([{"orgao": "x"}])

    a = atualizacao.Atualizador(arq, coletar=lenta)
    assert a.ao_abrir() is True  # voltou antes de a coleta terminar
    assert a.ao_abrir() is True  # segue em curso, sem segunda coleta
    assert sum(t.name == "licitacoes" for t in threading.enumerate()) == 1
    libera.set()
    esperar()
    assert json.loads(arq.read_text())["editais"] == [{"orgao": "x"}]
    assert a.ao_abrir() is False


def test_coleta_de_hoje_completa_nao_consulta_de_novo(tmp_path):
    arq = tmp_path / "l.json"
    arq.write_text(json.dumps(coleta([])))
    assert atualizacao.Atualizador(arq, coletar=lambda ate: 1 / 0).ao_abrir() is False


def test_falha_mantem_o_anterior_e_so_tenta_de_novo_depois_de_uma_hora(tmp_path):
    arq = tmp_path / "l.json"
    arq.write_text("anterior ilegível")
    chamadas, relogio = [], [0.0]

    def falha(ate):
        chamadas.append(1)
        return coleta([], ["4"])

    a = atualizacao.Atualizador(arq, coletar=falha, relogio=lambda: relogio[0])
    a.ao_abrir(); esperar(); a.ao_abrir(); esperar()
    assert len(chamadas) == 1 and arq.read_text() == "anterior ilegível"
    relogio[0] = 3601
    a.ao_abrir(); esperar()
    assert len(chamadas) == 2


def test_abrir_o_painel_dispara_e_avisa(motor, entrar, monkeypatch):
    from app.servidor import importar, paginas

    from .test_painel import com_painel

    importar.gravar(motor, com_painel())

    monkeypatch.setattr(atualizacao.Atualizador, "ao_abrir", lambda self: True)
    monkeypatch.delenv("LICITACOES_AUTO", raising=False)
    visto = {}
    monkeypatch.setattr(paginas, "painel", lambda dados, u, v, atualizando=False, *_: visto.update(a=atualizando) or "ok")
    assert entrar("dir").get("/").text == "ok" and visto == {"a": True}
