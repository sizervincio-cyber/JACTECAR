"""Base de produtos JAC. A versão com argumentação comercial é privada; sem ela, vale a pública, com exemplos."""
import json
from pathlib import Path

PASTA = Path(__file__).parent


def infojac():
    interno = PASTA / "infojac.json"
    return json.loads((interno if interno.exists() else PASTA / "infojac_publico.json").read_text(encoding="utf-8"))
