"""Rotas HTTP da API REST ENADE Big Data."""

import logging
from pathlib import Path
from typing import Annotated, Any, Literal

from elasticsearch.exceptions import ApiError, NotFoundError, TransportError
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi import Path as PathParam
from fastapi.responses import FileResponse
from pydantic import StringConstraints, ValidationError

from api.auth.dependencies import (
    MENSAGEM_NAO_AUTENTICADO,
    MENSAGEM_SEM_PERMISSAO,
    exigir_perfis,
)
from api.auth.models import UsuarioAutenticado
from api.elasticsearch_client import obter_cliente_elasticsearch
from api.schemas import (
    EXEMPLO_BUSCA_QUESTOES,
    EXEMPLO_ESTATISTICAS,
    EXEMPLO_QUESTAO_COM_IMAGENS,
    EXEMPLO_QUESTAO_DISCURSIVA,
    EXEMPLO_QUESTAO_OBJETIVA,
    AgregacaoAnoItem,
    AgregacaoTextoItem,
    BuscaQuestoesResponse,
    ErroResponse,
    EstatisticasResponse,
    FiltrosBuscaResponse,
    HealthResponse,
    QuestaoBuscaItem,
    QuestaoSchema,
)
from consumer.consultas import agregar_questoes, buscar_questoes
from consumer.indexacao import INDICE_QUESTOES

logger = logging.getLogger(__name__)

MENSAGEM_QUESTAO_NAO_ENCONTRADA = "Questão não encontrada."
MENSAGEM_ES_INDISPONIVEL = "Serviço de busca temporariamente indisponível."
DESCRICAO_503_OPENAPI = (
    "Elasticsearch indisponível ou índice `enade-questoes` inexistente/indisponível."
)

PADRAO_QUESTAO_ID = r"^[A-Za-z0-9][A-Za-z0-9-]{2,127}$"

EXTENSOES_IMAGEM_PERMITIDAS = {".png", ".jpg", ".jpeg", ".webp"}


def _nome_imagem_valido(nome_arquivo: str) -> bool:
    """Aceita somente nomes simples de arquivos de imagem."""
    caminho = Path(nome_arquivo)

    return (
        bool(nome_arquivo)
        and nome_arquivo not in {".", ".."}
        and "/" not in nome_arquivo
        and "\\" not in nome_arquivo
        and caminho.name == nome_arquivo
        and caminho.suffix.lower() in EXTENSOES_IMAGEM_PERMITIDAS
    )


TextoObrigatorio = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
]
TextoOpcional = (
    Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] | None
)

router = APIRouter()


def _extrair_tipo_erro_es(erro: ApiError) -> str | None:
    body = getattr(erro, "body", None)
    if isinstance(body, dict):
        detalhe = body.get("error")
        if isinstance(detalhe, dict):
            tipo = detalhe.get("type")
            if isinstance(tipo, str):
                return tipo
    return None


def _tratar_erro_elasticsearch(operacao: str, erro: Exception) -> HTTPException:
    if isinstance(erro, ApiError):
        logger.error(
            "Erro da API Elasticsearch durante %s | status=%s tipo=%s",
            operacao,
            getattr(erro, "status_code", "desconhecido"),
            _extrair_tipo_erro_es(erro) or type(erro).__name__,
        )
    else:
        logger.error(
            "Falha de comunicação com Elasticsearch durante %s | erro=%s",
            operacao,
            type(erro).__name__,
        )

    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=MENSAGEM_ES_INDISPONIVEL,
    )


def _extrair_total_hits(resposta: Any) -> int:
    hits_bloco = resposta.get("hits", {}) if hasattr(resposta, "get") else {}
    total_bloco = hits_bloco.get("total", 0)
    if isinstance(total_bloco, dict):
        return int(total_bloco.get("value", 0))
    if isinstance(total_bloco, int):
        return total_bloco
    return 0


def _normalizar_highlight(highlight: Any) -> dict[str, list[str]]:
    if not isinstance(highlight, dict):
        return {}
    return {
        str(campo): [str(trecho) for trecho in trechos]
        for campo, trechos in highlight.items()
        if isinstance(trechos, list)
    }


