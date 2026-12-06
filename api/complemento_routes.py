"""Endpoints complementares da Issue #50: readiness, métricas de cache, sessões/listas e exportação."""

import json
import logging
from typing import Annotated, Any, Literal

from elasticsearch.exceptions import ApiError, NotFoundError, TransportError
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response, status
from pydantic import BaseModel, Field, StringConstraints

from api.auth.dependencies import (
    MENSAGEM_NAO_AUTENTICADO,
    MENSAGEM_SEM_PERMISSAO,
    exigir_perfis,
)
from api.auth.models import UsuarioAutenticado
from api.cache import CacheConsultas
from api.elasticsearch_client import obter_cliente_elasticsearch
from api.exportacao import (
    LimiteExportacaoExcedidoError,
    ListaExportacaoVaziaError,
    PermissaoGabaritoNegadaError,
    gerar_exportacao_json,
    gerar_exportacao_pdf,
)
from api.redis_client import obter_cliente_redis, obter_config_redis, verificar_redis
from api.routes import (
    MENSAGEM_ES_INDISPONIVEL,
    MENSAGEM_QUESTAO_NAO_ENCONTRADA,
    PADRAO_QUESTAO_ID,
    _tratar_erro_elasticsearch,
)
from api.schemas import ErroResponse, QuestaoSchema
from api.sessoes import (
    AcessoNegadoSessaoError,
    EstadoSessaoLista,
    GerenciadorSessoesLista,
    LimiteListaExcedidoError,
    QuestaoNaoEstaNaListaError,
    RedisIndisponivelError,
    SessaoInvalidaError,
    SessaoNaoEncontradaError,
)
from consumer.indexacao import INDICE_QUESTOES

logger = logging.getLogger(__name__)

QuestaoIdValido = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=3,
        max_length=128,
        pattern=PADRAO_QUESTAO_ID,
    ),
]

complemento_router = APIRouter()


class StatusDependenciaResponse(BaseModel):
    status: Literal["ok", "unavailable"]


class ReadinessDependenciasResponse(BaseModel):
    elasticsearch: StatusDependenciaResponse
    redis: StatusDependenciaResponse


class ReadinessResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str = "enade-api"
    dependencies: ReadinessDependenciasResponse


class MetricasCacheResponse(BaseModel):
    habilitado: bool
    hits: int = Field(ge=0)
    misses: int = Field(ge=0)
    bypass_errors: int = Field(ge=0)
    invalidations: int = Field(ge=0)
    hit_rate: float = Field(ge=0.0, le=1.0)
    ttl_busca_segundos: int = Field(ge=1)
    ttl_questao_segundos: int = Field(ge=1)
    ttl_estatisticas_segundos: int = Field(ge=1)


class InvalidarCacheRequest(BaseModel):
    questao_id: QuestaoIdValido | None = Field(
        default=None,
        description="Quando informado, remove a questão específica e avança a versão do cache.",
    )


class InvalidarCacheResponse(BaseModel):
    invalidado: bool
    escopo: Literal["questao", "global"]
    novo_epoch: int = Field(ge=0)


class SessaoListaResponse(BaseModel):
    session_id: str
    usuario: str
    total: int = Field(ge=0)
    limite_itens: int = Field(ge=1)
    ttl_segundos: int = Field(ge=1)
    criada_em: str
    atualizada_em: str
    questoes: list[str]
    itens: list[QuestaoSchema] | None = Field(
        default=None,
        exclude_if=lambda valor: valor is None,
    )


class AdicionarQuestaoListaRequest(BaseModel):
    questao_id: QuestaoIdValido = Field(
        description="Identificador canônico da questão a adicionar na lista."
    )
    session_id: str | None = Field(
        default=None,
        description="Identificador opcional de sessão existente pertencente ao usuário.",
    )


class AdicionarQuestaoListaResponse(SessaoListaResponse):
    adicionada: bool = Field(
        description="Indica se a questão foi inserida agora (`false` quando já estava na lista)."
    )


