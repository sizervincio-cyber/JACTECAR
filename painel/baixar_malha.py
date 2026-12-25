"""Baixa do IBGE a malha e os nomes dos municípios de Minas Gerais (dados públicos, nada é enviado)."""
import gzip
import json
import urllib.request
from pathlib import Path

API = "https://servicodados.ibge.gov.br/api"
FONTES = {
    "malha_mg.json": API + "/v3/malhas/estados/31?formato=application/vnd.geo%2Bjson&intrarregiao=municipio&qualidade=minima",
    "municipios_ibge.json": API + "/v1/localidades/estados/31/municipios",
}

for nome, url in FONTES.items():
    with urllib.request.urlopen(url, timeout=60) as r:
        corpo = r.read()
    if corpo[:2] == b"\x1f\x8b":
        corpo = gzip.decompress(corpo)
    json.loads(corpo)  # só grava se for JSON válido
    Path(__file__).with_name(nome).write_bytes(corpo)
    print(nome, len(corpo), "bytes")
