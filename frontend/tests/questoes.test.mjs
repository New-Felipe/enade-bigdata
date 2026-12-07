import assert from 'node:assert/strict'
import { test, mock } from 'node:test'
import {
  buscarQuestoes,
  carregarImagemQuestao,
  obterQuestaoPorId,
  obterUrlImagemQuestao,
} from '../src/services/questoes.ts'

test('apresenta erro adequado quando a API retorna 503', async () => {
  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () => new Response(
      JSON.stringify({
        detail: 'Serviço de busca temporariamente indisponível.',
      }),
      {
        status: 503,
        headers: {
          'Content-Type': 'application/json',
        },
      },
    ),
  )

  try {
    await assert.rejects(
      buscarQuestoes('banco'),
      {
        message: 'O serviço de busca está temporariamente indisponível.',
      },
    )

    assert.equal(fetchMock.mock.callCount(), 1)
  } finally {
    fetchMock.mock.restore()
  }
})


test('retorna questões quando a API responde com sucesso', async () => {
  const dados = {
    total: 1,
    quantidade: 1,
    limite: 10,
    termo: 'banco',
    filtros: {
      ano: null,
      curso: null,
      tipo_questao: null,
      area: 'computação',
      tipo_conteudo: null,
    },
    resultados: [
      {
        score: 1,
        highlight: {},
        questao: {
          id: 'questao-teste-01',
          curso: 'Sistemas de Informação',
          ano: 2023,
          numero_questao: 1,
          tipo_questao: 'objetiva',
          enunciado: 'Questão de teste sobre banco de dados.',
        },
      },
    ],
  }

  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () =>
      new Response(JSON.stringify(dados), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
  )

  try {
    const resultado = await buscarQuestoes('banco')

    assert.equal(resultado.total, 1)
    assert.equal(resultado.resultados[0].questao.ano, 2023)
    assert.equal(resultado.resultados[0].questao.id, 'questao-teste-01')
    assert.equal(fetchMock.mock.callCount(), 1)
  } finally {
    fetchMock.mock.restore()
  }
})


test('envia corretamente os filtros combinados para a API', async () => {
  let urlConsultada = ''

  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async (url) => {
      urlConsultada = String(url)

      return new Response(
        JSON.stringify({
          total: 0,
          quantidade: 0,
          limite: 10,
          termo: 'banco',
          filtros: {
            ano: 2023,
            curso: 'Sistemas de Informação',
            tipo_questao: 'objetiva',
          },
          resultados: [],
        }),
        { status: 200 },
      )
    },
  )

  try {
    await buscarQuestoes('banco', {
      ano: 2023,
      curso: 'Sistemas de Informação',
      tipo_questao: 'objetiva',
      area: 'Computação',
      tipo_conteudo: 'CE',
      limite: 10,
    })

    const url = new URL(urlConsultada, 'http://localhost')

    assert.equal(url.pathname, '/api/questoes')
    assert.equal(url.searchParams.get('termo'), 'banco')
    assert.equal(url.searchParams.get('ano'), '2023')
    assert.equal(
      url.searchParams.get('curso'),
      'Sistemas de Informação',
    )
    assert.equal(url.searchParams.get('tipo_questao'), 'objetiva')
    assert.equal(url.searchParams.get('area'), 'Computação')
    assert.equal(url.searchParams.get('tipo_conteudo'), 'CE')
    assert.equal(url.searchParams.get('limite'), '10')
    assert.equal(fetchMock.mock.callCount(), 1)
  } finally {
    fetchMock.mock.restore()
  }
})


test('consulta uma questão pelo identificador', async () => {
  let urlConsultada = ''

  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async (url) => {
      urlConsultada = String(url)

      return new Response(
        JSON.stringify({
          id: 'enade-sistemas-de-informacao-2023-ce-obj-q01',
          area: 'Computação',
          curso: 'Sistemas de Informação',
          ano: 2023,
          numero_questao: 1,
          tipo_conteudo: 'CE',
          tipo_questao: 'objetiva',
          enunciado: 'Questão sobre banco de dados.',
          alternativas: [],
        }),
        { status: 200 },
      )
    },
  )

  try {
    const questao = await obterQuestaoPorId(
      'enade-sistemas-de-informacao-2023-ce-obj-q01',
    )

    assert.equal(questao.ano, 2023)
    assert.equal(questao.tipo_questao, 'objetiva')
    assert.equal(
      urlConsultada,
      '/api/questoes/enade-sistemas-de-informacao-2023-ce-obj-q01',
    )
    assert.equal(fetchMock.mock.callCount(), 1)
  } finally {
    fetchMock.mock.restore()
  }
})