class ExportarQuestoesRequest(BaseModel):
    questao_ids: list[QuestaoIdValido] | None = Field(
        default=None,
        description="Lista explícita de IDs de questões (quando omitida, usa a lista persistida da sessão).",
    )
    session_id: str | None = Field(
        default=None,
        description="Identificador opcional de sessão pertencente ao usuário autenticado.",
    )
    incluir_gabarito: bool | None = Field(
        default=None,
        description="Se inclui gabarito oficial (permitido apenas para perfil `professor`).",
    )


def _obter_cache(request: Request) -> CacheConsultas:
    cache = getattr(request.app.state, "cache_consultas", None)
    if cache is None:
        cache = CacheConsultas(
            obter_cliente_redis(request),
            obter_config_redis(request),
        )
        request.app.state.cache_consultas = cache
    return cache


def _obter_gerenciador_sessoes(request: Request) -> GerenciadorSessoesLista:
    gerenciador = getattr(request.app.state, "sessoes_manager", None)
    if gerenciador is None:
        gerenciador = GerenciadorSessoesLista(
            obter_cliente_redis(request),
            obter_config_redis(request),
        )
        request.app.state.sessoes_manager = gerenciador
    return gerenciador


def _verificar_elasticsearch(cliente_es: Any) -> bool:
    if cliente_es is None:
        return False
    try:
        if cliente_es.ping():
            return True
    except Exception as erro:
        logger.warning(
            "Ping raiz do Elasticsearch falhou | erro=%s",
            type(erro).__name__,
        )
        return False

    # Contas de menor privilégio (ex.: svc_api com role enade_api_reader) não têm
    # permissão de cluster para HEAD /, mas possuem permissão read em enade-questoes.
    count_fn = getattr(cliente_es, "count", None)
    if callable(count_fn):
        try:
            count_fn(index=INDICE_QUESTOES)
            return True
        except Exception as erro:
            logger.warning(
                "Verificação de prontidão no índice %s falhou | erro=%s",
                INDICE_QUESTOES,
                type(erro).__name__,
            )
    return False


def _traduzir_erro_sessao(erro: Exception) -> HTTPException:
    if isinstance(erro, SessaoInvalidaError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(erro))
    if isinstance(erro, SessaoNaoEncontradaError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(erro))
    if isinstance(erro, AcessoNegadoSessaoError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(erro))
    if isinstance(erro, LimiteListaExcedidoError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(erro))
    if isinstance(erro, QuestaoNaoEstaNaListaError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(erro))
    if isinstance(erro, RedisIndisponivelError):
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(erro))
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Erro interno ao gerenciar sessão.",
    )


def _traduzir_erro_exportacao(erro: Exception) -> HTTPException:
    if isinstance(erro, PermissaoGabaritoNegadaError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(erro))
    if isinstance(erro, (ListaExportacaoVaziaError, LimiteExportacaoExcedidoError)):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(erro))
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Erro interno durante exportação.",
    )


def _buscar_questao_es(cliente_es: Any, questao_id: str) -> QuestaoSchema:
    try:
        resposta = cliente_es.get(index=INDICE_QUESTOES, id=questao_id)
    except NotFoundError as erro:
        body = getattr(erro, "body", None)
        tipo = body.get("error", {}).get("type") if isinstance(body, dict) and isinstance(body.get("error"), dict) else None
        if tipo == "index_not_found_exception":
            raise _tratar_erro_elasticsearch("consulta de questão", erro) from erro
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=MENSAGEM_QUESTAO_NAO_ENCONTRADA,
        ) from erro
    except (TransportError, ApiError) as erro:
        raise _tratar_erro_elasticsearch("consulta de questão", erro) from erro

    if resposta.get("found") is False or not resposta.get("_source"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=MENSAGEM_QUESTAO_NAO_ENCONTRADA,
        )

    source = dict(resposta["_source"])
    source.setdefault("id", resposta.get("_id", questao_id))
    return QuestaoSchema.model_validate(source)


