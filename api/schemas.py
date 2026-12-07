"""Modelos Pydantic e exemplos OpenAPI da API REST ENADE Big Data."""

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

TextoNaoVazio = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]

EXEMPLO_QUESTAO_OBJETIVA: dict = {
    "id": "enade-sistemas-de-informacao-2023-ce-obj-q01",
    "area": "Computação",
    "curso": "Sistemas de Informação",
    "ano": 2023,
    "numero_questao": 1,
    "tipo_conteudo": "CE",
    "tipo_questao": "objetiva",
    "texto_base": (
        "Uma organização utiliza um banco de dados para armazenar suas informações."
    ),
    "enunciado": (
        "Considerando os conceitos de banco de dados, assinale a alternativa correta."
    ),
    "alternativas": [
        {
            "letra": "A",
            "texto": "Um banco de dados armazena somente arquivos de texto.",
        },
        {
            "letra": "B",
            "texto": "Um banco de dados permite organizar e consultar informações.",
        },
        {
            "letra": "C",
            "texto": "Um banco de dados não permite relacionar informações.",
        },
        {
            "letra": "D",
            "texto": "Um banco de dados dispensa mecanismos de segurança.",
        },
        {
            "letra": "E",
            "texto": "Um banco de dados funciona exclusivamente sem conexão.",
        },
    ],
    "gabarito": "B",
    "anulada": False,
    "objetos_conhecimento": ["Banco de Dados", "Modelagem de Dados"],
    "competencias": [
        "Analisar e compreender estruturas de armazenamento de informações."
    ],
    "origem": {
        "arquivo": "enade_2023_sistemas_de_informacao_prova.pdf",
        "pagina": 5,
    },
}

EXEMPLO_QUESTAO_DISCURSIVA: dict = {
    "id": "enade-sistemas-de-informacao-2023-ce-disc-q10",
    "area": "Computação",
    "curso": "Sistemas de Informação",
    "ano": 2023,
    "numero_questao": 10,
    "tipo_conteudo": "CE",
    "tipo_questao": "discursiva",
    "enunciado": (
        "Explique a importância da modelagem de dados no desenvolvimento "
        "de sistemas de informação."
    ),
    "alternativas": [],
    "gabarito": None,
    "anulada": False,
    "objetos_conhecimento": ["Banco de Dados", "Modelagem de Dados"],
    "competencias": [
        "Projetar estruturas de dados para sistemas de informação."
    ],
    "origem": {
        "arquivo": "enade_2023_sistemas_de_informacao_prova.pdf",
        "pagina": 12,
    },
}

EXEMPLO_QUESTAO_COM_IMAGENS: dict = {
    "id": "enade-sistemas-de-informacao-2021-ce-obj-q33",
    "area": "Computação",
    "curso": "Sistemas de Informação",
    "ano": 2021,
    "numero_questao": 33,
    "tipo_conteudo": "CE",
    "tipo_questao": "objetiva",
    "enunciado": (
        "Considere a tabela hash e o pseudocódigo apresentados no enunciado "
        "para inserção das chaves indicadas."
    ),
    "imagens_enunciado": [
        "imagens/enade-2021-ce-obj-q33-enunciado.png",
    ],
    "alternativas": [
        {
            "letra": "A",
            "imagem": "imagens/questao_33_A.png",
        },
        {
            "letra": "B",
            "imagem": "imagens/questao_33_B.png",
        },
        {
            "letra": "C",
            "texto": "Diagrama com lista encadeada na posição 3.",
            "imagem": "imagens/questao_33_C.png",
        },
        {
            "letra": "D",
            "imagem": "imagens/questao_33_D.png",
        },
        {
            "letra": "E",
            "texto": "Nenhuma das configurações anteriores.",
        },
    ],
    "gabarito": None,
    "anulada": True,
    "objetos_conhecimento": ["Estruturas de Dados"],
    "competencias": [
        "Analisar o comportamento de tabelas de dispersão."
    ],
    "origem": {
        "arquivo": "enade_2021_sistemas_de_informacao_prova.pdf",
        "pagina": 36,
    },
}

EXEMPLO_BUSCA_QUESTOES: dict = {
    "total": 1,
    "quantidade": 1,
    "limite": 10,
    "termo": "banco de dados",
    "filtros": {
        "ano": 2023,
        "curso": "Sistemas de Informação",
        "tipo_questao": "objetiva",
    },
    "resultados": [
        {
            "score": 0.875,
            "highlight": {
                "enunciado": [
                    "Considerando os conceitos de <em>banco</em> de <em>dados</em>, "
                    "assinale a alternativa correta."
                ]
            },
            "questao": EXEMPLO_QUESTAO_OBJETIVA,
        }
    ],
}