def _converter_hit_para_item(hit: Any) -> QuestaoBuscaItem:
    source = dict(hit.get("_source") or {})
    if "id" not in source and "_id" in hit:
        source["id"] = hit["_id"]

    questao = QuestaoSchema.model_validate(source)
    score_bruto = hit.get("_score")
    score = float(score_bruto) if score_bruto is not None else None

    return QuestaoBuscaItem(
        score=score,
        highlight=_normalizar_highlight(hit.get("highlight")),
        questao=questao,
    )


@router.get(
    "/health",
    response_model=HealthResponse,
    tags=["Monitoramento"],
    summary="Verifica a disponibilidade da API",
    description=(
        "Retorna o estado operacional básico do processo HTTP da API, "
        "de forma independente da disponibilidade do Elasticsearch."
    ),
)
def healthcheck() -> HealthResponse:
    return HealthResponse(status="ok", service="enade-api")


@router.get(
    "/api/questoes",
    response_model=BuscaQuestoesResponse,
    tags=["Questões"],
    summary="Busca textual de questões ENADE",
    description=(
        "Executa busca textual no enunciado das questões indexadas no Elasticsearch, "
        "com suporte a filtros opcionais por ano, curso e tipo de questão."
    ),
    responses={
        200: {
            "description": "Busca executada com sucesso.",
            "content": {
                "application/json": {
                    "example": EXEMPLO_BUSCA_QUESTOES,
                }
            },
        },
        401: {
            "model": ErroResponse,
            "description": MENSAGEM_NAO_AUTENTICADO,
            "content": {
                "application/json": {
                    "example": {"detail": MENSAGEM_NAO_AUTENTICADO},
                }
            },
        },
        403: {
            "model": ErroResponse,
            "description": MENSAGEM_SEM_PERMISSAO,
            "content": {
                "application/json": {
                    "example": {"detail": MENSAGEM_SEM_PERMISSAO},
                }
            },
        },
        503: {
            "model": ErroResponse,
            "description": DESCRICAO_503_OPENAPI,
            "content": {
                "application/json": {
                    "example": {"detail": MENSAGEM_ES_INDISPONIVEL},
                }
            },
        },
    },
)
def listar_questoes(
    request: Request,
    response: Response,
    termo: Annotated[
        TextoObrigatorio,
        Query(
            description="Termo de busca textual no enunciado das questões.",
            examples=["banco de dados"],
        ),
    ],
    ano: Annotated[
        int | None,
        Query(
            ge=2004,
            le=2100,
            description="Filtra pelo ano da edição do ENADE (mínimo 2004).",
            examples=[2023],
        ),
    ] = None,
    curso: Annotated[
        TextoOpcional,
        Query(
            description="Filtra pelo nome padronizado do curso (ex.: Sistemas de Informação).",
            examples=["Sistemas de Informação"],
        ),
    ] = None,
    tipo_questao: Annotated[
        Literal["objetiva", "discursiva"] | None,
        Query(
            description="Filtra pelo formato da questão (`objetiva` ou `discursiva`).",
            examples=["objetiva"],
        ),
    ] = None,
    area: Annotated[
        TextoOpcional,
        Query(
            description="Filtra pela área de conhecimento da questão.",
            examples=["Computação"],
        ),
    ] = None,
    tipo_conteudo: Annotated[
        Literal["FG", "CE"] | None,
        Query(
            description="Filtra pelo tipo de conteúdo: FG ou CE.",
            examples=["CE"],
        ),
    ] = None,
    limite: Annotated[
        int,
        Query(
            ge=1,
            le=50,
            description="Número máximo de questões retornadas (padrão 10, máximo 50).",
            examples=[10],
        ),
    ] = 10,
        pagina: Annotated[
        int,
        Query(
            ge=1,
            le=200,
            description="Página dos resultados (começa em 1).",
            examples=[1],
        ),
    ] = 1,
    cliente: Any = Depends(obter_cliente_elasticsearch),
    _usuario: UsuarioAutenticado = Depends(
        exigir_perfis("estudante", "professor")
    ),
) -> BuscaQuestoesResponse:
    cache = getattr(request.app.state, "cache_consultas", None)
    chave_cache = None
    status_cache = "BYPASS"
    if cache is not None:
        dados_cache, status_cache, chave_cache = cache.obter_busca(
            termo=termo,
            ano=ano,
            curso=curso,
            tipo_questao=tipo_questao,
            limite=limite,
        )
        if status_cache == "HIT" and dados_cache is not None:
            try:
                resposta_cache = BuscaQuestoesResponse.model_validate(dados_cache)
                response.headers["X-Cache"] = "HIT"
                return resposta_cache
            except ValidationError:
                logger.warning("Payload em cache de busca inválido; executando fallback ao Elasticsearch.")
                status_cache = "MISS"

    try:
        resposta = buscar_questoes(
            cliente,
            termo,
            tamanho=limite,
            ano=ano,
            curso=curso,
            tipo_questao=tipo_questao,
            area=area,
            tipo_conteudo=tipo_conteudo,
            deslocamento=(pagina - 1) * limite,
        )
    except (TransportError, ApiError) as erro:
        raise _tratar_erro_elasticsearch("busca de questões", erro) from erro

    hits_lista = resposta.get("hits", {}).get("hits", [])
    resultados = [_converter_hit_para_item(hit) for hit in hits_lista]

    resultado = BuscaQuestoesResponse(
        total=_extrair_total_hits(resposta),
        quantidade=len(resultados),
        limite=limite,
        pagina=pagina,
        termo=termo,
        filtros=FiltrosBuscaResponse(
            ano=ano,
            curso=curso,
            tipo_questao=tipo_questao,
            area=area,
            tipo_conteudo=tipo_conteudo,
        ),
        resultados=resultados,
    )
    if cache is not None and status_cache == "MISS":
        cache.armazenar_busca(chave_cache, resultado.model_dump(mode="json"))
    response.headers["X-Cache"] = status_cache
    return resultado


