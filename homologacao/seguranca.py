"""Trava de publicação: recusa o que não pode ir para um repositório e um site públicos.

    python -m homologacao.seguranca            # arquivos do Git e site/
    python -m homologacao.seguranca --reais saida/inteligencia_jac.html   # na máquina com a base real: compara nomes
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PROIBIDOS = re.compile(r"(\.(xlsx?|db|sqlite|env|pem|key|zip)|(^|/)\.env.*|(^|/)(saida|site|engineering)/.*|territorio_tecar\.txt|"
                       r"referencia_modelos\.csv|grupos_concessionarias\.json|(^|/)infojac\.json|piloto\.py|INFOJAC\.md|ACESSOS\.txt|cache_.*\.json)$", re.I)
PADROES = {
    "CNPJ": re.compile(r"(?<!\d)\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}(?!\d)|(?<![\d.])(?!0{14})\d{14}(?![\d.])"),
    "CPF": re.compile(r"(?i)cpf\W{1,4}\d{11}(?!\d)|(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)"),
    "telefone": re.compile(r"(?<!\d)[1-9]\d 9\d{4}-\d{4}(?!\d)|(?:tel:|wa\.me/|\+)55\d{10,11}|\(\d{2}\) ?(?!0000)\d{4,5}-?\d{4}"),
    "e-mail": re.compile(r"[\w.+-]+@(?!users\.noreply|anthropic)[\w-]+\.(?:com|br|net|org|io|app|dev)\b"),
    "chave": re.compile(r"AIza[\w-]{30,}|xox[abp]-[\w-]{10,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|sk-[\w-]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY|eyJ[\w-]{15,}\.eyJ"),
    "endereço de servidor": re.compile(r"(?<![\d.])(?!127\.0\.0\.1|0\.0\.0\.0)(?:\d{1,3}\.){3}\d{1,3}(?![\d.])"),
    "banco com senha": re.compile(r"postgres(?:ql)?(?:\+\w+)?://(?!usuario:senha@)[^\s:@/]+:[^\s@]+@"),
}
PUBLICAS = {"homologacao/municipios.json"}  # 90 maiores cidades de MG, dado do IBGE
IGNORAR = {"painel/malha_mg.json", "painel/municipios_ibge.json", "app/web/package-lock.json", "homologacao/seguranca.py"}
TEXTO = {".py", ".js", ".ts", ".vue", ".html", ".css", ".json", ".md", ".txt", ".yml", ""}  # o resto é recusado


def do_git():
    r = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=RAIZ, capture_output=True, text=True, check=True)
    return r.stdout.splitlines()


def verificar(arquivos, nomes=(), cidades=(), codigos=()):
    achados = []
    for nome in arquivos:
        if PROIBIDOS.search(nome) and not nome.startswith("site/"):
            achados.append(f"{nome}: arquivo que não pode ser publicado")
        if Path(nome).suffix.lower() not in TEXTO:
            achados.append(f"{nome}: tipo de arquivo não permitido")
            continue
        if nome in IGNORAR:
            continue
        texto = (RAIZ / nome).read_text(encoding="utf-8", errors="replace")
        # raízes fictícias começam com 90 e nunca saem com 14 dígitos
        achados += [f"{nome}: {tipo}" for tipo, p in PADROES.items() if p.search(texto)]
        if nomes:
            alto = texto.upper()
            n = sum(x in alto for x in nomes)
            if n:
                achados.append(f"{nome}: {n} nome(s) da base real")
        if cidades and nome not in PUBLICAS:
            alto = texto.upper()
            n = sum(c in alto for c in cidades)
            if n > len(cidades) * .5 and not nome.startswith("site/"):  # no site, o mapa público traz todas as cidades
                achados.append(f"{nome}: traz a lista de cidades do contrato")
        if codigos and any(x in codigos for x in re.findall(r"(?<![\d.])\d{8}(?:\d{2,3})?(?![\d.])", texto)):
            achados.append(f"{nome}: telefone da base real")
    return achados


def site(*reais):
    achados, pasta = [], RAIZ / "site"
    paginas = sorted(pasta.glob("*.html"))
    if len(paginas) < 5:
        return ["site/: faltam páginas"]
    for p in paginas:
        t = p.read_text(encoding="utf-8")
        for exige in ("DADOS SIMULADOS", "noindex", "connect-src 'none'", 'id="hml-versao"'):
            if exige not in t:
                achados.append(f"site/{p.name}: falta {exige}")
        d = json.loads(t.split("const D=", 1)[1].split(";\n", 1)[0])
        if any(n and "SIMULADA" not in n for n in d["clientes"]):
            achados.append(f"site/{p.name}: cliente sem a marca SIMULADA")
        if any(not m.startswith("MARCA ") for m in d["dims"]["marca"]):
            achados.append(f"site/{p.name}: marca real com número fictício")
        if re.search(r"<(?:script|link|img|iframe)[^>]+(?:src|href)=[\"']?(?:https?:)?//", t):
            achados.append(f"site/{p.name}: recurso externo")
    return achados + verificar([f"site/{x.relative_to(pasta)}" for x in pasta.rglob("*") if x.is_file() and x.name != ".nojekyll"], *reais)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--reais")
    a.add_argument("--cidades")
    a.add_argument("--sem-site", action="store_true")
    op = a.parse_args()
    reais = ()
    if op.reais:
        d = json.loads(Path(op.reais).read_text(encoding="utf-8").split("const D=", 1)[1].split(";\n", 1)[0])
        socios = {str(s) for i in d["clientesInfo"] for s in (i or {}).get("socios") or []}
        fones = {re.sub(r"\D", "", (i or {}).get("tel") or "") for i in d["clientesInfo"]}
        lista = RAIZ / "painel" / "territorio_tecar.txt" if not op.cidades else Path(op.cidades)
        cidades = [x.strip().upper() for x in lista.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]
        nomes = {x.upper() for x in [*d["clientes"], *d["dims"]["conc"], *socios] if x and len(x) > 9} - {"NÃO INFORMADO", "FATURADO PELA MONTADORA"}
        reais = (nomes, cidades, {f for f in fones if len(f) >= 10})
    achados = verificar(do_git(), *reais) + ([] if op.sem_site else site(*reais))
    print("\n".join(achados) or "Publicação liberada: nenhum dado real, credencial ou arquivo privado.")
    sys.exit(bool(achados))


if __name__ == "__main__":
    main()
