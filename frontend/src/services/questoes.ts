import type { RespostaBuscaQuestoes } from '../types/questao'

export async function buscarQuestoes(
  termo: string,
): Promise<RespostaBuscaQuestoes> {
  const termoNormalizado = termo.trim()

  if (!termoNormalizado) {
    throw new Error('Informe um termo para pesquisar.')
  }

  const parametros = new URLSearchParams({
    termo: termoNormalizado,
  })

  const resposta = await fetch(
    `/api/questoes?${parametros.toString()}`,
  )

  if (!resposta.ok) {
    if (resposta.status === 503) {
      throw new Error('O serviço de busca está temporariamente indisponível.')
    }

    throw new Error('Não foi possível pesquisar as questões.')
  }

  return (await resposta.json()) as RespostaBuscaQuestoes
}
