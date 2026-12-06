"""Serviço backend de exportação de questões ENADE em JSON e PDF.

Política de segurança e RBAC:
- Exportação exige usuário autenticado (`estudante` ou `professor`).
- Gabarito oficial consolidado:
  - `professor`: `incluir_gabarito` padrão `True` (pode alternar `True`/`False`).
  - `estudante`: `incluir_gabarito` padrão `False` (campo `gabarito` omitido/oculto
    na exportação de estudo); solicitar `incluir_gabarito=True` como `estudante`
    resulta em erro de permissão (HTTP 403).
- Resolução segura de imagens contra path traversal:
  - Rejeita `..`, barras invertidas, caminhos absolutos, bytes nulos, extensões
    não permitidas e symlinks que escapem do diretório base autorizado.
  - Nunca expõe caminhos absolutos do servidor nos arquivos exportados.
"""

from datetime import datetime, timezone
import logging
from pathlib import Path
import re
import unicodedata
from typing import Any

from fpdf import FPDF
from PIL import Image

from api.auth.models import UsuarioAutenticado
from api.schemas import QuestaoSchema

logger = logging.getLogger(__name__)

RAIZ_PROJETO = Path(__file__).resolve().parent.parent
DEFAULT_IMAGENS_BASE_DIR = RAIZ_PROJETO / "data" / "processed" / "enade"

EXTENSOES_IMAGEM_PERMITIDAS = {".png", ".jpg", ".jpeg", ".webp"}
PADRAO_CAMINHO_IMAGEM_RELATIVO = re.compile(
    r"^(?:imagens/)?[A-Za-z0-9][A-Za-z0-9._-]{0,180}\.(?:png|jpe?g|webp)$",
    re.IGNORECASE,
)

SUBSTITUICOES_LATIN1 = {
    "\u2013": "-",
    "\u2014": "--",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2022": "*",
    "\u2026": "...",
    "\u2192": "->",
    "\u2190": "<-",
    "\u2194": "<->",
    "\u2264": "<=",
    "\u2265": ">=",
    "\u2260": "!=",
    "\u2248": "~=",
    "\u221e": "inf",
    "\u2211": "Soma",
    "\u2208": "in",
    "\u2209": "not in",
    "\u2282": "sub",
    "\u222a": "U",
    "\u2229": "inter",
    "\u03b1": "alpha",
    "\u03b2": "beta",
    "\u03b3": "gamma",
    "\u0394": "Delta",
    "\u03c0": "pi",
    "\u03bb": "lambda",
    "\u00a0": " ",
}


class ErroExportacao(Exception):
    """Erro base da camada de exportação."""


class PermissaoGabaritoNegadaError(ErroExportacao):
    """Usuário sem perfil autorizado solicitou exportação com gabarito."""


class ListaExportacaoVaziaError(ErroExportacao):
    """Nenhuma questão informada para exportação."""


class LimiteExportacaoExcedidoError(ErroExportacao):
    """Quantidade de questões excede o limite permitido por exportação."""


def resolver_politica_gabarito(
    usuario: UsuarioAutenticado,
    incluir_gabarito: bool | None,
) -> bool:
    """Resolve se a exportação incluirá o gabarito conforme o perfil RBAC."""
    eh_professor = "professor" in usuario.perfis
    if incluir_gabarito is None:
        return eh_professor
    if incluir_gabarito and not eh_professor:
        raise PermissaoGabaritoNegadaError(
            "Apenas professores podem exportar gabarito oficial consolidado."
        )
    return incluir_gabarito


def _slug_curso(curso: str) -> str:
    normalizado = unicodedata.normalize("NFKD", curso)
    sem_acentos = "".join(ch for ch in normalizado if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "_", sem_acentos.lower()).strip("_")