def _estado_para_response(
    estado: EstadoSessaoLista,
    *,
    itens: list[QuestaoSchema] | None = None,
) -> SessaoListaResponse:
    return SessaoListaResponse(
        session_id=estado.session_id,
        usuario=estado.usuario,
        total=len(estado.questoes),
        limite_itens=estado.limite_itens,
        ttl_segundos=estado.ttl_segundos,
        criada_em=estado.criada_em,
        atualizada_em=estado.atualizada_em,
        questoes=estado.questoes,
        itens=itens,
    )


def _carregar_questoes_para_exportacao(
    request: Request,
    cliente_es: Any,
    usuario: UsuarioAutenticado,
    *,
    questao_ids: list[str] | None = None,
    session_id: str | None = None,
) -> list[QuestaoSchema]:
    cfg = obter_config_redis(request)
    if questao_ids is not None and session_id is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Informe 'questao_ids' ou 'session_id', não ambos simultaneamente.",
        )
    if questao_ids is not None:
        # Remove duplicatas preservando ordem
        ids_unicos = list(dict.fromkeys(questao_ids))
    else:
        gerenciador = _obter_gerenciador_sessoes(request)
        try:
            estado = gerenciador.obter_ou_criar_sessao_ativa(usuario, session_id=session_id)
        except Exception as erro:
            raise _traduzir_erro_sessao(erro) from erro
        ids_unicos = estado.questoes

    if not ids_unicos:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A lista de questões para exportação está vazia.",
        )
    if len(ids_unicos) > cfg.exportacao_max_itens:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Limite máximo de {cfg.exportacao_max_itens} questões por exportação excedido.",
        )

    return [_buscar_questao_es(cliente_es, qid) for qid in ids_unicos]


# --- Readiness e Observabilidade ---


@complemento_router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    tags=["Monitoramento"],
    summary="Verifica a prontidão das dependências (Elasticsearch e Redis)",
    description=(
        "Executa verificações leves de conectividade com Elasticsearch e Redis "
        "sem expor credenciais, URLs ou detalhes internos. Retorna HTTP 200 "
        "quando todas as dependências estão acessíveis e HTTP 503 caso contrário."
    ),
    responses={
        503: {
            "model": ReadinessResponse,
            "description": "Uma ou mais dependências (Elasticsearch/Redis) indisponíveis.",
        }
    },
)
def health_ready(
    request: Request,
    response: Response,
    cliente_es: Any = Depends(obter_cliente_elasticsearch),
) -> ReadinessResponse:
    es_ok = _verificar_elasticsearch(cliente_es)
    redis_ok = verificar_redis(obter_cliente_redis(request))
    tudo_ok = es_ok and redis_ok
    if not tudo_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="ok" if tudo_ok else "degraded",
        service="enade-api",
        dependencies=ReadinessDependenciasResponse(
            elasticsearch=StatusDependenciaResponse(status="ok" if es_ok else "unavailable"),
            redis=StatusDependenciaResponse(status="ok" if redis_ok else "unavailable"),
        ),
    )


@complemento_router.get(
    "/api/metricas/cache",
    response_model=MetricasCacheResponse,
    tags=["Monitoramento"],
    summary="Retorna métricas básicas de acertos/erros do cache Redis",
    responses={
        401: {"model": ErroResponse, "description": MENSAGEM_NAO_AUTENTICADO},
        403: {"model": ErroResponse, "description": MENSAGEM_SEM_PERMISSAO},
    },
)
def obter_metricas_cache(
    request: Request,
    _usuario: UsuarioAutenticado = Depends(exigir_perfis("professor")),
) -> MetricasCacheResponse:
    metricas = _obter_cache(request).obter_metricas()
    return MetricasCacheResponse(**metricas.__dict__)


