import { useEffect, useState } from 'react'
import { carregarImagemQuestao } from '../services/questoes'

interface ImagemAutenticadaProps {
  questaoId: string
  caminhoImagem: string
  token?: string
  alt: string
}

interface ResultadoImagem {
  questaoId: string
  caminhoImagem: string
  token: string
  url?: string
  erro?: boolean
}

export function ImagemAutenticada({
  questaoId,
  caminhoImagem,
  token,
  alt,
}: ImagemAutenticadaProps) {
  const [resultado, setResultado] = useState<ResultadoImagem | null>(null)

  const resultadoAtual =
    token &&
    resultado?.questaoId === questaoId &&
    resultado?.caminhoImagem === caminhoImagem &&
    resultado?.token === token
      ? resultado
      : null

  useEffect(() => {
    if (!token) return

    let ativo = true
    let urlTemporaria: string | null = null

    carregarImagemQuestao(questaoId, caminhoImagem, token)
      .then((url) => {
        if (!ativo) {
          URL.revokeObjectURL(url)
          return
        }

        urlTemporaria = url

        setResultado({
          questaoId,
          caminhoImagem,
          token,
          url,
        })
      })
      .catch(() => {
        if (ativo) {
          setResultado({
            questaoId,
            caminhoImagem,
            token,
            erro: true,
          })
        }
      })

    return () => {
      ativo = false

      if (urlTemporaria) {
        URL.revokeObjectURL(urlTemporaria)
      }
    }
  }, [questaoId, caminhoImagem, token])

  if (!token) return null

  if (resultadoAtual?.erro) {
    return <p role="alert">Não foi possível carregar a imagem.</p>
  }

  if (!resultadoAtual?.url) {
    return <p>Carregando imagem...</p>
  }

  return (
    <img
      src={resultadoAtual.url}
      alt={alt}
      className="imagem-questao"
      loading="lazy"
    />
  )
}
