"""Licitações de MG com proposta aberta, pela API pública de consulta do PNCP (sem chave).

Uso: python painel/licitacoes.py saida/licitacoes.json
O filtro lê o texto do objeto: confira o edital antes de agir.
"""
import http.client
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

URL = "https://pncp.gov.br/api/consulta/v1/contratacoes/proposta"
MODALIDADES = (4, 5, 6, 7, 8)  # concorrência, pregão e dispensa
VEICULO = re.compile(r"\b(CAMINHAO|CAMINHOES|CAMINHONETES?|FURGAO|FURGOES|VAN|VANS|CHASSI[- ]CABINE|VEICULOS?( AUTOMOTOR(ES)?)?,?( TIPO)? UTILITARIOS?(?! ESPORTIV))\b")
NAO_INTERESSA = re.compile(r"\b(PECAS?|MANUTENCAO|PNEUS?|COMBUSTIVE(L|IS)|SEGUROS?|LAVAGEM|TRANSPORTE ESCOLAR|FRETES?|FRETAMENTO|BORRACHARIA|LUBRIFICANTES?|SEMINOVOS?|USADOS?"
                           r"|COM (OPERADOR|MOTORISTA|CONDUTOR)|PATRULHAS? MECANIZADAS?|MAQUINAS PESADAS|CACAMBAS? ESTACIONARIAS?)\b"
                           r"|SERVICOS?( CONTINUOS)? DE TRANSPORTE|EMPRESA[^.]{0,60}? (PARA|DE) TRANSPORTE")
# ambulância não conta, mas um edital que também compra van ou picape conta
AMBULANCIA = re.compile(r"\bAMBULANCIAS?( (DE |DO )?TIPO( [A-D])?)?( FURGAO| VAN)?")


# em compra de veículo novo, manutenção, garantia e transporte escolar são condição ou uso, não o objeto
NOVO = re.compile(r"\b(ZERO|0) ?(KM|QUILOMETROS?)\b|\b(CAMINHAO|CAMINHOES|VAN|VANS|FURGAO|FURGOES|VEICULOS?)( [A-Z]+)? NOV[OA]S?\b")
ACESSORIO = re.compile(r"\b(MANUTENCAO|TRANSPORTE ESCOLAR|(NAO|VEDAD[OA]S?)[^.;]{0,30}(SEMINOVOS?|USADOS?)|SEGUROS?)\b")
ELETRICO_PARTE = re.compile(r"\b(VIDROS?|TRAVAS?|DIRECAO|RETROVISOR(ES)?|PARTIDA|SISTEMAS?|INSTALACAO|INSTALACOES|REDES?|MATERIA(L|IS))( E)?( [A-Z]+)? ELETRIC[OA]S?\b")
FALHAS_DE_LEITURA = (OSError, ValueError, http.client.HTTPException)


def _sem_acento(texto):
    return unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().upper()


def classificar(objeto):
    """'Compra', 'Locação' ou None quando o edital não é de veículo que a JAC possa fornecer."""
    t = AMBULANCIA.sub(" ", _sem_acento(objeto))
    if NOVO.search(t):
        t = ACESSORIO.sub(" ", t)
    if not VEICULO.search(t) or NAO_INTERESSA.search(t):
        return None
    return "Locação" if re.search(r"\bLOCACAO\b", t) else "Compra"


def _ler(url, abrir, tentativas, pausa):
    for tentativa in range(tentativas):
        time.sleep(pausa * (1 + tentativa * 10))
        try:
            req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "coletor-licitacoes/1.0"})
            with abrir(req, timeout=60) as r:
                corpo = r.read()
            if not corpo:
                return {"data": []}  # 204: nenhum edital aberto
            resposta = json.loads(corpo)
            if not isinstance(resposta, dict) or not isinstance(resposta.get("data"), list):
                raise ValueError("resposta fora do formato")
            return resposta
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or tentativa + 1 == tentativas:
                raise
        except FALHAS_DE_LEITURA:
            if tentativa + 1 == tentativas:
                raise


def coletar(ate, uf="MG", abrir=urllib.request.urlopen, pausa=0.5, tentativas=4):
    editais, falhas = {}, []
    for modalidade in MODALIDADES:
        pagina = 1
        while True:
            q = urllib.parse.urlencode({"dataFinal": ate.replace("-", ""), "uf": uf, "codigoModalidadeContratacao": modalidade,
                                        "pagina": pagina, "tamanhoPagina": 50})
            try:
                resposta = _ler(f"{URL}?{q}", abrir, tentativas, pausa)
            except FALHAS_DE_LEITURA as e:
                falhas.append(f"modalidade {modalidade}, página {pagina}: {type(e).__name__}")
                break
            for c in resposta["data"]:
                tipo = classificar(c.get("objetoCompra"))
                unidade, orgao = c.get("unidadeOrgao") or {}, c.get("orgaoEntidade") or {}
                if not tipo or unidade.get("ufSigla") != uf:
                    continue
                editais[c.get("numeroControlePNCP")] = {
                    "orgao": orgao.get("razaoSocial"), "raiz": (orgao.get("cnpj") or "")[:8], "municipio": unidade.get("municipioNome"), "objeto": c.get("objetoCompra"),
                    "tipo": tipo, "eletrico": bool(re.search(r"\bELETRIC[OA]S?\b", ELETRICO_PARTE.sub(" ", _sem_acento(c.get("objetoCompra"))))),
                    "encerra": c.get("dataEncerramentoProposta"), "valor": c.get("valorTotalEstimado"), "modalidade": c.get("modalidadeNome"),
                    "link": f"https://pncp.gov.br/app/editais/{orgao.get('cnpj')}/{c.get('anoCompra')}/{c.get('sequencialCompra')}"}
            if not resposta.get("paginasRestantes"):
                break
            pagina += 1
    return {"coletado": date.today().isoformat(), "uf": uf, "falhas": falhas,
            "editais": sorted(editais.values(), key=lambda x: (x["encerra"] or "9999", x["orgao"] or ""))}


def _juntar(novos, arquivo):
    try:
        antigos = json.loads(Path(arquivo).read_text(encoding="utf-8"))["editais"]
        vistos, agora = {e["link"] for e in novos}, datetime.now().isoformat()
        novos = novos + [e for e in antigos if e["link"] not in vistos and (e.get("encerra") or "9999") >= agora]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass  # sem arquivo anterior aproveitável
    return sorted(novos, key=lambda x: (x.get("encerra") or "9999", x.get("orgao") or ""))


def gravar(dados, arquivo):
    if dados["falhas"] and not dados["editais"]:
        sys.exit("Nada coletado, o arquivo anterior foi mantido. Falhas: " + "; ".join(dados["falhas"]))
    if dados["falhas"]:  # coleta parcial: conserva o que já se sabia e ainda está aberto
        dados = {**dados, "editais": _juntar(dados["editais"], arquivo)}
    Path(arquivo).parent.mkdir(parents=True, exist_ok=True)
    provisorio = Path(f"{arquivo}.novo")  # troca de uma vez: quem está lendo nunca vê arquivo pela metade
    provisorio.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    provisorio.replace(arquivo)


if __name__ == "__main__":
    d = coletar((date.today() + timedelta(days=120)).isoformat())
    gravar(d, sys.argv[1] if len(sys.argv) > 1 else "saida/licitacoes.json")
    print(f"{len(d['editais'])} editais de veículos em {d['uf']}; {len(d['falhas'])} falhas")
