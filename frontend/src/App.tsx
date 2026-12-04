import { useState, type FormEvent } from 'react'
import './App.css'

function App() {
  const [termo, setTermo] = useState('')

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (!termo.trim()) {
      return
    }

    // A integração com a API REST será implementada na próxima etapa.
    console.log('Termo pesquisado:', termo.trim())
  }

  return (
    <main>
      <header>
        <h1>ENADE Big Data</h1>
        <p>
          Plataforma de pesquisa e organização de questões do ENADE.
        </p>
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

          <button type="submit">
            Pesquisar
          </button>
        </form>
      </section>
    </main>
  )
}

export default App
