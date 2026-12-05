import { useState, type FormEvent } from 'react'
import { buscarQuestoes } from './services/questoes'
import type { RespostaBuscaQuestoes } from './types/questao'
import './App.css'

function App() {
  const [termo, setTermo] = useState('')
  const [resultado, setResultado] = useState<RespostaBuscaQuestoes | null>(null)
  const [carregando, setCarregando] = useState(false)
  const [erro, setErro] = useState<string | null>(null)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (!termo.trim()) return

    setCarregando(true)
    setErro(null)
    setResultado(null)

    try {
      const dados = await buscarQuestoes(termo)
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

  return (
    <main>
      <header>
        <h1>ENADE Big Data</h1>
        <p>Plataforma de pesquisa e organização de questões do ENADE.</p>
      </header>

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
                              </li>
                            ))}
                          </ol>
                        </div>
                      )}
                </article>
              ))}
            </div>
          )}
        </section>
      )}
    </main>
  )
}

export default App