test('gera URLs de imagens e rejeita caminhos inválidos', () => {
  const id = 'enade-formacao-geral-2017-fg-obj-q01'

  assert.equal(
    obterUrlImagemQuestao(id, 'imagens/questao_01_graficos.png'),
    `/api/questoes/${id}/imagens/questao_01_graficos.png`,
  )

  const caminhosInvalidos = [
    '',
    '../segredo.png',
    'pasta/imagem.png',
    'imagens/../segredo.png',
    'imagens/arquivo.pdf',
  ]

  for (const caminho of caminhosInvalidos) {
    assert.throws(
      () => obterUrlImagemQuestao(id, caminho),
      { message: 'Caminho de imagem inválido.' },
    )
  }
})


test('envia a segunda página preservando os filtros da pesquisa', async () => {
  let urlConsultada = ''

  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async (url) => {
      urlConsultada = String(url)

      return new Response(
        JSON.stringify({
          total: 25,
          quantidade: 10,
          limite: 10,
          pagina: 2,
          termo: 'banco',
          filtros: {
            ano: 2023,
            curso: 'Sistemas de Informação',
            tipo_questao: 'objetiva',
          },
          resultados: [],
        }),
        { status: 200 },
      )
    },
  )

  try {
    const resultado = await buscarQuestoes('banco', {
      ano: 2023,
      curso: 'Sistemas de Informação',
      tipo_questao: 'objetiva',
      limite: 10,
      pagina: 2,
    })

    const url = new URL(urlConsultada, 'http://localhost')

    assert.equal(url.searchParams.get('termo'), 'banco')
    assert.equal(url.searchParams.get('ano'), '2023')
    assert.equal(url.searchParams.get('curso'), 'Sistemas de Informação')
    assert.equal(url.searchParams.get('tipo_questao'), 'objetiva')
    assert.equal(url.searchParams.get('limite'), '10')
    assert.equal(url.searchParams.get('pagina'), '2')

    assert.equal(resultado.pagina, 2)
    assert.equal(resultado.total, 25)
    assert.equal(fetchMock.mock.callCount(), 1)
  } finally {
    fetchMock.mock.restore()
  }
})

test('carrega imagem autenticada com token JWT', async () => {
  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () =>
      new Response(
        new Blob(['imagem de teste'], { type: 'image/png' }),
        { status: 200 },
      ),
  )

  const urlMock = mock.method(
    URL,
    'createObjectURL',
    () => 'blob:imagem-teste',
  )

  try {
    const url = await carregarImagemQuestao(
      'questao-teste-01',
      'imagens/grafico.png',
      'token-teste',
    )

    assert.equal(url, 'blob:imagem-teste')
    assert.equal(fetchMock.mock.callCount(), 1)
    assert.equal(urlMock.mock.callCount(), 1)

    const [urlRequisitada, opcoes] =
      fetchMock.mock.calls[0].arguments

    assert.equal(
      urlRequisitada,
      '/api/questoes/questao-teste-01/imagens/grafico.png',
    )

    assert.equal(
      opcoes.headers.Authorization,
      'Bearer token-teste',
    )
  } finally {
    fetchMock.mock.restore()
    urlMock.mock.restore()
  }
})

test('rejeita imagem quando a API retorna HTTP 401', async () => {
  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () => new Response(null, { status: 401 }),
  )

  try {
    await assert.rejects(
      carregarImagemQuestao(
        'questao-teste-01',
        'imagens/grafico.png',
        'token-invalido',
      ),
      {
        message: 'Não foi possível carregar a imagem da questão.',
      },
    )

    assert.equal(fetchMock.mock.callCount(), 1)
  } finally {
    fetchMock.mock.restore()
  }
})

test('rejeita arquivo que não é uma imagem', async () => {
  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () =>
      new Response('Conteúdo inválido', {
        status: 200,
        headers: {
          'Content-Type': 'text/plain',
        },
      }),
  )

  try {
    await assert.rejects(
      carregarImagemQuestao(
        'questao-teste-01',
        'imagens/grafico.png',
        'token-teste',
      ),
      {
        message: 'O servidor retornou um arquivo de imagem inválido.',
      },
    )

    assert.equal(fetchMock.mock.callCount(), 1)
  } finally {
    fetchMock.mock.restore()
  }
})
