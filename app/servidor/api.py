"""API do sistema. O que cada perfil enxerga é decidido aqui, no servidor."""
import json
import os
import secrets
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import Cookie, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, insert, select, update

from painel import produtos, segmentos

from . import atualizacao, banco, paginas
from .seguranca import confere, gerar_hash, hash_token

RAIZ = Path(__file__).resolve().parents[2]
TIPOS = ("contato", "visita", "proposta", "ganho", "perda")
HASH_FALSO = gerar_hash("x")  # login inexistente gasta o mesmo tempo que senha errada


class Login(BaseModel):
    login: str = Field(max_length=60)
    senha: str = Field(max_length=200)


class Atividade(BaseModel):
    tipo: str
    motivo: str | None = Field(default=None, max_length=120)
    nota: str | None = Field(default=None, max_length=1000)


class Correcao(BaseModel):
    segmento: str | None = Field(max_length=60)
    motivo: str = Field(max_length=200)


class Atribuicao(BaseModel):
    cidade: str
    vendedor_id: int | None


def responsavel(c, cliente):
    """Quem atende: na rua, o vendedor da cidade; nas carteiras especiais, o vendedor da carteira."""
    U, T = banco.usuarios, banco.territorio
    q = select(U.c.nome).where(U.c.papel == "vendedor", U.c.ativo, U.c.carteira == cliente["segmento"]).order_by(U.c.id)
    if cliente["segmento"] == "rua":
        q = q.join(T, T.c.vendedor_id == U.c.id).where(T.c.cidade == cliente["cidade"])
    return ", ".join(c.scalars(q)) or None