@complemento_router.post(
    "/api/cache/invalidar",
    response_model=InvalidarCacheResponse,
    tags=["Monitoramento"],
    summary="Invalida o cache de consultas (global ou por questão)",
    responses={
        401: {"model": ErroResponse, "description": MENSAGEM_NAO_AUTENTICADO},
        403: {"model": ErroResponse, "description": MENSAGEM_SEM_PERMISSAO},
        503: {"model": ErroResponse, "description": "Cache Redis indisponível ou desabilitado."},
    },
)
def invalidar_cache(
    request: Request,
    payload: InvalidarCacheRequest | None = None,
    _usuario: UsuarioAutenticado = Depends(exigir_perfis("professor")),
) -> InvalidarCacheResponse:
    cache = _obter_cache(request)
    if not cache.habilitado:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Cache Redis indisponível ou desabilitado.",
        )

    questao_id = payload.questao_id if payload else None
    if questao_id:
        novo_epoch = cache.invalidar_questao(questao_id)
        escopo: Literal["questao", "global"] = "questao"
    else:
        novo_epoch = cache.invalidar_tudo()
        escopo = "global"

    if novo_epoch <= 0:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Não foi possível invalidar o cache no Redis.",
        )
    return InvalidarCacheResponse(invalidado=True, escopo=escopo, novo_epoch=novo_epoch)


# --- Sessões e Listas Persistentes ---


@complemento_router.post(
    "/api/sessoes",
    response_model=SessaoListaResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Sessões e Listas"],
    summary="Cria uma nova sessão persistente vinculada ao usuário autenticado",
    responses={
        401: {"model": ErroResponse, "description": MENSAGEM_NAO_AUTENTICADO},
        503: {"model": ErroResponse, "description": "Serviço de sessões indisponível."},
    },
)
def criar_sessao(
    request: Request,
    usuario: UsuarioAutenticado = Depends(exigir_perfis("estudante", "professor")),
) -> SessaoListaResponse:
    gerenciador = _obter_gerenciador_sessoes(request)
    try:
        estado = gerenciador.criar_sessao(usuario)
    except Exception as erro:
        raise _traduzir_erro_sessao(erro) from erro
    return _estado_para_response(estado)


@complemento_router.get(
    "/api/sessoes/{session_id}",
    response_model=SessaoListaResponse,
    tags=["Sessões e Listas"],
    summary="Consulta uma sessão específica pertencente ao usuário autenticado",
    responses={
        401: {"model": ErroResponse, "description": MENSAGEM_NAO_AUTENTICADO},
        403: {"model": ErroResponse, "description": "Acesso negado à sessão de outro usuário."},
        404: {"model": ErroResponse, "description": "Sessão não encontrada ou expirada."},
        503: {"model": ErroResponse, "description": "Serviço de sessões indisponível."},
    },
)
def obter_sessao(
    request: Request,
    session_id: str = Path(description="Identificador aleatório da sessão."),
    usuario: UsuarioAutenticado = Depends(exigir_perfis("estudante", "professor")),
) -> SessaoListaResponse:
    gerenciador = _obter_gerenciador_sessoes(request)
    try:
        estado = gerenciador.obter_sessao(session_id, usuario)
    except Exception as erro:
        raise _traduzir_erro_sessao(erro) from erro
    return _estado_para_response(estado)


