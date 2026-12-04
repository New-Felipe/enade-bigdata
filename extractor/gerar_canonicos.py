"""Gera JSONs canonicos a partir das questoes ENADE 2021."""

import json
from pathlib import Path

from jsonschema import Draft202012Validator

from extractor.associacao_gabarito import associar_gabarito
from extractor.conversor import converter_questao_canonica
from extractor.extractor import extrair_paginas
from extractor.gabarito import interpretar_gabarito
from scripts.validar_modelo import CAMINHO_SCHEMA, validar_documento
from extractor.recuperacao import recuperar_questao_33

from extractor.recuperacao_imagens_enunciado import (
    anexar_imagem_enunciado,
)

BASE = Path("data/processed/enade/2021/sistemas_de_informacao")

ENTRADA = BASE / "questoes"
SAIDA = BASE / "questoes_canonicas"
RELATORIO = BASE / "relatorio_processamento.json"

GABARITO_PDF = Path(
    "data/raw/enade/2021/sistemas_de_informacao/"
    "enade_2021_sistemas_de_informacao_gabarito.pdf"
)

PROVA_PDF = Path(
    "data/raw/enade/2021/sistemas_de_informacao/"
    "enade_2021_sistemas_de_informacao_prova.pdf"
)

def main():
    arquivos = sorted(ENTRADA.glob("*.json"))

    if len(arquivos) != 40:
        raise RuntimeError(
            f"Esperadas 40 questoes intermediarias; encontradas {len(arquivos)}."
        )

    paginas = extrair_paginas(str(GABARITO_PDF))
    texto = "\n".join(pagina["texto"] for pagina in paginas)
    registros = interpretar_gabarito(texto)

    schema = json.loads(
        CAMINHO_SCHEMA.read_text(encoding="utf-8")
    )
    validador = Draft202012Validator(schema)

    aprovadas = {}
    pendentes = []

    for arquivo in arquivos:
        questao = json.loads(arquivo.read_text(encoding="utf-8"))

        status = questao.get("validacao_extracao", {}).get("status")

        recuperacao_33 = (
            questao.get("numero_questao") == 33
            and questao.get("tipo_questao") == "objetiva"
            and status == "revisao_necessaria"
            and questao.get("origem", {}).get("pagina") == 36
            and questao.get("pagina_final") == 37
            and questao.get("origem", {}).get("arquivo") == PROVA_PDF.name
        )

        if recuperacao_33:
            try:
                questao = recuperar_questao_33(
                    questao,
                    PROVA_PDF,
                    SAIDA / "imagens",
                )
                status = "recuperado_com_imagens"
            except (ValueError, OSError) as erro:
                pendentes.append({
                    "arquivo": arquivo.name,
                    "motivo": f"Falha na recuperacao: {erro}",
                })
                continue

        if status not in (
            "extraido_textualmente",
            "recuperado_com_imagens",
        ):
            pendentes.append({
                "arquivo": arquivo.name,
                "motivo": f"Extracao: {status}",
            })
            continue

        try:
            # Recupera o diagrama UML da objetiva 09 de 2021.
            if (
                questao.get("tipo_questao") == "objetiva"
                and questao.get("numero_questao") == 9
                and questao.get("origem", {}).get("pagina") == 17
                and questao.get("origem", {}).get("arquivo") == PROVA_PDF.name
            ):
                questao = anexar_imagem_enunciado(
                    questao=questao,
                    caminho_pdf=PROVA_PDF,
                    pasta_saida=SAIDA,
                    recorte=(85, 148, 475, 359),
                    nome_arquivo="enade-2021-ce-obj-q09-diagrama-uml.png",
                )
                        # Recupera o grafico da objetiva 10 de 2021.
            if (
                questao.get("tipo_questao") == "objetiva"
                and questao.get("numero_questao") == 10
                and questao.get("origem", {}).get("pagina") == 18
                and questao.get("origem", {}).get("arquivo") == PROVA_PDF.name
            ):
                questao = anexar_imagem_enunciado(
                    questao=questao,
                    caminho_pdf=PROVA_PDF,
                    pasta_saida=SAIDA,
                    recorte=(20, 184, 545, 468),
                    nome_arquivo="enade-2021-ce-obj-q10-grafico.png",
                )
                            # Recupera o esquema relacional da objetiva 21 de 2021.
            if (
                questao.get("tipo_questao") == "objetiva"
                and questao.get("numero_questao") == 21
                and questao.get("origem", {}).get("pagina") == 24
                and questao.get("origem", {}).get("arquivo") == PROVA_PDF.name
            ):
                questao = anexar_imagem_enunciado(
                    questao=questao,
                    caminho_pdf=PROVA_PDF,
                    pasta_saida=SAIDA,
                    recorte=(20, 129, 550, 225),
                    nome_arquivo="enade-2021-ce-obj-q21-esquema-relacional.png",
                )
                            # Recupera o diagrama de sequencia UML da objetiva 32.
            if (
                questao.get("tipo_questao") == "objetiva"
                and questao.get("numero_questao") == 32
                and questao.get("origem", {}).get("pagina") == 35
                and questao.get("origem", {}).get("arquivo") == PROVA_PDF.name
            ):
                questao = anexar_imagem_enunciado(
                    questao=questao,
                    caminho_pdf=PROVA_PDF,
                    pasta_saida=SAIDA,
                    recorte=(20, 140, 550, 493),
                    nome_arquivo="enade-2021-ce-obj-q32-diagrama-sequencia.png",
                )

            associada = associar_gabarito(questao, registros)
            documento = converter_questao_canonica(associada, 2021)
            erros = validar_documento(validador, documento)

            if erros:
                pendentes.append({
                    "arquivo": arquivo.name,
                    "motivo": "; ".join(erros),
                })
                continue

            identificador = documento["id"]

            if identificador in aprovadas:
                raise RuntimeError(
                    f"Identificador canonico duplicado: {identificador}"
                )

            aprovadas[identificador] = documento

        except (ValueError, KeyError, TypeError, OSError) as erro:
            pendentes.append({
                "arquivo": arquivo.name,
                "motivo": str(erro),
            })

    SAIDA.mkdir(parents=True, exist_ok=True)

    for identificador, documento in sorted(aprovadas.items()):
        caminho = SAIDA / f"{identificador}.json"
        caminho.write_text(
            json.dumps(documento, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    relatorio = {
        "ano": 2021,
        "curso": "Sistemas de Informação",
        "total_analisado": len(arquivos),
        "total_aprovado": len(aprovadas),
        "total_pendente": len(pendentes),
        "pendentes": pendentes,
    }

    RELATORIO.write_text(
        json.dumps(relatorio, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"Questoes analisadas: {len(arquivos)}")
    print(f"JSONs canonicos gerados: {len(aprovadas)}")
    print(f"Pendentes de revisao: {len(pendentes)}")
    print(f"Diretorio de saida: {SAIDA}")
    print(f"Relatorio: {RELATORIO}")


if __name__ == "__main__":
    main()