def criar_app(motor=None):
    motor = motor or banco.conectar()
    licitacoes = atualizacao.Atualizador(RAIZ / "saida" / "licitacoes.json")
    app = FastAPI(title="JAC Market Intelligence", docs_url=None, redoc_url=None, openapi_url=None)
    U, S, C, T, A = banco.usuarios, banco.sessoes, banco.clientes, banco.territorio, banco.atividades
    seguro = os.environ.get("COOKIE_SEGURO") == "1"

    @app.middleware("http")
    async def protecao(req: Request, seguir):
        # pedido que altera dados precisa vir da própria tela (barra envio a partir de outro site)
        if req.method in ("POST", "PUT", "DELETE") and req.headers.get("x-requisicao") != "jac":
            return JSONResponse({"detail": "Requisição recusada."}, 403)
        r = await seguir(req)
        r.headers.setdefault("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["Referrer-Policy"] = "no-referrer"
        if req.url.path.startswith("/api") or req.url.path == "/":
            r.headers["Cache-Control"] = "no-store"
        return r

    def eu(sessao: str | None = Cookie(default=None)):
        with motor.connect() as c:
            u = sessao and c.execute(select(U.c.id, U.c.nome, U.c.papel, U.c.carteira).join(S, S.c.usuario_id == U.c.id).where(
                S.c.token_hash == hash_token(sessao), S.c.expira > datetime.now(), U.c.ativo)).mappings().first()
        if not u:
            raise HTTPException(401, "Entre novamente.")
        return dict(u)

    def gestao(u=Depends(eu)):
        if u["papel"] == "vendedor":
            raise HTTPException(403, "Só gestor e diretor.")
        return u

    def visiveis(u):
        """Vendedor de rua: clientes de rua das cidades dele. Licitação e corporativo: o segmento na área toda."""
        q = select(C).where(C.c.na_carga, C.c.na_area)
        if u["papel"] == "vendedor":
            q = q.where(C.c.segmento == u["carteira"])
            if u["carteira"] == "rua":
                q = q.where(C.c.cidade.in_(select(T.c.cidade).where(T.c.vendedor_id == u["id"])))
        return q

    def cliente_de(c, u, raiz):
        x = c.execute(visiveis(u).where(C.c.raiz == raiz)).mappings().first()
        if not x:  # mesma resposta para inexistente e para carteira alheia
            raise HTTPException(404, "Cliente não encontrado na sua carteira.")
        return dict(x)

    def resumo(x):
        return {k: x[k] for k in ("raiz", "nome", "cidade", "score", "faixa", "acao", "oferta", "unidades", "ciclo", "dias", "sinais")}

    @app.post("/api/entrar")
    def entrar(d: Login, resposta: Response):
        with motor.begin() as c:
            u = c.execute(select(U).where(U.c.login == d.login.strip().lower())).mappings().first()
            agora = datetime.now()
            if u and u["bloqueado_ate"] and u["bloqueado_ate"] > agora:
                raise HTTPException(429, "Muitas tentativas. Aguarde 15 minutos.")
            ok = confere(d.senha, u["senha"] if u else HASH_FALSO)
            if u and not ok:
                falhas = u["falhas"] + 1
                c.execute(update(U).where(U.c.id == u["id"]).values(
                    falhas=falhas % 5, bloqueado_ate=agora + timedelta(minutes=15) if falhas >= 5 else None))
        if not (u and ok and u["ativo"]):
            raise HTTPException(401, "Login ou senha incorretos.")
        token = secrets.token_urlsafe(32)
        with motor.begin() as c:
            c.execute(update(U).where(U.c.id == u["id"]).values(falhas=0, bloqueado_ate=None))
            c.execute(delete(S).where(S.c.expira < datetime.now()))
            c.execute(insert(S).values(token_hash=hash_token(token), usuario_id=u["id"], expira=datetime.now() + timedelta(hours=10)))
        resposta.set_cookie("sessao", token, httponly=True, samesite="strict", secure=seguro, max_age=36000)
        return {"nome": u["nome"], "papel": u["papel"]}

    @app.post("/api/sair")
    def sair(resposta: Response, sessao: str | None = Cookie(default=None)):
        if sessao:
            with motor.begin() as c:
                c.execute(delete(S).where(S.c.token_hash == hash_token(sessao)))
        resposta.delete_cookie("sessao")
        return {}

    @app.get("/api/eu")
    def quem(u=Depends(eu)):
        with motor.connect() as c:
            carga = c.execute(select(banco.cargas.c.referencia).order_by(banco.cargas.c.id.desc())).scalar()
        return {**u, "referencia": carga}

    @app.get("/api/mesa")
    def mesa(u=Depends(eu)):
        with motor.connect() as c:
            linhas = [dict(x) for x in c.execute(visiveis(u).order_by(C.c.score.desc(), C.c.unidades.desc())).mappings()]
            recentes = set(c.scalars(select(A.c.raiz).where(A.c.quando > datetime.utcnow() - timedelta(days=30))))

        livres = [x for x in linhas if (u["papel"] == "vendedor" or x["segmento"] == "rua") and x["raiz"] not in recentes]
        livres.sort(key=lambda x: x["acao"] != "Visitar agora")  # ordenação estável: mantém a nota dentro de cada grupo
        return {"total": len(linhas), "fortes": sum(x["faixa"].startswith("A") for x in linhas),
                "visitar": [resumo(x) for x in livres[:5]]}

    @app.get("/api/carteira")
    def carteira(q: str = "", faixa: str = "", cidade: str = "", pagina: int = 0, u=Depends(eu)):
        s = visiveis(u)
        if q:
            s = s.where(C.c.nome.contains(q.upper()[:80], autoescape=True))
        if faixa:
            s = s.where(C.c.faixa == faixa)
        if cidade:
            s = s.where(C.c.cidade == cidade)
        with motor.connect() as c:
            total = c.scalar(select(func.count()).select_from(s.subquery()))
            itens = c.execute(s.order_by(C.c.score.desc(), C.c.unidades.desc(), C.c.raiz).limit(30).offset(max(0, pagina) * 30)).mappings()
            cidades = sorted(set(c.scalars(select(visiveis(u).subquery().c.cidade))))
            return {"total": total, "itens": [resumo(x) for x in itens], "cidades": cidades}

    @app.get("/api/clientes/{raiz}")
    def dossie(raiz: str, u=Depends(eu)):
        info = produtos.infojac()
        fichas = {m["nome"]: m for m in info["modelos"]}
        with motor.begin() as c:
            x = cliente_de(c, u, raiz)
            hist = c.execute(select(A.c.tipo, A.c.motivo, A.c.nota, A.c.quando, U.c.nome.label("autor"))
                             .join(U, U.c.id == A.c.usuario_id).where(A.c.raiz == raiz).order_by(A.c.id.desc())).mappings().all()
            dono = responsavel(c, x)
            c.execute(insert(banco.acessos).values(usuario_id=u["id"], acao="abriu dossiê", alvo=raiz))
        ofertas = {o for o in [x["oferta"], *[f["oferta"] for f in x["frota"]]] if o}
        return {**resumo(x), "cadastro": x["cadastro"], "frota": x["frota"], "historico": [dict(h) for h in hist], "responsavel": dono,
                "fichas": {o: fichas.get({"E-JV (van)": "E-JV5.5"}.get(o, o)) for o in ofertas}}

    @app.post("/api/clientes/{raiz}/atividades")
    def registrar(raiz: str, d: Atividade, u=Depends(eu)):
        if d.tipo not in TIPOS:
            raise HTTPException(422, "Tipo inválido.")
        if d.tipo == "perda" and not (d.motivo or "").strip():
            raise HTTPException(422, "Informe o motivo da perda.")
        with motor.begin() as c:
            cliente_de(c, u, raiz)
            c.execute(insert(A).values(raiz=raiz, usuario_id=u["id"], tipo=d.tipo, motivo=d.motivo, nota=d.nota,
                                       quando=datetime.utcnow()))
        return {}

    @app.get("/api/clientes/{raiz}/segmento")
    def ver_segmento(raiz: str, u=Depends(eu)):
        K = banco.correcoes
        with motor.connect() as c:
            cliente_de(c, u, raiz)
            h = c.execute(select(K.c.segmento, K.c.motivo, K.c.quando, U.c.nome.label("autor"))
                          .join(U, U.c.id == K.c.usuario_id).where(K.c.raiz == raiz).order_by(K.c.id.desc())).mappings().all()
        return {"corrigido": h[0]["segmento"] if h else None, "historico": [dict(x) for x in h]}

    @app.put("/api/clientes/{raiz}/segmento")
    def corrigir_segmento(raiz: str, d: Correcao, u=Depends(eu)):
        if d.segmento is not None and d.segmento not in segmentos.SEGMENTOS:
            raise HTTPException(422, "Segmento fora da lista.")
        if not d.motivo.strip():
            raise HTTPException(422, "Informe o motivo da correção.")
        with motor.begin() as c:
            cliente_de(c, u, raiz)
            K = banco.correcoes
            atual = c.scalar(select(K.c.segmento).where(K.c.raiz == raiz).order_by(K.c.id.desc()).limit(1))
            if d.segmento == atual:
                raise HTTPException(422, "O cliente já está neste segmento.")
            c.execute(insert(banco.correcoes).values(raiz=raiz, usuario_id=u["id"], segmento=d.segmento, motivo=d.motivo.strip(),
                                                     quando=datetime.utcnow()))
        return {}

    @app.get("/api/funil")
    def funil(dias: int = 90, u=Depends(eu)):
        desde = datetime.utcnow() - timedelta(days=max(1, min(dias, 3650)))
        base = select(A.c.tipo, A.c.raiz, A.c.motivo, A.c.usuario_id).where(A.c.quando >= desde)
        if u["papel"] == "vendedor":
            base = base.where(A.c.usuario_id == u["id"])
        with motor.connect() as c:
            linhas = c.execute(base).all()
            nomes = dict(c.execute(select(U.c.id, U.c.nome)).all())
        contar = lambda ls: {t: len({x.raiz for x in ls if x.tipo == t}) for t in TIPOS}
        motivos = {}
        for x in linhas:
            if x.tipo == "perda":
                motivos[x.motivo] = motivos.get(x.motivo, 0) + 1
        return {"etapas": contar(linhas), "motivos": sorted(motivos.items(), key=lambda m: -m[1]),
                "vendedores": [{"nome": nomes[i], **contar([x for x in linhas if x.usuario_id == i])}
                               for i in sorted({x.usuario_id for x in linhas})]}

    @app.get("/api/territorio")
    def ver_territorio(u=Depends(gestao)):
        with motor.connect() as c:
            return {"vendedores": [dict(x) for x in c.execute(select(U.c.id, U.c.nome).where(U.c.papel == "vendedor", U.c.carteira == "rua", U.c.ativo)).mappings()],
                    "cidades": [dict(x) for x in c.execute(
                        select(C.c.cidade, func.count().label("clientes"), T.c.vendedor_id)
                        .outerjoin(T, T.c.cidade == C.c.cidade).where(C.c.na_area, C.c.na_carga, C.c.segmento == "rua")
                        .group_by(C.c.cidade, T.c.vendedor_id).order_by(func.count().desc())).mappings()]}

    @app.put("/api/territorio")
    def atribuir(d: Atribuicao, u=Depends(gestao)):
        with motor.begin() as c:
            if d.vendedor_id and not c.scalar(select(U.c.id).where(U.c.id == d.vendedor_id, U.c.papel == "vendedor", U.c.carteira == "rua")):
                raise HTTPException(422, "Vendedor inválido.")
            c.execute(delete(T).where(T.c.cidade == d.cidade))
            c.execute(insert(T).values(cidade=d.cidade, vendedor_id=d.vendedor_id))
            c.execute(insert(banco.acessos).values(usuario_id=u["id"], acao="mudou território", alvo=d.cidade[:40]))
        return {}

    @app.get("/", response_class=HTMLResponse)
    def inicio(sessao: str | None = Cookie(default=None)):
        try:
            u = eu(sessao)
        except HTTPException:
            return HTMLResponse(paginas.ENTRADA)
        with motor.connect() as c:
            guardado = c.scalar(select(banco.painel.c.dados))
            if not guardado:
                return HTMLResponse(paginas.SEM_CARGA)
            K = banco.correcoes
            correcoes = dict(c.execute(select(K.c.raiz, K.c.segmento).where(
                K.c.segmento.is_not(None), K.c.id.in_(select(func.max(K.c.id)).group_by(K.c.raiz)))).all())
            visiveis_ = None if u["papel"] != "vendedor" else set(c.scalars(select(visiveis(u).subquery().c.raiz)))
        atualizando = os.environ.get("LICITACOES_AUTO", "1") != "0" and licitacoes.ao_abrir()
        return HTMLResponse(paginas.painel(json.loads(guardado), u, visiveis_, atualizando, correcoes),
                            headers={"Content-Security-Policy": paginas.CSP_PAINEL})

    app.mount("/estatico", StaticFiles(directory=paginas.ESTATICO), name="estatico")
    dist = RAIZ / "app" / "web" / "dist"
    if dist.exists():  # versão enxuta para o celular em campo
        app.mount("/campo", StaticFiles(directory=dist, html=True), name="campo")
    return app