@router.get(
    "/api/questoes/{questao_id}",
    response_model=QuestaoSchema,
    tags=["Questões"],
    summary="Recupera uma questão por identificador",
    description=(
        "Recupera o documento estruturado de uma questão específica no índice "
        "`enade-questoes` a partir do seu identificador determinístico."
    ),
    responses={
        200: {
            "description": "Questão encontrada.",
            "content": {
                "application/json": {
                    "examples": {
                        "objetiva": {
                            "summary": "Questão objetiva com 5 alternativas",
                            "value": EXEMPLO_QUESTAO_OBJETIVA,
                        },
                        "discursiva": {
                            "summary": "Questão discursiva sem alternativas",
                            "value": EXEMPLO_QUESTAO_DISCURSIVA,
                        },
                        "com_imagens": {
                            "summary": "Questão com imagens no enunciado e alternativas gráficas/mistas",
                            "value": EXEMPLO_QUESTAO_COM_IMAGENS,
                        },
                    }
                }
            },
        },
        401: {
            "model": ErroResponse,
            "description": MENSAGEM_NAO_AUTENTICADO,
            "content": {
                "application/json": {
                    "example": {"detail": MENSAGEM_NAO_AUTENTICADO},
                }
            },
        },
        403: {
            "model": ErroResponse,
            "description": MENSAGEM_SEM_PERMISSAO,
            "content": {
                "application/json": {
                    "example": {"detail": MENSAGEM_SEM_PERMISSAO},
                }
            },
        },
        404: {
            "model": ErroResponse,
            "description": "Questão não encontrada no índice.",
            "content": {
                "application/json": {
                    "example": {"detail": MENSAGEM_QUESTAO_NAO_ENCONTRADA},
                }
            },
        },
        503: {
            "model": ErroResponse,
            "description": DESCRICAO_503_OPENAPI,
            "content": {
                "application/json": {
                    "example": {"detail": MENSAGEM_ES_INDISPONIVEL},
                }
            },
        },
    },
)
def obter_questao_por_id(
    request: Request,
    response: Response,
    questao_id: Annotated[
        str,
        PathParam(
            min_length=3,
            max_length=128,
            pattern=PADRAO_QUESTAO_ID,
            description=(
                "Identificador único da questão "
                "(ex.: enade-sistemas-de-informacao-2023-ce-obj-q01)."
            ),
            examples=["enade-sistemas-de-informacao-2023-ce-obj-q01"],
        ),
    ],
    cliente: Any = Depends(obter_cliente_elasticsearch),
    _usuario: UsuarioAutenticado = Depends(
        exigir_perfis("estudante", "professor")
    ),
) -> QuestaoSchema:
    cache = getattr(request.app.state, "cache_consultas", None)
    chave_cache = None
    status_cache = "BYPASS"
    if cache is not None:
        dados_cache, status_cache, chave_cache = cache.obter_questao(questao_id)
        if status_cache == "HIT" and dados_cache is not None:
            try:
                questao_cache = QuestaoSchema.model_validate(dados_cache)
                response.headers["X-Cache"] = "HIT"
                return questao_cache
            except ValidationError:
                logger.warning("Payload em cache de questão inválido; executando fallback ao Elasticsearch.")
                status_cache = "MISS"

    try:
        resposta = cliente.get(index=INDICE_QUESTOES, id=questao_id)
    except NotFoundError as erro:
        if _extrair_tipo_erro_es(erro) == "index_not_found_exception":
            raise _tratar_erro_elasticsearch("consulta por ID", erro) from erro
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=MENSAGEM_QUESTAO_NAO_ENCONTRADA,
        ) from erro
    except (TransportError, ApiError) as erro:
        raise _tratar_erro_elasticsearch("consulta por ID", erro) from erro

    if resposta.get("found") is False or not resposta.get("_source"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=MENSAGEM_QUESTAO_NAO_ENCONTRADA,
        )

    source = dict(resposta["_source"])
    source.setdefault("id", resposta.get("_id", questao_id))
    resultado = QuestaoSchema.model_validate(source)
    if cache is not None and status_cache == "MISS":
        cache.armazenar_questao(chave_cache, resultado.model_dump(mode="json"))
    response.headers["X-Cache"] = status_cache
    return resultado