@complemento_router.delete(
    "/api/sessoes/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Sessões e Listas"],
    summary="Encerra uma sessão pertencente ao usuário autenticado",
    responses={
        401: {"model": ErroResponse, "description": MENSAGEM_NAO_AUTENTICADO},
        403: {"model": ErroResponse, "description": "Acesso negado à sessão de outro usuário."},
        404: {"model": ErroResponse, "description": "Sessão não encontrada ou expirada."},
        503: {"model": ErroResponse, "description": "Serviço de sessões indisponível."},
    },
)
def encerrar_sessao(
    request: Request,
    session_id: str = Path(description="Identificador aleatório da sessão."),
    usuario: UsuarioAutenticado = Depends(exigir_perfis("estudante", "professor")),
) -> Response:
    gerenciador = _obter_gerenciador_sessoes(request)
    try:
        gerenciador.encerrar_sessao(session_id, usuario)
    except Exception as erro:
        raise _traduzir_erro_sessao(erro) from erro
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@complemento_router.get(
    "/api/lista",
    response_model=SessaoListaResponse,
    tags=["Sessões e Listas"],
    summary="Recupera a lista persistente ativa do usuário autenticado",
    responses={
        401: {"model": ErroResponse, "description": MENSAGEM_NAO_AUTENTICADO},
        403: {"model": ErroResponse, "description": "Acesso negado à sessão solicitada."},
        404: {"model": ErroResponse, "description": "Sessão não encontrada ou expirada."},
        503: {"model": ErroResponse, "description": "Serviço de sessões/busca indisponível."},
    },
)
def obter_lista_usuario(
    request: Request,
    session_id: str | None = Query(default=None, description="Sessão específica opcional."),
    incluir_questoes: bool = Query(
        default=False,
        description="Quando true, retorna também os documentos completos das questões.",
    ),
    cliente_es: Any = Depends(obter_cliente_elasticsearch),
    usuario: UsuarioAutenticado = Depends(exigir_perfis("estudante", "professor")),
) -> SessaoListaResponse:
    gerenciador = _obter_gerenciador_sessoes(request)
    try:
        estado = gerenciador.obter_ou_criar_sessao_ativa(usuario, session_id=session_id)
    except Exception as erro:
        raise _traduzir_erro_sessao(erro) from erro

    itens: list[QuestaoSchema] | None = None
    if incluir_questoes:
        itens = [_buscar_questao_es(cliente_es, qid) for qid in estado.questoes]
    return _estado_para_response(estado, itens=itens)


@complemento_router.post(
    "/api/lista/questoes",
    response_model=AdicionarQuestaoListaResponse,
    tags=["Sessões e Listas"],
    summary="Adiciona uma questão validada à lista persistente do usuário",
    responses={
        401: {"model": ErroResponse, "description": MENSAGEM_NAO_AUTENTICADO},
        403: {"model": ErroResponse, "description": "Acesso negado à sessão solicitada."},
        404: {"model": ErroResponse, "description": MENSAGEM_QUESTAO_NAO_ENCONTRADA},
        422: {"model": ErroResponse, "description": "ID inválido ou limite de itens excedido."},
        503: {"model": ErroResponse, "description": MENSAGEM_ES_INDISPONIVEL},
    },
)
def adicionar_questao_lista(
    request: Request,
    payload: AdicionarQuestaoListaRequest,
    cliente_es: Any = Depends(obter_cliente_elasticsearch),
    usuario: UsuarioAutenticado = Depends(exigir_perfis("estudante", "professor")),
) -> AdicionarQuestaoListaResponse:
    # Confirma existência da questão no Elasticsearch antes de persistir na lista
    _buscar_questao_es(cliente_es, payload.questao_id)

    gerenciador = _obter_gerenciador_sessoes(request)
    try:
        estado, adicionada = gerenciador.adicionar_questao(
            usuario,
            payload.questao_id,
            session_id=payload.session_id,
        )
    except Exception as erro:
        raise _traduzir_erro_sessao(erro) from erro

    return AdicionarQuestaoListaResponse(
        session_id=estado.session_id,
        usuario=estado.usuario,
        total=len(estado.questoes),
        limite_itens=estado.limite_itens,
        ttl_segundos=estado.ttl_segundos,
        criada_em=estado.criada_em,
        atualizada_em=estado.atualizada_em,
        questoes=estado.questoes,
        adicionada=adicionada,
    )


@complemento_router.delete(
    "/api/lista/questoes/{questao_id}",
    response_model=SessaoListaResponse,
    tags=["Sessões e Listas"],
    summary="Remove uma questão da lista persistente do usuário",
    responses={
        401: {"model": ErroResponse, "description": MENSAGEM_NAO_AUTENTICADO},
        403: {"model": ErroResponse, "description": "Acesso negado à sessão solicitada."},
        404: {"model": ErroResponse, "description": "Questão ou sessão não encontrada."},
        503: {"model": ErroResponse, "description": "Serviço de sessões indisponível."},
    },
)
def remover_questao_lista(
    request: Request,
    questao_id: QuestaoIdValido = Path(description="Identificador da questão a remover."),
    session_id: str | None = Query(default=None, description="Sessão específica opcional."),
    usuario: UsuarioAutenticado = Depends(exigir_perfis("estudante", "professor")),
) -> SessaoListaResponse:
    gerenciador = _obter_gerenciador_sessoes(request)
    try:
        estado = gerenciador.remover_questao(usuario, questao_id, session_id=session_id)
    except Exception as erro:
        raise _traduzir_erro_sessao(erro) from erro
    return _estado_para_response(estado)


