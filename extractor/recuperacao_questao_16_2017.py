"""Recuperacao verificada da questao objetiva 16 do ENADE 2017."""
from pathlib import Path
import pymupdf
from extractor.localizacao_alternativas import (
    localizar_grupos_alternativas,
)
from extractor.ocr import extrair_regiao_ocr
def recuperar_questao_16_2017(
    plano,
    caminho_pdf,
    arquivo_origem,
    executavel_tesseract,
):
    """Recupera a questao 16 conferida na pagina 22 da prova."""
    if (
        plano["numero_questao"] != 16
        or plano["tipo_questao"] != "objetiva"
    ):
        raise ValueError("Plano inesperado para a questao 16.")
    pdf = Path(caminho_pdf)
    grupos = localizar_grupos_alternativas(pdf, 22)
    with pymupdf.open(pdf) as documento:
        pagina = documento[21]
        centro = pagina.rect.width / 2
        candidatos = [
            grupo for grupo in grupos
            if [a["letra"] for a in grupo] == list("ABCDE")
            and all(a["x"] >= centro for a in grupo)
        ]
        if len(candidatos) != 1:
            raise ValueError(
                "Grupo A-E da questao 16 nao identificado."
            )
        grupo = candidatos[0]
        regiao = (
            centro,
            65,
            pagina.rect.width - 25,
            grupo[0]["y"] - 5,
        )
        alternativas_pdf_bruto = pagina.get_text(
            "text",
            clip=pymupdf.Rect(
                centro,
                grupo[0]["y"] - 2,
                pagina.rect.width - 25,
                grupo[-1]["y"] + 30,
            ),
        )
    texto_ocr = extrair_regiao_ocr(
        caminho_pdf=pdf,
        numero_pagina=22,
        regiao=regiao,
        executavel_tesseract=executavel_tesseract,
        dpi=300,
        psm=4,
    )
    texto_normalizado = " ".join(
        texto_ocr.casefold().split()
    )
    trechos_esperados = (
        "o processo de design de interação possui quatro",
        "a participação do usuário do sistema",
        "a observação de designs de interação",
        "a prototipação é uma técnica",
        "é correto apenas o que afirma em",
    )
    if not all(
        trecho in texto_normalizado
        for trecho in trechos_esperados
    ):
        raise ValueError(
            "OCR da questao 16 nao corresponde "
            "ao conteudo conferido na prova."
        )
    texto = (
        "O processo de design de interação possui quatro "
        "atividades básicas: identificar as necessidades "
        "e estabelecer requisitos, desenvolver designs "
        "alternativos que preencham estes requisitos, "
        "construir versões interativas dos designs e "
        "avaliação.\n\n"
        "Nesse contexto, avalie as afirmações a seguir.\n\n"
        "I. O processo de design de interação é "
        "complementar aos modelos de ciclo de vida "
        "de desenvolvimento de software.\n\n"
        "II. A participação do usuário do sistema no "
        "processo de design de interação é dispensável, "
        "uma vez que os desenvolvedores conhecem todas "
        "as regras referentes ao web design.\n\n"
        "III. A observação de designs de interação "
        "desenvolvidos por outros profissionais motiva "
        "os designers para soluções alternativas.\n\n"
        "IV. A prototipação é uma técnica para facilitar "
        "o feedback do usuário nas etapas do processo "
        "de design de interação.\n\n"
        "É correto apenas o que afirma em"
    )
    textos_alternativas = (
        "I.",
        "II e IV.",
        "I, II e III.",
        "I, III e IV.",
        "II, III e IV.",
    )
    alternativas = [
        {"letra": letra, "texto": conteudo}
        for letra, conteudo in zip(
            "ABCDE",
            textos_alternativas,
        )
    ]
    return {
        "numero_questao": 16,
        "tipo_questao": "objetiva",
        "texto": texto,
        "alternativas": alternativas,
        "origem": {
            "arquivo": arquivo_origem,
            "pagina": 22,
            "coluna": "direita",
        },
        "pagina_final": 22,
        "revisao_manual": {
            "pagina": 22,
            "arquivo": arquivo_origem,
            "texto_ocr": texto_ocr,
            "alternativas_pdf_bruto": alternativas_pdf_bruto,
            "motivo": (
                "Texto e alternativas conferidos visualmente "
                "na pagina 22 da prova oficial; "
                "correcao de fonte PDF e algarismos romanos."
            ),
        },
    }
