"""Publica um lote de questões ENADE canônicas (JSON) no Apache Kafka.

Ponte reproduzível entre a saída canônica do extrator (`extractor/gerar_canonicos*.py`)
e o tópico Kafka (`enade-questoes`), reutilizando a validação oficial do modelo
(`scripts/validar_modelo.py`) e a configuração de segurança SASL_SSL/GSSAPI de
`producer/publicar_questao.py`.

Semântica de entrega e idempotência:
- A reexecução do publicador envia novas mensagens ao tópico Kafka (o broker não
  elimina automaticamente mensagens repetidas entre execuções distintas).
- A idempotência quanto ao estado final do acervo é garantida no destino
  (Elasticsearch), onde o consumidor indexa cada documento utilizando `_id = id`
  determinístico (semântica *at-least-once* com escrita idempotente).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Callable

from jsonschema import Draft202012Validator
from kafka import KafkaProducer

RAIZ_PROJETO = Path(__file__).resolve().parent.parent
if str(RAIZ_PROJETO) not in sys.path:
    sys.path.insert(0, str(RAIZ_PROJETO))

from producer.publicar_questao import (  # noqa: E402
    SERVIDOR_KAFKA,
    TOPICO,
    carregar_opcoes_kafka_seguranca,
    extrair_id_questao,
)
from scripts.validar_modelo import CAMINHO_SCHEMA, validar_documento  # noqa: E402

logger = logging.getLogger(__name__)


def listar_arquivos_canonicos(diretorio: Path, recursivo: bool = False) -> list[Path]:
    """Lista arquivos JSON ordenados de forma determinística em um diretório."""
    if not diretorio.exists() or not diretorio.is_dir():
        raise FileNotFoundError(
            f"Diretório de questões canônicas não encontrado: {diretorio}"
        )

    padrao = "**/*.json" if recursivo else "*.json"
    arquivos = sorted(
        caminho
        for caminho in diretorio.glob(padrao)
        if caminho.is_file() and caminho.name != "relatorio_processamento.json"
    )
    if not arquivos:
        raise FileNotFoundError(
            f"Nenhum arquivo JSON canônico encontrado em: {diretorio}"
        )
    return arquivos


def carregar_e_validar_lote(
    arquivos: list[Path],
    caminho_schema: Path = CAMINHO_SCHEMA,
) -> tuple[list[tuple[Path, str, dict[str, Any]]], list[dict[str, Any]]]:
    """Carrega e valida todos os documentos contra o JSON Schema e regras semânticas."""
    schema = json.loads(caminho_schema.read_text(encoding="utf-8"))
    validador = Draft202012Validator(schema)

    validos: list[tuple[Path, str, dict[str, Any]]] = []
    erros: list[dict[str, Any]] = []
    ids_vistos: set[str] = set()

    for arquivo in arquivos:
        try:
            questao = json.loads(arquivo.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as erro:
            erros.append({"arquivo": str(arquivo), "erros": [f"Falha ao ler JSON: {erro}"]})
            continue

        problemas = validar_documento(validador, questao)
        if problemas:
            erros.append({"arquivo": str(arquivo), "erros": problemas})
            continue

        try:
            id_questao = extrair_id_questao(questao)
        except ValueError as erro:
            erros.append({"arquivo": str(arquivo), "erros": [str(erro)]})
            continue

        if id_questao in ids_vistos:
            erros.append(
                {
                    "arquivo": str(arquivo),
                    "erros": [f"Identificador canônico duplicado no lote: {id_questao}"],
                }
            )
            continue

        ids_vistos.add(id_questao)
        validos.append((arquivo, id_questao, questao))

    return validos, erros


def publicar_lote_canonico(
    diretorio: Path,
    *,
    topico: str | None = None,
    bootstrap_servers: str | None = None,
    recursivo: bool = False,
    dry_run: bool = False,
    ignorar_invalidos: bool = False,
    timeout_envio_s: int = 30,
    caminho_schema: Path = CAMINHO_SCHEMA,
    produtor_factory: Callable[..., Any] = KafkaProducer,
) -> dict[str, Any]:
    """Valida e publica um lote de questões canônicas no tópico Kafka configurado."""
    topico_alvo = (topico or os.getenv("KAFKA_TOPICO") or "").strip() or TOPICO
    servidor = (
        bootstrap_servers or os.getenv("KAFKA_BOOTSTRAP_SERVERS") or ""
    ).strip() or SERVIDOR_KAFKA

    arquivos = listar_arquivos_canonicos(diretorio, recursivo=recursivo)
    validos, erros_validacao = carregar_e_validar_lote(
        arquivos,
        caminho_schema=caminho_schema,
    )

    relatorio: dict[str, Any] = {
        "diretorio": str(diretorio),
        "topico": topico_alvo,
        "dry_run": dry_run,
        "total_arquivos": len(arquivos),
        "validos": len(validos),
        "invalidos": len(erros_validacao),
        "publicados": 0,
        "falhas_envio": 0,
        "ids_publicados": [],
        "erros_validacao": erros_validacao,
        "erros_envio": [],
    }

    if erros_validacao and not ignorar_invalidos:
        logger.error(
            "Lote rejeitado na validação prévia: %d arquivo(s) inválido(s) de %d.",
            len(erros_validacao),
            len(arquivos),
        )
        return relatorio

    if dry_run or not validos:
        logger.info(
            "Validação concluída (dry_run=%s): %d válidos, %d inválidos.",
            dry_run,
            len(validos),
            len(erros_validacao),
        )
        return relatorio

    opcoes_seguranca = carregar_opcoes_kafka_seguranca()
    produtor = None
    try:
        produtor = produtor_factory(
            bootstrap_servers=servidor,
            acks="all",
            retries=3,
            **opcoes_seguranca,
        )

        for arquivo, id_questao, questao in validos:
            try:
                payload = json.dumps(questao, ensure_ascii=False).encode("utf-8")
                resultado = produtor.send(
                    topico_alvo,
                    key=id_questao.encode("utf-8"),
                    value=payload,
                ).get(timeout=timeout_envio_s)

                relatorio["publicados"] += 1
                relatorio["ids_publicados"].append(id_questao)
                logger.info(
                    "Questão publicada: id=%s topico=%s particao=%s offset=%s",
                    id_questao,
                    getattr(resultado, "topic", topico_alvo),
                    getattr(resultado, "partition", "?"),
                    getattr(resultado, "offset", "?"),
                )
            except Exception as erro:
                relatorio["falhas_envio"] += 1
                relatorio["erros_envio"].append(
                    {
                        "arquivo": str(arquivo),
                        "id": id_questao,
                        "erro": f"{type(erro).__name__}: {erro}",
                    }
                )
                logger.exception(
                    "Falha ao publicar questão: id=%s arquivo=%s",
                    id_questao,
                    arquivo.name,
                )

        if hasattr(produtor, "flush"):
            try:
                produtor.flush(timeout=timeout_envio_s)
            except Exception as erro:
                relatorio["falhas_envio"] += 1
                relatorio["erros_envio"].append(
                    {
                        "arquivo": "<flush>",
                        "id": "<flush>",
                        "erro": f"{type(erro).__name__}: {erro}",
                    }
                )
                logger.exception("Falha ao executar flush do produtor Kafka.")
    finally:
        if produtor is not None:
            try:
                produtor.close()
                logger.info("Conexão do produtor em lote encerrada.")
            except Exception:
                logger.exception("Falha ao encerrar conexão do produtor em lote.")

    return relatorio


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Valida e publica um diretório de questões ENADE canônicas no Apache Kafka."
    )
    dir_env = (os.getenv("QUESTOES_CANONICAS_DIR") or "").strip()
    parser.add_argument(
        "--diretorio",
        type=Path,
        default=Path(dir_env) if dir_env else None,
        required=not bool(dir_env),
        help="Diretório contendo os arquivos JSON canônicos gerados pelo extrator.",
    )
    parser.add_argument(
        "--topico",
        default=None,
        help="Tópico Kafka de destino (padrão: KAFKA_TOPICO ou 'enade-questoes').",
    )
    parser.add_argument(
        "--bootstrap-servers",
        default=None,
        help="Endereço do broker Kafka (padrão: KAFKA_BOOTSTRAP_SERVERS ou 'localhost:29092').",
    )
    parser.add_argument(
        "--recursivo",
        action="store_true",
        help="Percorre subdiretórios em busca de arquivos JSON canônicos.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Executa somente a validação contra o schema canônico sem conectar ao Kafka.",
    )
    parser.add_argument(
        "--ignorar-invalidos",
        action="store_true",
        help="Publica os documentos válidos mesmo se houver arquivos inválidos no diretório.",
    )
    parser.add_argument(
        "--relatorio-saida",
        type=Path,
        default=None,
        help="Caminho opcional para gravar o relatório JSON da execução.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    logging.getLogger("kafka").setLevel(logging.WARNING)

    args = _parse_args(argv)
    try:
        relatorio = publicar_lote_canonico(
            args.diretorio,
            topico=args.topico,
            bootstrap_servers=args.bootstrap_servers,
            recursivo=args.recursivo,
            dry_run=args.dry_run,
            ignorar_invalidos=args.ignorar_invalidos,
        )
    except FileNotFoundError as erro:
        logger.error("%s", erro)
        print(f"Erro: {erro}", file=sys.stderr)
        return 1

    if args.relatorio_saida is not None:
        args.relatorio_saida.parent.mkdir(parents=True, exist_ok=True)
        args.relatorio_saida.write_text(
            json.dumps(relatorio, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    print(
        f"Arquivos={relatorio['total_arquivos']} | "
        f"Validos={relatorio['validos']} | "
        f"Invalidos={relatorio['invalidos']} | "
        f"Publicados={relatorio['publicados']} | "
        f"FalhasEnvio={relatorio['falhas_envio']} | "
        f"DryRun={relatorio['dry_run']}"
    )

    if relatorio["falhas_envio"] > 0:
        return 1
    if relatorio["invalidos"] > 0 and not args.ignorar_invalidos:
        return 1
    if relatorio["validos"] == 0 and relatorio["invalidos"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
