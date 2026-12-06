export interface Alternativa {
  letra: 'A' | 'B' | 'C' | 'D' | 'E'
  texto?: string | null
  imagem?: string | null
}

export interface Questao {
  id: string
  area: string
  curso: string
  ano: number
  numero_questao: number
  tipo_conteudo: string
  tipo_questao: 'objetiva' | 'discursiva'
  texto_base?: string | null
  enunciado: string
  alternativas?: Alternativa[] | null
  gabarito?: string | null
  anulada?: boolean
  objetos_conhecimento?: string[]
  competencias?: string[]
  origem?: {
    arquivo: string
    pagina: number
  } | null
  imagens_enunciado?: string[] | null
}

export interface ResultadoQuestao {
  score: number | null
  highlight?: Record<string, string[]> | null
  questao: Questao
}

export interface RespostaBuscaQuestoes {
  total: number
  quantidade: number
  limite: number
  pagina: number
  termo: string
  filtros: {
    ano: number | null
    curso: string | null
    tipo_questao: 'objetiva' | 'discursiva' | null
    area: string | null
    tipo_conteudo: 'FG' | 'CE' | null
  }
  resultados: ResultadoQuestao[]
}
