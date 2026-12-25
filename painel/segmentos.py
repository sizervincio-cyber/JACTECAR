"""Segmentos de cliente pela atividade econômica principal (CNAE). Mudou a lista? Mude só aqui."""
SEM_CADASTRO, OUTROS, PUBLICO = "Sem cadastro", "Serviços e outros", "Órgãos públicos"

# prefixo do CNAE -> segmento; vale o prefixo mais longo
_PREFIXOS = {
    "Transporte de cargas": "493 491 494 50 51 521 525 53 3600602",
    "Transporte de passageiros": "492 495 5111 5112 79",
    "Reboque e socorro": "5229002",
    "Locação de veículos": "771",
    "Locação de máquinas e equipamentos": "773",
    "Construção e obras": "41 42 43 711 5221400",
    "Mineração, concreto e pedras": "05 07 08 0990 23",
    "Material de construção": "4741 4742 4743 4744 4671 4672 4673 4674 4679",
    "Supermercados e varejo de alimentos": "4711 4712 472",
    "Atacado e distribuição": "46",
    "Indústria de alimentos e bebidas": "10 11",
    "Outras indústrias": "12 13 14 15 16 17 18 19 20 21 22 24 25 26 27 28 29 30 31 32 33",
    "Outros varejos": "47",
    "Agronegócio": "01 02 03 1065 1066 4611 462 4661 4683 4692 4771704 2013 75",
    "Combustíveis, gás e produtos perigosos": "06 091 2092 4681 4682 4684299 4731 4732 4784 4930203 352 1921 1922 193",
    PUBLICO: "84",
    "Resíduos e saneamento": "36 37 38 39 4687",
    "Veículos, peças e oficinas": "45 2212",
    "Energia e telecom": "351 353 61 4221",
    "Saúde": "86 87 655",
    "Bancos e arrendamento": "641 642 643 644",
}
SEGMENTOS = (*_PREFIXOS, OUTROS, SEM_CADASTRO)
_REGRAS = {p: s for s, ps in _PREFIXOS.items() for p in ps.split()}


def classificar(cnae, publico=False):
    if publico:
        return PUBLICO
    codigo = "".join(c for c in str(cnae or "") if c.isdigit())
    if not codigo:
        return SEM_CADASTRO
    return next((_REGRAS[codigo[:n]] for n in range(len(codigo), 1, -1) if codigo[:n] in _REGRAS), OUTROS)