def resolver_caminho_imagem_seguro(
    caminho_relativo: str,
    questao: QuestaoSchema,
    base_dir: Path | str | None = None,
) -> Path | None:
    """Resolve com segurança uma referência relativa de imagem dentro do diretório base.

    Retorna o `Path` existente dentro de `base_dir` ou `None` quando o caminho é
    inválido, potencialmente malicioso ou o arquivo binário não está presente no disco.
    """
    if not isinstance(caminho_relativo, str):
        return None
    bruto = caminho_relativo.strip()
    if (
        not bruto
        or "\x00" in bruto
        or "\\" in bruto
        or ".." in bruto
        or bruto.startswith("/")
        or ":" in bruto
        or not PADRAO_CAMINHO_IMAGEM_RELATIVO.fullmatch(bruto)
    ):
        return None

    nome_arquivo = Path(bruto).name
    if Path(nome_arquivo).suffix.lower() not in EXTENSOES_IMAGEM_PERMITIDAS:
        return None

    raiz = Path(base_dir).resolve() if base_dir else DEFAULT_IMAGENS_BASE_DIR.resolve()
    if not raiz.exists() or not raiz.is_dir():
        return None

    slug = _slug_curso(questao.curso)
    candidatos = [
        raiz / bruto,
        raiz / nome_arquivo,
        raiz / str(questao.ano) / slug / "questoes_canonicas" / bruto,
        raiz / str(questao.ano) / slug / "questoes_canonicas" / "imagens" / nome_arquivo,
        raiz / str(questao.ano) / "sistemas_de_informacao" / "questoes_canonicas" / bruto,
        raiz / str(questao.ano) / "sistemas_de_informacao" / "questoes_canonicas" / "imagens" / nome_arquivo,
    ]

    for candidato in candidatos:
        try:
            resolvido = candidato.resolve(strict=True)
        except OSError:
            continue
        if resolvido.is_file() and resolvido.is_relative_to(raiz):
            return resolvido
    return None


def _serializar_questao_exportacao(
    questao: QuestaoSchema,
    *,
    incluir_gabarito: bool,
) -> dict[str, Any]:
    dados = questao.model_dump(mode="json")
    if not incluir_gabarito:
        dados["gabarito"] = None
    return dados


def gerar_exportacao_json(
    questoes: list[QuestaoSchema],
    usuario: UsuarioAutenticado,
    *,
    incluir_gabarito: bool | None = None,
    max_itens: int = 50,
) -> dict[str, Any]:
    """Monta o payload estruturado da exportação JSON."""
    if not questoes:
        raise ListaExportacaoVaziaError("A lista de questões para exportação está vazia.")
    if len(questoes) > max_itens:
        raise LimiteExportacaoExcedidoError(
            f"Limite máximo de {max_itens} questões por exportação excedido."
        )

    com_gabarito = resolver_politica_gabarito(usuario, incluir_gabarito)
    perfil_principal = "professor" if "professor" in usuario.perfis else (
        usuario.perfis[0] if usuario.perfis else "estudante"
    )

    return {
        "exportado_em": datetime.now(timezone.utc).isoformat(),
        "usuario": usuario.username,
        "perfil": perfil_principal,
        "incluir_gabarito": com_gabarito,
        "total_questoes": len(questoes),
        "questoes": [
            _serializar_questao_exportacao(q, incluir_gabarito=com_gabarito)
            for q in questoes
        ],
    }


def _normalizar_texto_pdf(texto: str) -> str:
    resultado = texto
    for origem, destino in SUBSTITUICOES_LATIN1.items():
        resultado = resultado.replace(origem, destino)
    return resultado.encode("latin-1", errors="replace").decode("latin-1")


class _DocumentoPDFEnade(FPDF):
    def header(self) -> None:
        self.set_font("Helvetica", "B", 10)
        self.cell(
            0,
            7,
            _normalizar_texto_pdf("ENADE Big Data - Exportação de Questões"),
            new_x="LMARGIN",
            new_y="NEXT",
        )
        self.set_draw_color(180, 180, 180)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(3)

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", "I", 8)
        self.cell(0, 8, f"Pagina {self.page_no()}/{{nb}}", align="C")