EXEMPLO_ESTATISTICAS: dict = {
    "total_questoes": 2,
    "por_ano": [
        {"chave": 2023, "quantidade": 2},
    ],
    "por_curso": [
        {"chave": "Sistemas de Informação", "quantidade": 2},
    ],
    "por_tipo": [
        {"chave": "objetiva", "quantidade": 1},
        {"chave": "discursiva", "quantidade": 1},
    ],
}


class HealthResponse(BaseModel):
    """Resposta do endpoint de verificação de disponibilidade da API."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "status": "ok",
                "service": "enade-api",
            }
        }
    )

    status: Literal["ok"] = Field(description="Estado atual do serviço HTTP.")
    service: str = Field(description="Identificador do serviço.")


class ErroResponse(BaseModel):
    """Estrutura padrão de resposta para erros HTTP controlados."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "detail": "Questão não encontrada.",
            }
        }
    )

    detail: str = Field(description="Mensagem descritiva do erro.")


class AlternativaSchema(BaseModel):
    """Alternativa de uma questão objetiva do ENADE (texto, imagem ou ambos)."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "letra": "A",
                    "texto": "Alternativa textual.",
                },
                {
                    "letra": "B",
                    "imagem": "imagens/questao_33_B.png",
                },
                {
                    "letra": "C",
                    "texto": "Observe a imagem.",
                    "imagem": "imagens/questao_33_C.png",
                },
            ]
        }
    )

    letra: Literal["A", "B", "C", "D", "E"] = Field(
        description="Letra identificadora da alternativa."
    )
    texto: TextoNaoVazio | None = Field(
        default=None,
        exclude_if=lambda valor: valor is None,
        description=(
            "Texto da alternativa, quando existente (omitido na resposta "
            "para alternativas exclusivamente gráficas)."
        ),
    )
    imagem: TextoNaoVazio | None = Field(
        default=None,
        exclude_if=lambda valor: valor is None,
        description=(
            "Caminho relativo da imagem da alternativa, quando existente "
            "(omitido na resposta quando não aplicável)."
        ),
    )

    @model_validator(mode="after")
    def validar_conteudo_obrigatorio(self) -> "AlternativaSchema":
        if self.texto is None and self.imagem is None:
            raise ValueError(
                "A alternativa deve conter ao menos 'texto' ou 'imagem' válidos."
            )
        return self


class OrigemSchema(BaseModel):
    """Metadados de rastreabilidade até o PDF de origem."""

    arquivo: str = Field(
        min_length=1,
        description="Nome do arquivo PDF de origem.",
    )
    pagina: int = Field(
        ge=1,
        description="Número da página do PDF onde a questão está localizada.",
    )


class QuestaoSchema(BaseModel):
    """Representação canônica de uma questão ENADE (objetiva ou discursiva)."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": EXEMPLO_QUESTAO_OBJETIVA,
        }
    )

    id: str = Field(
        description="Identificador único e determinístico da questão.",
    )
    area: str = Field(description="Área de conhecimento da questão.")
    curso: str = Field(
        description="Nome padronizado do curso ou 'Formação Geral'."
    )
    ano: int = Field(ge=2004, description="Ano da edição do ENADE.")
    numero_questao: int = Field(
        ge=1,
        description="Número original da questão na prova.",
    )
    tipo_conteudo: Literal["FG", "CE"] = Field(
        description="FG (Formação Geral) ou CE (Componente Específico)."
    )
    tipo_questao: Literal["objetiva", "discursiva"] = Field(
        description="Formato da questão."
    )
    texto_base: str | None = Field(
        default=None,
        exclude_if=lambda valor: valor is None,
        description=(
            "Texto de apoio apresentado antes do enunciado, omitido na resposta "
            "quando não existente."
        ),
    )
    enunciado: str = Field(description="Enunciado principal da questão.")
    imagens_enunciado: list[TextoNaoVazio] | None = Field(
        default=None,
        min_length=1,
        exclude_if=lambda valor: valor is None,
        description=(
            "Caminhos relativos das imagens associadas ao enunciado, "
            "omitido na resposta quando não existente."
        ),
    )
    alternativas: list[AlternativaSchema] = Field(
        description=(
            "Lista de alternativas com texto, imagem ou ambos "
            "(vazia em questões discursivas)."
        )
    )
    gabarito: Literal["A", "B", "C", "D", "E"] | None = Field(
        default=None,
        description="Letra da alternativa correta ou null quando indisponível/não aplicável.",
    )
    anulada: bool = Field(
        description="Indica se a questão foi anulada oficialmente."
    )
    objetos_conhecimento: list[str] = Field(
        description="Objetos de conhecimento associados à questão."
    )
    competencias: list[str] = Field(
        description="Competências avaliadas pela questão."
    )
    origem: OrigemSchema = Field(
        description="Rastreabilidade do arquivo e página do PDF de origem."
    )

    @field_validator("imagens_enunciado")
    @classmethod
    def validar_imagens_enunciado_unicas(
        cls, valor: list[str] | None
    ) -> list[str] | None:
        if valor is not None and len(set(valor)) != len(valor):
            raise ValueError(
                "As referências em 'imagens_enunciado' não podem conter duplicatas."
            )
        return valor


