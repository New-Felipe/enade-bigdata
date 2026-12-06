import { useEffect, useRef, useState, type FormEvent } from 'react'
import {
  buscarQuestoes,
  obterQuestaoPorId,
} from './services/questoes'
import type { Questao, RespostaBuscaQuestoes } from './types/questao'
import { realizarLogin, type RespostaLogin } from './services/auth'
import { ImagemAutenticada } from './components/ImagemAutenticada'
import {
  exportarListaJSON,
  exportarListaPDF,
} from './services/exportacao'
import {
  adicionarQuestaoLista,
  obterListaQuestoes,
  removerQuestaoLista,
  type SessaoLista,
} from './services/lista'
import './App.css'

function App() {
  const [usuarioLogin, setUsuarioLogin] = useState('')
  const [senhaLogin, setSenhaLogin] = useState('')
  const [sessao, setSessao] = useState<RespostaLogin | null>(null)
  const geracaoSessaoRef = useRef(0)
  const [consultaLista, setConsultaLista] = useState<{
    token: string
    lista?: SessaoLista
    erro?: string
  } | null>(null)
  const [incluirGabarito, setIncluirGabarito] = useState(false)
  const [exportandoJSON, setExportandoJSON] = useState(false)
  const [exportandoPDF, setExportandoPDF] = useState(false)
  const [erroExportacao, setErroExportacao] = useState<string | null>(null)
  const [carregandoLogin, setCarregandoLogin] = useState(false)
  const [erroLogin, setErroLogin] = useState<string | null>(null)
  const [termo, setTermo] = useState('')
  const [ano, setAno] = useState('')
  const [area, setArea] = useState('')
  const [tipoConteudo, setTipoConteudo] = useState<'' | 'FG' | 'CE'>('')
  const [curso, setCurso] = useState('')
  const [tipoQuestao, setTipoQuestao] = useState<
    '' | 'objetiva' | 'discursiva'
  >('')
  const [limite, setLimite] = useState(10)

  const [questoesSelecionadas, setQuestoesSelecionadas] = useState<Questao[]>([])

  useEffect(() => {
    const token = sessao?.access_token

    if (!token) return

    let ativo = true

    obterListaQuestoes(token)
      .then((lista) => {
        if (ativo) {
          setConsultaLista({ token, lista })
          setQuestoesSelecionadas(lista.itens ?? [])
        }
      })
      .catch((erro: unknown) => {
        if (ativo) {
          setConsultaLista({
            token,
            erro:
              erro instanceof Error
                ? erro.message
                : 'Erro ao consultar a lista de questões.',
          })
        }
      })

    return () => {
      ativo = false
    }
  }, [sessao?.access_token])
  const [resultado, setResultado] = useState<RespostaBuscaQuestoes | null>(null)
  const [carregando, setCarregando] = useState(false)
  const [erro, setErro] = useState<string | null>(null)
  const [questaoDetalhada, setQuestaoDetalhada] = useState<Questao | null>(null)
  const [carregandoDetalhes, setCarregandoDetalhes] = useState<string | null>(null)
  const [erroDetalhes, setErroDetalhes] = useState<{
  id: string
  mensagem: string
  } | null>(null)

  async function handleLogin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (!usuarioLogin.trim() || !senhaLogin) {
      setErroLogin('Informe o usuário e a senha.')
      return
    }

    setCarregandoLogin(true)
    setErroLogin(null)

    try {
      const dados = await realizarLogin(usuarioLogin.trim(), senhaLogin)
      geracaoSessaoRef.current += 1
      setSessao(dados)
      setSenhaLogin('')
    } catch (error) {
      setSessao(null)
      setErroLogin(
        error instanceof Error
          ? error.message
          : 'Ocorreu um erro inesperado ao realizar o login.',
      )
    } finally {
      setCarregandoLogin(false)
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (!termo.trim()) return

    setCarregando(true)
    setErro(null)
    setResultado(null)

    try {
      const dados = await buscarQuestoes(termo, {
        ano: ano ? Number(ano) : undefined,
        curso: curso.trim() || undefined,
        tipo_questao: tipoQuestao || undefined,
        area: area.trim() || undefined,
        tipo_conteudo: tipoConteudo || undefined,
        limite,
        pagina: 1,
      }, sessao?.access_token)
      setResultado(dados)
    } catch (error) {
      setErro(
        error instanceof Error
          ? error.message
          : 'Ocorreu um erro inesperado.',
      )
    } finally {
      setCarregando(false)
    }
  }


  async function mudarPagina(novaPagina: number) {
    if (!resultado || carregando || novaPagina < 1) return

    const totalPaginas = Math.ceil(resultado.total / resultado.limite)

    if (novaPagina > totalPaginas) return

    setCarregando(true)
    setErro(null)

    try {
      const dados = await buscarQuestoes(resultado.termo, {
        ano: resultado.filtros.ano ?? undefined,
        curso: resultado.filtros.curso ?? undefined,
        tipo_questao: resultado.filtros.tipo_questao ?? undefined,
        area: resultado.filtros.area ?? undefined,
        tipo_conteudo: resultado.filtros.tipo_conteudo ?? undefined,
        limite: resultado.limite,
        pagina: novaPagina,
      }, sessao?.access_token)

      setResultado(dados)
      setQuestaoDetalhada(null)
      setErroDetalhes(null)
    } catch (error) {
      setErro(
        error instanceof Error
          ? error.message
          : 'Não foi possível carregar a página solicitada.',
      )
    } finally {
      setCarregando(false)
    }
  }

  async function handleVerDetalhes(id: string) {
    setCarregandoDetalhes(id)
    setErroDetalhes(null)
    setQuestaoDetalhada(null)

    try {
      const questao = await obterQuestaoPorId(id, sessao?.access_token)
      setQuestaoDetalhada(questao)
    } catch (error) {
      setErroDetalhes({
        id,
        mensagem:
          error instanceof Error
            ? error.message
            : 'Erro inesperado ao carregar a questão.',
      })
    } finally {
      setCarregandoDetalhes(null)
    }
  }


async function adicionarQuestao(questao: Questao) {
  const token = sessao?.access_token
  const geracaoInicial = geracaoSessaoRef.current

  if (!token) {
    setErroLogin('Faça login para adicionar questões à lista persistente.')
    return
  }

  if (questoesSelecionadas.some((item) => item.id === questao.id)) {
    return
  }

  try {
    const resposta = await adicionarQuestaoLista(questao.id, token)

    if (geracaoSessaoRef.current !== geracaoInicial) return

    setConsultaLista((atual) =>
      atual?.token === token
        ? { token, lista: resposta }
        : atual,
    )

    setQuestoesSelecionadas((atuais) => {
      if (atuais.some((item) => item.id === questao.id)) {
        return atuais
      }

      return [...atuais, questao]
    })
  } catch (error) {
    if (geracaoSessaoRef.current !== geracaoInicial) return

    const mensagem =
      error instanceof Error
        ? error.message
        : 'Não foi possível adicionar a questão à lista persistente.'

    setConsultaLista((atual) =>
      atual?.token === token
        ? { ...atual, erro: mensagem }
        : atual,
    )
  }
}

async function removerQuestao(id: string) {
  const token = sessao?.access_token
  const geracaoInicial = geracaoSessaoRef.current

  if (!token) {
    setQuestoesSelecionadas((atuais) =>
      atuais.filter((questao) => questao.id !== id),
    )
    return
  }

  const listaPersistente =
    consultaLista?.token === token ? consultaLista.lista : null

  if (!listaPersistente) {
    return
  }

  if (!listaPersistente.questoes.includes(id)) {
    setQuestoesSelecionadas((atuais) =>
      atuais.filter((questao) => questao.id !== id),
    )
    return
  }

  try {
    const resposta = await removerQuestaoLista(id, token)
    if (geracaoSessaoRef.current !== geracaoInicial) return

    setConsultaLista((atual) =>
      atual?.token === token
        ? { token, lista: resposta }
        : atual,
    )

    setQuestoesSelecionadas((atuais) =>
      atuais.filter((questao) => questao.id !== id),
    )
  } catch (error) {
    if (geracaoSessaoRef.current !== geracaoInicial) return
    const mensagem =
      error instanceof Error
        ? error.message
        : 'Não foi possível remover a questão da lista persistente.'

    setConsultaLista((atual) =>
      atual?.token === token
        ? { ...atual, erro: mensagem }
        : atual,
    )
  }
}

async function exportarQuestoesJSON() {
  const token = sessao?.access_token

  if (!token || exportandoJSON || questoesSelecionadas.length === 0) {
    return
  }

  const geracaoInicial = geracaoSessaoRef.current

  setExportandoJSON(true)
  setErroExportacao(null)

  try {
    const arquivo = await exportarListaJSON(
      token,
      sessao?.perfis.includes('professor') === true && incluirGabarito,
    )

    if (geracaoSessaoRef.current !== geracaoInicial) return

    const url = URL.createObjectURL(arquivo)

    try {
      const link = document.createElement('a')

      link.href = url
      link.download = 'enade-questoes.json'

      document.body.appendChild(link)
      link.click()
      link.remove()
    } finally {
      URL.revokeObjectURL(url)
    }
  } catch (error) {
    if (geracaoSessaoRef.current !== geracaoInicial) return

    setErroExportacao(
      error instanceof Error
        ? error.message
        : 'Não foi possível exportar a lista de questões.',
    )
  } finally {
    if (geracaoSessaoRef.current === geracaoInicial) {
      setExportandoJSON(false)
    }
  }
}

async function exportarQuestoesPDF() {
  const token = sessao?.access_token

  if (
    !token ||
    exportandoPDF ||
    exportandoJSON ||
    questoesSelecionadas.length === 0
  ) {
    return
  }

  const geracaoInicial = geracaoSessaoRef.current

  setExportandoPDF(true)
  setErroExportacao(null)

  try {
    const arquivo = await exportarListaPDF(
      token,
      sessao?.perfis.includes('professor') === true && incluirGabarito,
    )

    if (geracaoSessaoRef.current !== geracaoInicial) return

    const url = URL.createObjectURL(arquivo)

    try {
      const link = document.createElement('a')

      link.href = url
      link.download = 'enade-questoes.pdf'

      document.body.appendChild(link)
      link.click()
      link.remove()
    } finally {
      URL.revokeObjectURL(url)
    }
  } catch (error) {
    if (geracaoSessaoRef.current !== geracaoInicial) return

    setErroExportacao(
      error instanceof Error
        ? error.message
        : 'Não foi possível exportar a lista em PDF.',
    )
  } finally {
    if (geracaoSessaoRef.current === geracaoInicial) {
      setExportandoPDF(false)
    }
  }
}

  return (
    <main>
      <header>
        <h1>ENADE Big Data</h1>
        <p>Plataforma de pesquisa e organização de questões do ENADE.</p>
      </header>

      <section aria-labelledby="titulo-login">
        <h2 id="titulo-login">Autenticação</h2>

        {sessao ? (
          <div>
            <p>
              Conectado como <strong>{sessao.username}</strong>
            </p>
            <p>Perfil: {sessao.perfis.join(', ')}</p>

            {consultaLista?.token !== sessao.access_token ? (
              <p>Consultando lista persistente...</p>
            ) : consultaLista.erro ? (
              <p role="alert">{consultaLista.erro}</p>
            ) : consultaLista.lista ? (
              <p>
                Lista persistente: {consultaLista.lista.total} questão(ões)
                de {consultaLista.lista.limite_itens} permitidas.
              </p>
            ) : (
              <p>Consultando lista persistente...</p>
            )}
          <button
            type="button"
            onClick={() => {
              geracaoSessaoRef.current += 1
              setSessao(null)
              setConsultaLista(null)
              setQuestoesSelecionadas([])
              setExportandoJSON(false)
              setErroExportacao(null)
              setExportandoPDF(false)
              setIncluirGabarito(false)
            }}
          >
            Sair
          </button>
          </div>
        ) : (
          <form onSubmit={handleLogin}>
            <label htmlFor="usuario-login">Usuário</label>
            <input
              id="usuario-login"
              type="text"
              autoComplete="username"
              value={usuarioLogin}
              onChange={(event) => setUsuarioLogin(event.target.value)}
              required
            />

            <label htmlFor="senha-login">Senha</label>
            <input
              id="senha-login"
              type="password"
              autoComplete="current-password"
              value={senhaLogin}
              onChange={(event) => setSenhaLogin(event.target.value)}
              required
            />

            <button type="submit" disabled={carregandoLogin}>
              {carregandoLogin ? 'Entrando...' : 'Entrar'}
            </button>

            {erroLogin && <p role="alert">{erroLogin}</p>}
          </form>
        )}
      </section>

      <section aria-labelledby="titulo-busca">
        <h2 id="titulo-busca">Pesquisar questões</h2>
        <p>
          Encontre questões por palavras-chave e explore o acervo
          de provas do ENADE.
        </p>

        <form onSubmit={handleSubmit}>
          <label htmlFor="termo-busca">Termo de pesquisa</label>

          <input
            id="termo-busca"
            type="search"
            value={termo}
            onChange={(event) => setTermo(event.target.value)}
            placeholder="Ex.: banco de dados"
            required
          />

          <fieldset className="filtros-busca">
            <legend>Filtros de pesquisa</legend>

            <div className="filtros-grid">
              <div className="filtro-campo">
                <label htmlFor="filtro-ano">Ano</label>
                <input
                  id="filtro-ano"
                  type="number"
                  min="2004"
                  max="2100"
                  placeholder="Ex.: 2023"
                  value={ano}
                  onChange={(event) => setAno(event.target.value)}
                />
              </div>

              <div className="filtro-campo">
                <label htmlFor="filtro-curso">Curso</label>
                <input
                  id="filtro-curso"
                  type="text"
                  placeholder="Ex.: Sistemas de Informação"
                  value={curso}
                  onChange={(event) => setCurso(event.target.value)}
                />
              </div>

              <div>
                <label htmlFor="filtro-area">Área de conhecimento</label>
                <input
                  id="filtro-area"
                  type="text"
                  value={area}
                  onChange={(event) => setArea(event.target.value)}
                  placeholder="Ex.: Computação"
                />
              </div>

              <div className="filtro-campo">
                <label htmlFor="filtro-conteudo">Tipo de conteúdo</label>
                <select
                  id="filtro-conteudo"
                  value={tipoConteudo}
                  onChange={(event) =>
                    setTipoConteudo(event.target.value as '' | 'FG' | 'CE')
                  }
                >
                  <option value="">Todos os conteúdos</option>
                  <option value="FG">Formação Geral (FG)</option>
                  <option value="CE">Componente Específico (CE)</option>
                </select>
              </div>

              <div className="filtro-campo">
                <label htmlFor="filtro-tipo">Tipo de questão</label>
                <select
                  id="filtro-tipo"
                  value={tipoQuestao}
                  onChange={(event) =>
                    setTipoQuestao(
                      event.target.value as '' | 'objetiva' | 'discursiva',
                    )
                  }
                >
                  <option value="">Todos os tipos</option>
                  <option value="objetiva">Objetiva</option>
                  <option value="discursiva">Discursiva</option>
                </select>
              </div>

              <div className="filtro-campo">
                <label htmlFor="filtro-limite">Quantidade de resultados</label>
                <select
                  id="filtro-limite"
                  value={limite}
                  onChange={(event) => setLimite(Number(event.target.value))}
                >
                  <option value={10}>10 questões</option>
                  <option value={20}>20 questões</option>
                  <option value={30}>30 questões</option>
                  <option value={50}>50 questões</option>
                </select>
              </div>
            </div>
          </fieldset>
          <button type="submit" disabled={carregando}>
            {carregando ? 'Pesquisando...' : 'Pesquisar'}
          </button>
        </form>
      </section>

      {erro && (
        <section role="alert">
          <h2>Erro na pesquisa</h2>
          <p>{erro}</p>
        </section>
      )}

      {resultado && (
        <section aria-labelledby="titulo-resultados" aria-live="polite">
          <h2 id="titulo-resultados">Resultados da pesquisa</h2>

        <p>
          {resultado.total}{' '}
          {resultado.total === 1
            ? 'questão encontrada'
            : 'questões encontradas'}{' '}
          para "{resultado.termo}".
        </p>

          {resultado.resultados.length === 0 ? (
            <p>Nenhuma questão encontrada para esse termo.</p>
          ) : (
            <div>
              {resultado.resultados.map(({ questao }) => (
                <article key={questao.id}>
                  <h3>
                    Questão {questao.numero_questao} — {questao.ano}
                  </h3>

                    <p>
                      {questao.curso} | {questao.tipo_questao}
                    </p>

                    {questao.texto_base && (
                      <div className="texto-base">
                        <strong>Texto-base</strong>
                        <p>{questao.texto_base}</p>
                      </div>
                    )}

                    <p>{questao.enunciado}</p>

                    {questao.imagens_enunciado?.map((caminhoImagem) => (
                      <ImagemAutenticada
                        key={`${sessao?.access_token ?? 'sem-sessao'}:${questao.id}:${caminhoImagem}`}
                        questaoId={questao.id}
                        caminhoImagem={caminhoImagem}
                        token={sessao?.access_token}
                        alt={`Imagem do enunciado da questão ${questao.numero_questao}`}
                      />
                    ))}

                    {questao.tipo_questao === 'objetiva' &&
                      questao.alternativas &&
                      questao.alternativas.length > 0 && (
                        <div className="alternativas">
                          <h4>Alternativas</h4>

                          <ol>
                              {questao.alternativas.map((alternativa) => (
                                <li key={alternativa.letra}>
                                  <strong>{alternativa.letra})</strong>{' '}
                                  {alternativa.texto}

                                  {alternativa.imagem && (
                                    <ImagemAutenticada
                                      questaoId={questao.id}
                                      caminhoImagem={alternativa.imagem}
                                      token={sessao?.access_token}
                                      alt={`Imagem da alternativa ${alternativa.letra} da questão ${questao.numero_questao}`}
                                    />
                                  )}
                                </li>
                            ))}
                          </ol>
                        </div>
                      )}

                        <button
                          type="button"
                          className="botao-lista"
                          disabled={
                            !sessao ||
                            questoesSelecionadas.some((item) => item.id === questao.id)
                          }
                          onClick={() => adicionarQuestao(questao)}
                        >
                        {questoesSelecionadas.some(
                          (item) => item.id === questao.id,
                        )
                          ? 'Adicionada à lista'
                          : 'Adicionar à lista'}
                      </button>

                      <button
                        type="button"
                        className="botao-detalhes"
                        disabled={carregandoDetalhes === questao.id}
                        onClick={() => void handleVerDetalhes(questao.id)}
                      >
                        {carregandoDetalhes === questao.id
                          ? 'Carregando detalhes...'
                          : 'Ver detalhes'}
                      </button>

                      {questaoDetalhada?.id === questao.id && (
                        <div className="detalhes-questao">
                          <h4>Informações da questão</h4>
                          <p><strong>Área:</strong> {questaoDetalhada.area}</p>
                          <p><strong>Curso:</strong> {questaoDetalhada.curso}</p>
                          <p><strong>Ano:</strong> {questaoDetalhada.ano}</p>
                          <p><strong>Tipo de conteúdo:</strong> {questaoDetalhada.tipo_conteudo}</p>
                          <p><strong>Identificador:</strong> {questaoDetalhada.id}</p>

                          {questaoDetalhada.objetos_conhecimento?.length ? (
                            <p>
                              <strong>Objetos de conhecimento:</strong>{' '}
                              {questaoDetalhada.objetos_conhecimento.join(', ')}
                            </p>
                          ) : null}

                          {questaoDetalhada.origem && (
                            <p>
                              <strong>Origem:</strong>{' '}
                              {questaoDetalhada.origem.arquivo},
                              página {questaoDetalhada.origem.pagina}
                            </p>
                          )}

                          <button
                            type="button"
                            onClick={() => setQuestaoDetalhada(null)}
                          >
                            Fechar detalhes
                          </button>
                        </div>
                      )}

                      {erroDetalhes?.id === questao.id && (
                        <p role="alert">{erroDetalhes.mensagem}</p>
                      )}
                </article>

              ))}
            </div>
          )}

          {resultado.total > 0 && (
            <nav className="paginacao" aria-label="Paginação dos resultados">
              <button
                type="button"
                disabled={carregando || resultado.pagina <= 1}
                onClick={() => void mudarPagina(resultado.pagina - 1)}
              >
                Anterior
              </button>

              <span>
                Página {resultado.pagina} de{' '}
                {Math.ceil(resultado.total / resultado.limite)}
              </span>

              <button
                type="button"
                disabled={
                  carregando ||
                  resultado.pagina >=
                    Math.ceil(resultado.total / resultado.limite)
                }
                onClick={() => void mudarPagina(resultado.pagina + 1)}
              >
                Próxima
              </button>
            </nav>
          )}
        </section>
      )}
    {sessao && questoesSelecionadas.length > 0 && (
      <section
        className="lista-questoes"
        aria-labelledby="titulo-lista"
      >
        <h2 id="titulo-lista">
          Minha lista de questões ({questoesSelecionadas.length})
        </h2>

        <p>Questões selecionadas para organizar seus estudos.</p>

        {sessao?.perfis.includes('professor') && (
          <label>
            <input
              type="checkbox"
              checked={incluirGabarito}
              onChange={(evento) =>
                setIncluirGabarito(evento.target.checked)
              }
            />
            Incluir gabarito nas exportações
          </label>
        )}

        <button
          type="button"
          className="botao-exportar"
          onClick={exportarQuestoesJSON}
          disabled={exportandoJSON || exportandoPDF}
        >
          {exportandoJSON ? 'Exportando JSON...' : 'Exportar JSON'}
        </button>

        {erroExportacao && (
          <p role="alert">{erroExportacao}</p>
        )}

        <button
          type="button"
          className="botao-exportar"
          onClick={exportarQuestoesPDF}
          disabled={exportandoPDF || exportandoJSON}
        >
          {exportandoPDF ? 'Exportando PDF...' : 'Exportar PDF'}
        </button>

        <ul>
          {questoesSelecionadas.map((questao) => (
            <li key={questao.id}>
              <div>
                <strong>
                  Questão {questao.numero_questao} — {questao.ano}
                </strong>
                <p>{questao.curso}</p>
              </div>

              <button
                type="button"
                onClick={() => removerQuestao(questao.id)}
              >
                Remover
              </button>
            </li>
          ))}
        </ul>
      </section>
    )}
    </main>
  )
}

export default App