@complemento_router.delete(
    "/api/lista",
    response_model=SessaoListaResponse,
    tags=["Sessões e Listas"],
    summary="Limpa todas as questões da lista ativa do usuário",
    responses={
        401: {"model": ErroResponse, "description": MENSAGEM_NAO_AUTENTICADO},
        403: {"model": ErroResponse, "description": "Acesso negado à sessão solicitada."},
        503: {"model": ErroResponse, "description": "Serviço de sessões indisponível."},
    },
)
def limpar_lista_usuario(
    request: Request,
    session_id: str | None = Query(default=None, description="Sessão específica opcional."),
    usuario: UsuarioAutenticado = Depends(exigir_perfis("estudante", "professor")),
) -> SessaoListaResponse:
    gerenciador = _obter_gerenciador_sessoes(request)
    try:
        estado = gerenciador.limpar_lista(usuario, session_id=session_id)
    except Exception as erro:
        raise _traduzir_erro_sessao(erro) from erro
    return _estado_para_response(estado)


# --- Exportação JSON e PDF ---


@complemento_router.get(
    "/api/lista/exportar/json",
    tags=["Exportação"],
    summary="Exporta a lista persistida do usuário em formato JSON",
    responses={
        401: {"model": ErroResponse, "description": MENSAGEM_NAO_AUTENTICADO},
        403: {"model": ErroResponse, "description": MENSAGEM_SEM_PERMISSAO},
        404: {"model": ErroResponse, "description": "Sessão ou questão não encontrada."},
        422: {"model": ErroResponse, "description": "Lista vazia ou acima do limite."},
        503: {"model": ErroResponse, "description": "Dependência indisponível."},
    },
)
def exportar_lista_json(
    request: Request,
    session_id: str | None = Query(default=None, description="Sessão específica opcional."),
    incluir_gabarito: bool | None = Query(
        default=None,
        description="Incluir gabarito oficial (restrito ao perfil `professor`).",
    ),
    cliente_es: Any = Depends(obter_cliente_elasticsearch),
    usuario: UsuarioAutenticado = Depends(exigir_perfis("estudante", "professor")),
) -> Response:
    cfg = obter_config_redis(request)
    questoes = _carregar_questoes_para_exportacao(
        request, cliente_es, usuario, session_id=session_id
    )
    try:
        conteudo = gerar_exportacao_json(
            questoes,
            usuario,
            incluir_gabarito=incluir_gabarito,
            max_itens=cfg.exportacao_max_itens,
        )
    except Exception as erro:
        raise _traduzir_erro_exportacao(erro) from erro

    return Response(
        content=json.dumps(conteudo, ensure_ascii=False, indent=2),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="enade-questoes.json"'},
    )