def _escrever_bloco_texto(pdf: FPDF, texto: str, altura_linha: float) -> None:
    """Escreve texto com quebra segura mesmo diante de tokens longos sem espaços."""
    pdf.set_x(pdf.l_margin)
    normalizado = _normalizar_texto_pdf(texto)
    try:
        pdf.multi_cell(
            pdf.epw,
            altura_linha,
            normalizado,
            new_x="LMARGIN",
            new_y="NEXT",
        )
    except Exception:
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(
            pdf.epw,
            altura_linha,
            normalizado,
            wrapmode="CHAR",
            new_x="LMARGIN",
            new_y="NEXT",
        )


def _calcular_dimensoes_imagem_mm(
    arquivo: Path,
    largura_max_mm: float,
    altura_max_mm: float,
) -> tuple[float, float] | None:
    try:
        with Image.open(arquivo) as img:
            largura_px, altura_px = img.size
    except Exception:
        return None
    if largura_px <= 0 or altura_px <= 0:
        return None
    razao = altura_px / largura_px
    largura_mm = largura_max_mm
    altura_mm = largura_mm * razao
    if altura_mm > altura_max_mm:
        altura_mm = altura_max_mm
        largura_mm = altura_mm / razao
    return round(largura_mm, 2), round(altura_mm, 2)


def _inserir_imagem_ou_referencia(
    pdf: FPDF,
    caminho_relativo: str,
    questao: QuestaoSchema,
    base_dir: Path | str | None,
    *,
    rotulo: str,
    largura_max: float = 145.0,
    altura_max: float = 115.0,
) -> None:
    arquivo = resolver_caminho_imagem_seguro(caminho_relativo, questao, base_dir)
    if arquivo is not None:
        dims = _calcular_dimensoes_imagem_mm(
            arquivo,
            min(largura_max, pdf.epw),
            altura_max,
        )
        if dims is not None:
            largura_mm, altura_mm = dims
            espaco_restante = pdf.h - pdf.b_margin - pdf.get_y()
            if espaco_restante < altura_mm + 4:
                pdf.add_page()
            try:
                pdf.set_x(pdf.l_margin)
                pdf.image(str(arquivo), w=largura_mm, h=altura_mm)
                pdf.ln(2)
                return
            except Exception as erro:
                logger.warning(
                    "Não foi possível incorporar imagem no PDF | ref=%s erro=%s",
                    Path(caminho_relativo).name,
                    type(erro).__name__,
                )

    pdf.set_font("Helvetica", "I", 9)
    _escrever_bloco_texto(
        pdf,
        f"[{rotulo}: {Path(caminho_relativo).name}]",
        5,
    )