@router.get(
    "/api/questoes/{questao_id}/imagens/{nome_arquivo}",
    tags=["Questões"],
    summary="Recupera uma imagem associada a uma questão",
)
def obter_imagem_questao(
    request: Request,
    response: Response,
    questao_id: Annotated[
        str,
        PathParam(
            min_length=3,
            max_length=128,
            pattern=PADRAO_QUESTAO_ID,
        ),
    ],
    nome_arquivo: str,
    cliente: Any = Depends(obter_cliente_elasticsearch),
    _usuario: UsuarioAutenticado = Depends(
        exigir_perfis("estudante", "professor")
    ),
) -> FileResponse:
    questao = obter_questao_por_id(
        request=request,
        response=response,
        questao_id=questao_id,
        cliente=cliente,
    )

    if not _nome_imagem_valido(nome_arquivo):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Imagem não encontrada.",
        )


    imagens_autorizadas = set(questao.imagens_enunciado or [])

    for alternativa in questao.alternativas or []:
        if alternativa.imagem:
            imagens_autorizadas.add(alternativa.imagem)

    caminho_relativo = f"imagens/{nome_arquivo}"

    if caminho_relativo not in imagens_autorizadas:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Imagem não encontrada.",
        )



    raiz_projeto = Path(__file__).resolve().parent.parent

    diretorios_por_ano = {
        2017: "2017",
        2021: "2021",
    }

    ano_diretorio = diretorios_por_ano.get(questao.ano)

    if ano_diretorio is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Imagem não encontrada.",
        )

    diretorio_imagens = (
        raiz_projeto
        / "data"
        / "processed"
        / "enade"
        / ano_diretorio
        / "sistemas_de_informacao"
        / "questoes_canonicas"
        / "imagens"
    ).resolve()

    arquivo = (diretorio_imagens / nome_arquivo).resolve()

    if not arquivo.is_relative_to(diretorio_imagens) or not arquivo.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Imagem não encontrada.",
        )

    return FileResponse(arquivo)


