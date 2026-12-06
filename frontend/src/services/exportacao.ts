export async function exportarListaJSON(
  token: string,
  incluirGabarito = false,
): Promise<Blob> {
  const rota = incluirGabarito
    ? '/api/lista/exportar/json?incluir_gabarito=true'
    : '/api/lista/exportar/json'

  const resposta = await fetch(rota, {
    method: 'GET',
    headers: {
      Authorization: `Bearer ${token}`,
    },
  })

  if (!resposta.ok) {
    if (resposta.status === 401) {
      throw new Error('Sessão expirada ou não autenticada.')
    }

    if (resposta.status === 403) {
      throw new Error('Você não tem permissão para exportar esta lista.')
    }

    if (resposta.status === 404) {
      throw new Error('Sessão ou questão não encontrada.')
    }

    if (resposta.status === 422) {
      throw new Error('A lista está vazia ou excede o limite de exportação.')
    }

    if (resposta.status === 503) {
      throw new Error('O serviço de exportação está indisponível.')
    }

    throw new Error('Não foi possível exportar a lista de questões.')
  }

  const tipoConteudo = resposta.headers.get('Content-Type') ?? ''

  if (!tipoConteudo.toLowerCase().startsWith('application/json')) {
    throw new Error('O servidor retornou um arquivo JSON inválido.')
  }

  return resposta.blob()
}

export async function exportarListaPDF(
  token: string,
  incluirGabarito = false,
): Promise<Blob> {
  const rota = incluirGabarito
    ? '/api/lista/exportar/pdf?incluir_gabarito=true'
    : '/api/lista/exportar/pdf'

  const resposta = await fetch(rota, {
    method: 'GET',
    headers: {
      Authorization: `Bearer ${token}`,
    },
  })

  if (!resposta.ok) {
    if (resposta.status === 401) {
      throw new Error('Sessão expirada ou não autenticada.')
    }

    if (resposta.status === 403) {
      throw new Error('Você não tem permissão para exportar esta lista.')
    }

    if (resposta.status === 404) {
      throw new Error('Sessão ou questão não encontrada.')
    }

    if (resposta.status === 422) {
      throw new Error('A lista está vazia ou excede o limite de exportação.')
    }

    if (resposta.status === 503) {
      throw new Error('O serviço de exportação está indisponível.')
    }

    throw new Error('Não foi possível exportar a lista em PDF.')
  }

  const tipoConteudo = resposta.headers.get('Content-Type') ?? ''

  if (!tipoConteudo.toLowerCase().startsWith('application/pdf')) {
    throw new Error('O servidor retornou um arquivo PDF inválido.')
  }

  return resposta.blob()
}