def gerar_exportacao_pdf(
    questoes: list[QuestaoSchema],
    usuario: UsuarioAutenticado,
    *,
    incluir_gabarito: bool | None = None,
    max_itens: int = 50,
    imagens_base_dir: Path | str | None = None,
) -> bytes:
    """Gera documento PDF válido preservando enunciado, alternativas, imagens, metadados e rastreabilidade."""
    if not questoes:
        raise ListaExportacaoVaziaError("A lista de questões para exportação está vazia.")
    if len(questoes) > max_itens:
        raise LimiteExportacaoExcedidoError(
            f"Limite máximo de {max_itens} questões por exportação excedido."
        )

    com_gabarito = resolver_politica_gabarito(usuario, incluir_gabarito)
    perfil_principal = "professor" if "professor" in usuario.perfis else (
        usuario.perfis[0] if usuario.perfis else "estudante"
    )

    pdf = _DocumentoPDFEnade(orientation="P", unit="mm", format="A4")
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 13)
    pdf.multi_cell(
        0,
        7,
        _normalizar_texto_pdf("Caderno de Questões ENADE"),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.set_font("Helvetica", "", 9)
    resumo = (
        f"Usuario: {usuario.username} ({perfil_principal}) | "
        f"Total de questoes: {len(questoes)} | "
        f"Gabarito incluido: {'Sim' if com_gabarito else 'Nao'} | "
        f"Gerado em: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"
    )
    pdf.multi_cell(0, 5, _normalizar_texto_pdf(resumo), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    for indice, q in enumerate(questoes, start=1):
        cabecalho = (
            f"{indice}. Questão {q.numero_questao} ({q.ano} - {q.tipo_conteudo} - "
            f"{q.tipo_questao.capitalize()}) [{q.id}]"
        )
        if q.anulada:
            cabecalho += " [ANULADA]"

        pdf.set_font("Helvetica", "B", 11)
        pdf.multi_cell(0, 6, _normalizar_texto_pdf(cabecalho), new_x="LMARGIN", new_y="NEXT")

        pdf.set_font("Helvetica", "I", 8.5)
        metadados = f"Curso: {q.curso} | Area: {q.area}"
        if q.objetos_conhecimento:
            metadados += f" | Objetos: {', '.join(q.objetos_conhecimento)}"
        pdf.multi_cell(0, 4.5, _normalizar_texto_pdf(metadados), new_x="LMARGIN", new_y="NEXT")

        if q.competencias:
            pdf.multi_cell(
                0,
                4.5,
                _normalizar_texto_pdf(f"Competencias: {'; '.join(q.competencias)}"),
                new_x="LMARGIN",
                new_y="NEXT",
            )
        pdf.ln(1)

        if q.texto_base:
            pdf.set_font("Helvetica", "I", 9.5)
            pdf.multi_cell(
                0,
                5,
                _normalizar_texto_pdf(f"Texto-base: {q.texto_base}"),
                new_x="LMARGIN",
                new_y="NEXT",
            )
            pdf.ln(1)

        pdf.set_font("Helvetica", "", 10)
        _escrever_bloco_texto(pdf, q.enunciado, 5.5)

        if q.imagens_enunciado:
            pdf.ln(1)
            for ref_img in q.imagens_enunciado:
                _inserir_imagem_ou_referencia(
                    pdf,
                    ref_img,
                    q,
                    imagens_base_dir,
                    rotulo="Imagem do enunciado",
                    largura_max=145.0,
                    altura_max=115.0,
                )

        if q.tipo_questao == "objetiva" and q.alternativas:
            pdf.ln(1)
            for alt in q.alternativas:
                pdf.set_font("Helvetica", "", 9.5)
                if alt.texto:
                    _escrever_bloco_texto(pdf, f"({alt.letra}) {alt.texto}", 5)
                else:
                    _escrever_bloco_texto(pdf, f"({alt.letra}) [Alternativa gráfica]", 5)
                if alt.imagem:
                    _inserir_imagem_ou_referencia(
                        pdf,
                        alt.imagem,
                        q,
                        imagens_base_dir,
                        rotulo=f"Imagem alternativa {alt.letra}",
                        largura_max=95.0,
                        altura_max=65.0,
                    )
        elif q.tipo_questao == "discursiva":
            pdf.ln(1)
            pdf.set_font("Helvetica", "I", 9)
            pdf.multi_cell(
                0,
                5,
                _normalizar_texto_pdf("[Questão discursiva — espaço destinado à resposta escrita]"),
                new_x="LMARGIN",
                new_y="NEXT",
            )

        pdf.set_font("Helvetica", "I", 8)
        rastreabilidade = f"Origem: {q.origem.arquivo}, página {q.origem.pagina}"
        if com_gabarito:
            rotulo_gab = "ANULADA" if q.anulada else (q.gabarito or "N/A")
            rastreabilidade += f" | Gabarito: {rotulo_gab}"
        pdf.multi_cell(0, 4.5, _normalizar_texto_pdf(rastreabilidade), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)

    if com_gabarito:
        pdf.set_font("Helvetica", "B", 11)
        pdf.multi_cell(0, 6, _normalizar_texto_pdf("Gabarito Oficial Consolidado"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9.5)
        for indice, q in enumerate(questoes, start=1):
            valor_gab = "ANULADA" if q.anulada else (q.gabarito or "Discursiva / N/A")
            pdf.multi_cell(
                0,
                5,
                _normalizar_texto_pdf(f"{indice}. {q.id}: {valor_gab}"),
                new_x="LMARGIN",
                new_y="NEXT",
            )

    return bytes(pdf.output())