@complemento_router.get(
    "/api/lista/exportar/pdf",
    tags=["Exportação"],
    summary="Exporta a lista persistida do usuário em formato PDF",
    responses={
        401: {"model": ErroResponse, "description": MENSAGEM_NAO_AUTENTICADO},
        403: {"model": ErroResponse, "description": MENSAGEM_SEM_PERMISSAO},
        404: {"model": ErroResponse, "description": "Sessão ou questão não encontrada."},
        422: {"model": ErroResponse, "description": "Lista vazia ou acima do limite."},
        503: {"model": ErroResponse, "description": "Dependência indisponível."},
    },
)
def exportar_lista_pdf(
    request: Request,
    session_id: str | None = Query(default=None, description="Sessão específica opcional."),
    incluir_gabarito: bool | None = Query(
        default=None,
        description="Incluir gabarito oficial (restrito ao perfil `professor`).",
    ),
    cliente_es: Any = Depends(obter_cliente_elasticsearch),
    usuario: UsuarioAutenticado = Depends(exigir_perfis("estudante", "professor")),
) -> Response:
    cfg = obter_config_redis(request)
    questoes = _carregar_questoes_para_exportacao(
        request, cliente_es, usuario, session_id=session_id
    )
    try:
        pdf_bytes = gerar_exportacao_pdf(
            questoes,
            usuario,
            incluir_gabarito=incluir_gabarito,
            max_itens=cfg.exportacao_max_itens,
            imagens_base_dir=cfg.imagens_base_dir,
        )
    except Exception as erro:
        raise _traduzir_erro_exportacao(erro) from erro

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="enade-questoes.pdf"'},
    )


@complemento_router.post(
    "/api/exportar/json",
    tags=["Exportação"],
    summary="Exporta questões selecionadas (por IDs explícitos ou sessão) em JSON",
    responses={
        401: {"model": ErroResponse, "description": MENSAGEM_NAO_AUTENTICADO},
        403: {"model": ErroResponse, "description": MENSAGEM_SEM_PERMISSAO},
        404: {"model": ErroResponse, "description": "Sessão ou questão não encontrada."},
        422: {"model": ErroResponse, "description": "Lista vazia, inválida ou acima do limite."},
        503: {"model": ErroResponse, "description": "Dependência indisponível."},
    },
)
def exportar_questoes_json(
    request: Request,
    payload: ExportarQuestoesRequest,
    cliente_es: Any = Depends(obter_cliente_elasticsearch),
    usuario: UsuarioAutenticado = Depends(exigir_perfis("estudante", "professor")),
) -> Response:
    cfg = obter_config_redis(request)
    questoes = _carregar_questoes_para_exportacao(
        request,
        cliente_es,
        usuario,
        questao_ids=payload.questao_ids,
        session_id=payload.session_id,
    )
    try:
        conteudo = gerar_exportacao_json(
            questoes,
            usuario,
            incluir_gabarito=payload.incluir_gabarito,
            max_itens=cfg.exportacao_max_itens,
        )
    except Exception as erro:
        raise _traduzir_erro_exportacao(erro) from erro

    return Response(
        content=json.dumps(conteudo, ensure_ascii=False, indent=2),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="enade-questoes.json"'},
    )


@complemento_router.post(
    "/api/exportar/pdf",
    tags=["Exportação"],
    summary="Exporta questões selecionadas (por IDs explícitos ou sessão) em PDF",
    responses={
        401: {"model": ErroResponse, "description": MENSAGEM_NAO_AUTENTICADO},
        403: {"model": ErroResponse, "description": MENSAGEM_SEM_PERMISSAO},
        404: {"model": ErroResponse, "description": "Sessão ou questão não encontrada."},
        422: {"model": ErroResponse, "description": "Lista vazia, inválida ou acima do limite."},
        503: {"model": ErroResponse, "description": "Dependência indisponível."},
    },
)
def exportar_questoes_pdf(
    request: Request,
    payload: ExportarQuestoesRequest,
    cliente_es: Any = Depends(obter_cliente_elasticsearch),
    usuario: UsuarioAutenticado = Depends(exigir_perfis("estudante", "professor")),
) -> Response:
    cfg = obter_config_redis(request)
    questoes = _carregar_questoes_para_exportacao(
        request,
        cliente_es,
        usuario,
        questao_ids=payload.questao_ids,
        session_id=payload.session_id,
    )
    try:
        pdf_bytes = gerar_exportacao_pdf(
            questoes,
            usuario,
            incluir_gabarito=payload.incluir_gabarito,
            max_itens=cfg.exportacao_max_itens,
            imagens_base_dir=cfg.imagens_base_dir,
        )
    except Exception as erro:
        raise _traduzir_erro_exportacao(erro) from erro

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="enade-questoes.pdf"'},
    )