@router.get(
    "/api/estatisticas",
    response_model=EstatisticasResponse,
    tags=["Estatísticas"],
    summary="Estatísticas agregadas do acervo",
    description=(
        "Retorna contagens agregadas das questões indexadas agrupadas por ano, "
        "curso e tipo de questão."
    ),
    responses={
        200: {
            "description": "Estatísticas calculadas com sucesso.",
            "content": {
                "application/json": {
                    "example": EXEMPLO_ESTATISTICAS,
                }
            },
        },
        401: {
            "model": ErroResponse,
            "description": MENSAGEM_NAO_AUTENTICADO,
            "content": {
                "application/json": {
                    "example": {"detail": MENSAGEM_NAO_AUTENTICADO},
                }
            },
        },
        403: {
            "model": ErroResponse,
            "description": MENSAGEM_SEM_PERMISSAO,
            "content": {
                "application/json": {
                    "example": {"detail": MENSAGEM_SEM_PERMISSAO},
                }
            },
        },
        503: {
            "model": ErroResponse,
            "description": DESCRICAO_503_OPENAPI,
            "content": {
                "application/json": {
                    "example": {"detail": MENSAGEM_ES_INDISPONIVEL},
                }
            },
        },
    },
)
def obter_estatisticas(
    request: Request,
    response: Response,
    cliente: Any = Depends(obter_cliente_elasticsearch),
    _usuario: UsuarioAutenticado = Depends(exigir_perfis("professor")),
) -> EstatisticasResponse:
    cache = getattr(request.app.state, "cache_consultas", None)
    chave_cache = None
    status_cache = "BYPASS"
    if cache is not None:
        dados_cache, status_cache, chave_cache = cache.obter_estatisticas(
            escopo_perfil="professor"
        )
        if status_cache == "HIT" and dados_cache is not None:
            try:
                est_cache = EstatisticasResponse.model_validate(dados_cache)
                response.headers["X-Cache"] = "HIT"
                return est_cache
            except ValidationError:
                logger.warning("Payload em cache de estatísticas inválido; executando fallback ao Elasticsearch.")
                status_cache = "MISS"

    try:
        resposta = agregar_questoes(cliente)
    except (TransportError, ApiError) as erro:
        raise _tratar_erro_elasticsearch("agregação de estatísticas", erro) from erro

    agregacoes = resposta.get("aggregations", {})

    por_ano = [
        AgregacaoAnoItem(
            chave=int(bucket["key"]),
            quantidade=int(bucket["doc_count"]),
        )
        for bucket in agregacoes.get("por_ano", {}).get("buckets", [])
    ]
    por_curso = [
        AgregacaoTextoItem(
            chave=str(bucket["key"]),
            quantidade=int(bucket["doc_count"]),
        )
        for bucket in agregacoes.get("por_curso", {}).get("buckets", [])
    ]
    por_tipo = [
        AgregacaoTextoItem(
            chave=str(bucket["key"]),
            quantidade=int(bucket["doc_count"]),
        )
        for bucket in agregacoes.get("por_tipo", {}).get("buckets", [])
    ]

    if "hits" in resposta and isinstance(resposta["hits"], dict):
        total_questoes = _extrair_total_hits(resposta)
    elif por_tipo:
        total_questoes = sum(item.quantidade for item in por_tipo)
    else:
        total_questoes = sum(item.quantidade for item in por_ano)

    resultado = EstatisticasResponse(
        total_questoes=total_questoes,
        por_ano=por_ano,
        por_curso=por_curso,
        por_tipo=por_tipo,
    )
    if cache is not None and status_cache == "MISS":
        cache.armazenar_estatisticas(chave_cache, resultado.model_dump(mode="json"))
    response.headers["X-Cache"] = status_cache
    return resultado