class FiltrosBuscaResponse(BaseModel):
    """Filtros aplicados em uma consulta de questões."""

    ano: int | None = Field(default=None, description="Filtro de ano aplicado.")
    curso: str | None = Field(default=None, description="Filtro de curso aplicado.")
    tipo_questao: Literal["objetiva", "discursiva"] | None = Field(
        default=None,
        description="Filtro de tipo de questão aplicado.",
    )
    area: str | None = Field(
        default=None,
        description="Área de conhecimento utilizada no filtro.",
    )
    tipo_conteudo: Literal["FG", "CE"] | None = Field(
        default=None,
        description="Tipo de conteúdo utilizado no filtro (FG ou CE).",
    )


class QuestaoBuscaItem(BaseModel):
    """Item individual retornado na busca textual de questões."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": EXEMPLO_BUSCA_QUESTOES["resultados"][0],
        }
    )

    score: float | None = Field(
        default=None,
        description="Pontuação de relevância textual atribuída pelo Elasticsearch.",
    )
    highlight: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Trechos destacados dos campos pesquisados com marcações <em>.",
    )
    questao: QuestaoSchema = Field(
        description="Documento estruturado da questão encontrada."
    )


class BuscaQuestoesResponse(BaseModel):
    """Resultado estruturado da busca textual de questões ENADE."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": EXEMPLO_BUSCA_QUESTOES,
        }
    )

    total: int = Field(
        ge=0,
        description="Quantidade total de questões correspondentes no índice.",
    )
    quantidade: int = Field(
        ge=0,
        description="Quantidade de questões retornadas nesta resposta.",
    )
    limite: int = Field(
        ge=1,
        le=50,
        description="Limite máximo de itens solicitado na consulta.",
    )

    pagina: int = Field(
        default=1,
        ge=1,
        le=200,
        description="Número da página atual, começando em 1.",
    )

    termo: str = Field(description="Termo de busca aplicado.")
    filtros: FiltrosBuscaResponse = Field(
        description="Filtros estruturados aplicados na consulta."
    )
    resultados: list[QuestaoBuscaItem] = Field(
        description="Lista ordenada de questões encontradas."
    )


class AgregacaoAnoItem(BaseModel):
    """Contagem de questões agrupada por ano da edição."""

    chave: int = Field(description="Ano da edição do ENADE.")
    quantidade: int = Field(ge=0, description="Quantidade de questões no ano.")


class AgregacaoTextoItem(BaseModel):
    """Contagem de questões agrupada por categoria textual."""

    chave: str = Field(description="Valor da categoria agregada.")
    quantidade: int = Field(ge=0, description="Quantidade de questões na categoria.")


class EstatisticasResponse(BaseModel):
    """Estatísticas agregadas das questões indexadas no Elasticsearch."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": EXEMPLO_ESTATISTICAS,
        }
    )

    total_questoes: int = Field(
        ge=0,
        description="Total de questões indexadas consideradas na agregação.",
    )
    por_ano: list[AgregacaoAnoItem] = Field(
        description="Distribuição de questões por ano."
    )
    por_curso: list[AgregacaoTextoItem] = Field(
        description="Distribuição de questões por curso."
    )
    por_tipo: list[AgregacaoTextoItem] = Field(
        description="Distribuição de questões por tipo (objetiva/discursiva)."
    )
