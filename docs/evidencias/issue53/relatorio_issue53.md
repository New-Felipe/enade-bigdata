# Análise Experimental de Desempenho, Confiabilidade e Resiliência — ENADE Big Data

**Issue relacionada:** [#53 — Implementar testes de desempenho, resiliência e análise de métricas](https://github.com/New-Felipe/enade-bigdata/issues/53)
**Identificador da execução consolidada:** `r4` (`2026-12-06T06:52:03Z`)
**Referência-base da `main`:** `4cf12962144e32e4a8e4af4549b19c336e0ea6f5`

---

## 1. Introdução

Este relatório apresenta a avaliação experimental quantitativa de desempenho, confiabilidade e resiliência da plataforma **ENADE Big Data**. O objetivo é fornecer evidências empíricas reproduzíveis sobre o comportamento do pipeline de ingestão, indexação, consulta, cache e recuperação de falhas — medindo latência HTTP (`p50`, `p95`, `p99`), throughput de ingestão por volume, evolução de *consumer lag* no Apache Kafka, taxa de acertos (*hit rate*) do cache Redis e comportamento sob falhas controladas (interrupção de consumidor e indisponibilidade temporária do Elasticsearch).

Todas as medições aqui apresentadas foram coletadas em execuções reais com relógio monotônico (`time.perf_counter()`), sem valores sintéticos ou estimados, e estão integralmente rastreadas aos arquivos CSV/JSON e gráficos em `docs/evidencias/issue53/`.

---

## 2. Arquitetura Avaliada

A arquitetura integrada avaliada compõe-se de:

1. **Produtor Python (`kafka-python 3.0.13`):** publica documentos JSON aderentes ao schema canônico ENADE (`docs/schemas/questao.schema.json`) com chave determinística `id` e confirmação `acks="all"`.
2. **Apache Kafka `3.9.1` (KRaft, 3 partições por tópico experimental):** transporta mensagens no tópico principal e encaminha rejeições à Dead Letter Queue (DLQ).
3. **Consumidor Python (`benchmarks/issue53/worker_consumidor.py`):** reutiliza integralmente os módulos de validação (`scripts/validar_modelo.py`), DLQ (`consumer/dlq.py`), indexação (`consumer/indexacao.py`) e confirmação manual de offsets por partição (`consumer/consumir_questoes.py`, `enable_auto_commit=False`).
4. **Elasticsearch `8.15.3`:** armazena e pesquisa documentos no índice `enade-questoes` com o mapping oficial (`docs/elasticsearch/indice-questoes.json`, `dynamic: "strict"`, analyzer `brazilian`).
5. **Redis `7.4-alpine`:** atua como camada de cache de consultas (`api/cache.py`) com chaves SHA-256 versionadas por `epoch`, TTL configurável, cabeçalho `X-Cache` e métricas em `GET /api/metricas/cache`.
6. **API REST FastAPI (`uvicorn api.main:app`):** expõe busca, recuperação por ID, estatísticas e métricas de cache com autenticação **JWT HS256 emitida via OpenLDAP LDAPS real (`enade-openldap`)** e autorização RBAC (`estudante` e `professor`) ativas em todas as requisições HTTP medidas.

---

## 3. Ambiente Experimental

Para preservar integralmente os dados e volumes persistentes (`enade-kdc`, `enade-kafka-krb5`, `enade-elasticsearch-sec`, `enade-redis`), os serviços sob carga e falha controlada foram executados em uma **infraestrutura experimental isolada** (`docker-compose.bench53.yml`, projeto `-p enade-bench53`, rede `bench53-net`, portas dedicadas em `127.0.0.1`).

> **Exceção explícita ao isolamento completo:** o servidor **OpenLDAP (`enade-openldap`, `ldaps://localhost:636`)** utilizado para o login inicial (`POST /api/auth/login` de `estudante1` e `professor1` para emissão de JWTs reais) foi o **container persistente já existente**, acessado exclusivamente em **modo somente leitura** (apenas 2 binds LDAPS por inicialização da API experimental, sem qualquer escrita, alteração de diretório ou modificação de certificados). Os demais serviços sob carga (`bench53-kafka`, `bench53-elasticsearch`, `bench53-redis` e o processo `uvicorn` em `127.0.0.1:18000`) foram 100% isolados e removidos após o término (`down -v`).

| Atributo | Especificação medida (`config_experimento.json`) |
|---|---|
| Data/Hora UTC | `2026-12-06T06:52:03+00:00` (`run_id=r4`) |
| Sistema Operacional | `Windows-11-10.0.26300-SP0` (`AMD64`) |
| Hardware do host | 12 CPUs lógicas, 31,77 GB RAM total (13,75 GB livres no início) |
| Runtime Python | `Python 3.14.7` (`httpx 0.28.1`, `fastapi 0.165.0`, `uvicorn 0.54.0`, `redis 8.2.0`, `elasticsearch 8.15.1`, `kafka-python 3.0.13`) |
| Docker | `Client 29.6.2 / Server 29.6.2` |
| `bench53-kafka` | `apache/kafka:3.9.1`, limite `2.0 CPUs`, `1024m RAM`, 3 partições, porta `127.0.0.1:39092` |
| `bench53-elasticsearch` | `elasticsearch:8.15.3` single-node, limite `2.0 CPUs`, `1536m RAM`, heap JVM `-Xms512m -Xmx512m`, porta `127.0.0.1:19200` |
| `bench53-redis` | `redis:7.4-alpine`, limite `1.0 CPU`, `384m RAM`, `maxmemory 256mb` (`allkeys-lru`), porta `127.0.0.1:26379` |
| FastAPI (`uvicorn`) | Processo único em `127.0.0.1:18000`, JWT HS256 + RBAC ativos, login via `enade-openldap` (`ldaps://localhost:636`) |

**Distinção explícita de segurança (Seção 4 da metodologia):**
- **Camada API REST:** executada com segurança completa (**OpenLDAP LDAPS + JWT HS256 + RBAC ativo**).
- **Camada interna experimental (`bench53-kafka`, `bench53-elasticsearch`, `bench53-redis`):** executada em modo desenvolvimento isolado (sem TLS/GSSAPI no broker/ES) para permitir interrupções controladas, recriação de índices e limpeza integral de volumes sem afetar os serviços persistentes seguros (`enade-*`). Portanto, os valores de ingestão e consulta ao ES não incorporam a sobrecarga adicional de TLS/SASL_GSSAPI da pilha segura (`docker-compose.security.yml`).

---

## 4. Metodologia

- **Dados canônicos:** gerados por `benchmarks/issue53/gerador_dados.py` a partir das fixtures oficiais (`questao-objetiva.json` e `questao-discursiva.json`), com `numero_questao >= 101` e validados individualmente pelo `Draft202012Validator` + `scripts/validar_modelo.py` (~85% objetivas, ~15% discursivas, ~5% anuladas, CE/FG).
- **Cálculo de percentis:** interpolação linear NIST / Hyndman-Fan tipo R-7 (`benchmarks/issue53/estatisticas.py:calcular_percentil`), equivalente a `numpy.percentile(..., method="linear")`.
- **Fórmulas e agregação:**
  - `throughput = documentos_processados / duracao_em_segundos` por repetição (separando publicação, consumo+ES e ponta a ponta com `_refresh`). Na tabela consolidada (`throughput_consolidado.csv`), os valores médios correspondem à **média aritmética dos throughputs das 3 repetições** (`mean(tp_r1, tp_r2, tp_r3)`); para conferência, o cálculo alternativo `volume_total / tempo_total` difere em menos de `0,17%` (`11,10`, `36,15` e `66,90 docs/s` no E2E para 50, 200 e 500 docs).
  - `hit_rate = hits / (hits + misses)` (respostas `BYPASS` nunca entram no denominador; quando `hits + misses == 0`, registra-se `0,0%` por convenção explícita).
  - `consumer_lag = sum(max(0, end_offset_p - committed_offset_p))` obtido diretamente via `KafkaConsumer.end_offsets()` e `KafkaAdminClient.list_group_offsets()`.
- **Controle experimental:**
  - Ingestão: 3 volumes (`50`, `200`, `500` docs) × `3` repetições independentes (9 execuções completas, 2.250 documentos canônicos processados; tópicos, grupos e índice recriados por repetição).
  - Latência HTTP: `13` cenários × (`20` requisições de aquecimento excluídas + `300` requisições medidas) = **`3.900` requisições HTTP medidas** em `latencia_amostras_brutas.csv` (além de `153` requisições adicionais nos 7 cenários dedicados de *hit rate* do Redis), comparando cache desabilitado vs. cache habilitado em instâncias dedicadas do `uvicorn` sobre exatamente o mesmo índice (`500` documentos).

---

## 5. Resultados de Latência HTTP

Todos os 13 cenários completaram `300/300` requisições com **0 erros (`0.0%`)** e autenticação JWT/RBAC real (`latencia_resumo.csv` e `latencia_amostras_brutas.csv`).

| Cenário | Volume | Conc. | Cache | Amostras | Média (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Desvio (ms) | Erros | Req/s |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `busca_com_resultados_v50_sem_cache` | 50 | 1 | Não | 300 | 10,316 | 9,802 | 12,274 | 14,555 | 2,561 | 0 | 96,57 |
| `busca_com_resultados_v200_sem_cache` | 200 | 1 | Não | 300 | 9,609 | 9,242 | 12,369 | 13,606 | 1,502 | 0 | 103,66 |
| `busca_com_resultados_v500_sem_cache` | 500 | 1 | Não | 300 | 8,207 | 8,063 | 8,907 | 9,982 | 1,526 | 0 | 121,28 |
| `busca_sem_resultados_v500_sem_cache` | 500 | 1 | Não | 300 | 6,488 | 6,378 | 7,500 | 8,829 | 1,312 | 0 | 153,26 |
| `busca_com_filtros_v500_sem_cache` | 500 | 1 | Não | 300 | 6,339 | 6,276 | 7,050 | 7,473 | 1,131 | 0 | 156,86 |
| `recuperacao_por_id_v500_sem_cache` | 500 | 1 | Não | 300 | 4,891 | 4,842 | 6,102 | 7,647 | 0,723 | 0 | 202,96 |
| `estatisticas_v500_sem_cache` | 500 | 1 | Não | 300 | 6,610 | 6,430 | 7,725 | 8,723 | 1,210 | 0 | 150,44 |
| `busca_concorrente_c8_v500_sem_cache` | 500 | 8 | Não | 300 | 37,937 | 33,074 | 62,389 | 76,607 | 12,359 | 0 | 206,25 |
| `busca_com_resultados_v500_com_cache` | 500 | 1 | Sim | 300 | 4,015 | 3,855 | 4,520 | 5,538 | 1,260 | 0 | 246,86 |
| `busca_com_filtros_v500_com_cache` | 500 | 1 | Sim | 300 | 4,093 | 4,217 | 4,959 | 5,443 | 0,625 | 0 | 242,08 |
| `recuperacao_por_id_v500_com_cache` | 500 | 1 | Sim | 300 | 3,429 | 3,412 | 4,018 | 4,332 | 0,291 | 0 | 288,71 |
| `estatisticas_v500_com_cache` | 500 | 1 | Sim | 300 | 3,288 | 3,194 | 3,755 | 4,506 | 0,328 | 0 | 301,01 |
| `busca_concorrente_c8_v500_com_cache` | 500 | 8 | Sim | 300 | 30,315 | 24,598 | 56,392 | 79,077 | 14,079 | 0 | 261,46 |

![Latência HTTP p50, p95 e p99](graficos/01_latencia_percentis.png)

**Observações técnicas:**
- Entre 50 e 500 documentos sem cache, a mediana (`p50`) permaneceu abaixo de 10 ms (inclusive caiu de `9,80 ms` para `8,06 ms` por efeito de aquecimento do JIT da JVM do Elasticsearch ao longo das execuções sequenciais — um comportamento típico de índices pequenos totalmente residentes em cache de página do SO).
- Recuperação direta por ID (`4,84 ms` sem cache) foi mais rápida que busca textual com highlight (`8,06 ms`).
- Sob concorrência `c=8`, o cache Redis reduziu a mediana `p50` (`33,074 ms → 24,598 ms`, `-25,63%`) e o `p95` (`62,389 ms → 56,392 ms`, `-9,61%`) e elevou a vazão (`206,25 → 261,46 req/s`), **porém NÃO melhorou a latência de cauda `p99`**, que oscilou de `76,607 ms` (sem cache) para `79,077 ms` (com cache, `+3,22%`). Isso evidencia que, sob contenção no único processo `uvicorn` e no *threadpool* de rotas síncronas da FastAPI (somado à abertura de conexões TCP locais no cliente concorrente), a cauda `p99` passa a ser dominada pelo escalonamento local do servidor HTTP, e não pelo tempo de consulta ao Elasticsearch.

---

## 6. Throughput de Ingestão

Resultados consolidados da média de 3 repetições por volume (`throughput_consolidado.csv` e `throughput_bruto.csv`), separando publicação Kafka, consumo+indexação no Elasticsearch e disponibilidade em busca após `_refresh`:

| Volume | Rep. | Publicados | Consumidos | Indexados | Erros | Dur. Pub. (s) | Dur. Cons.+ES (s) | Dur. E2E c/ Refresh (s) | Throughput Produtor (docs/s) | Throughput Consumidor (docs/s) | Throughput E2E (docs/s) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 50 | 3 | 50 | 50 | 50 | 0 | 0,1460 | 4,3336 | 4,5029 | 342,58 | 11,54 | 11,11 |
| 200 | 3 | 200 | 200 | 200 | 0 | 0,1833 | 5,3268 | 5,5329 | 1092,72 | 37,56 | 36,15 |
| 500 | 3 | 500 | 500 | 500 | 0 | 0,2607 | 7,1917 | 7,4736 | 1919,74 | 69,61 | 66,98 |

![Throughput de Ingestão por Volume](graficos/02_throughput_volumes.png)

**Observações técnicas:**
- O produtor Kafka atingiu `1.919,74 docs/s` no lote de 500 documentos (`0,26 s`), demonstrando que o broker Kafka está longe de ser o gargalo.
- O throughput ponta a ponta cresceu de `11,11 docs/s` (50 docs) para `66,98 docs/s` (500 docs) porque o custo fixo de inicialização e atribuição inicial de partições do consumidor Kafka (~`3,5–3,8 s`) é amortizado em lotes maiores.
- Descontando o custo fixo de *startup*, o ritmo marginal de consumo + validação + indexação unitária no ES + commit síncrono por mensagem foi de aproximadamente **`~158 docs/s`** (`(500 - 50) / (7,1917 - 4,3336) ≈ 157,4 docs/s`). A ausência de indexação em lote (`bulk`) e o commit síncrono a cada mensagem representam o principal limitador de vazão do consumidor atual.

---

## 7. Kafka Consumer Lag

Os dois cenários de *consumer lag* (`kafka_consumer_lag.csv`) mediram offsets reais via `KafkaAdminClient.list_group_offsets()` e `KafkaConsumer.end_offsets()` nas 3 partições:

| Cenário | Mensagens | Lag Máximo | Distribuição no Pico (`p0/p1/p2`) | Tempo até `lag = 0` |
|---|---:|---:|---|---:|
| `consumidor_acompanhando` (prod. 30 ms/msg, cons. 5 ms/msg) | 100 | 72 | `16 / 33 / 23` (em `t = 2,39 s`) | `3,868 s` |
| `producao_mais_rapida_que_consumo` (rajada 0 ms, cons. 25 ms/msg) | 150 | 150 | `36 / 60 / 54` (em `t = 0,55 s`) | `7,574 s` |

![Evolução Temporal de Consumer Lag](graficos/03_kafka_consumer_lag.png)

**Análise:** no primeiro cenário, o lag inicial (`72`) decorre do tempo de *rebalance* do grupo antes da primeira confirmação; assim que o consumidor inicia o processamento, drena o atraso em `1,48 s` (`2,39 s → 3,87 s`). No segundo cenário, a rajada preenche as 3 partições em `0,55 s` (`lag = 150`), e o consumidor único processa sequencialmente as partições (primeiro `p2`, depois `p0`, depois `p1`), drenando totalmente para `lag = 0` em `7,57 s`. O gargalo não é o Kafka, mas sim o paralelismo unitário (1 consumidor para 3 partições) somado ao tempo de processamento por mensagem.

---

## 8. Redis e Cache Hit Rate

A tabela a seguir consolida os **8 cenários registrados em `redis_cache_metricas.csv`**: os **7 primeiros** (`153` requisições ao todo) constituem a bateria dedicada de *hit rate*, invalidação explícita e expiração real de TTL (`2 s`), nos quais houve **100% de correspondência** entre os cabeçalhos HTTP `X-Cache` e os contadores internos de `GET /api/metricas/cache` na mesma instância da API; o **8º cenário (`cache_desabilitado_300x`)** referencia a bateria de controle sem cache (`busca_com_resultados_v500_sem_cache`, `300` requisições com `X-Cache: BYPASS`, `0` hits e `0` misses) para comparação direta.

| Cenário | Req. | Hits | Misses | Bypass | Inval. | Hit Rate (%) | Lat. Média (ms) | Lat. p50 (ms) | Lat. p95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `primeira_consulta_fria` | 1 | 0 | 1 | 0 | 0 | 0,00% | 19,056 | 19,056 | 19,056 |
| `repeticao_identica_2x` | 2 | 1 | 1 | 0 | 0 | 50,00% | 6,700 | 6,700 | 8,985 |
| `multiplas_repetidas_50x` | 50 | 49 | 1 | 0 | 0 | 98,00% | 4,413 | 4,065 | 4,828 |
| `filtros_distintos_30x` | 30 | 0 | 30 | 0 | 0 | 0,00% | 10,063 | 9,439 | 12,161 |
| `carga_mista_repetida_e_filtros_30x` | 30 | 23 | 7 | 0 | 0 | 76,67% | 5,879 | 4,818 | 10,766 |
| `apos_invalidacao_explicita_20x` | 20 | 18 | 2 | 0 | 1 | 90,00% | 4,582 | 4,090 | 9,630 |
| `apos_expiracao_ttl_20x` (TTL=2s) | 20 | 18 | 2 | 0 | 0 | 90,00% | 4,625 | 4,028 | 9,751 |
| `cache_desabilitado_300x` | 300 | 0 | 0 | 300 | 0 | 0,00% *(bypass)* | 8,207 | 8,063 | 8,907 |

**Comparação justa com vs. sem cache (500 documentos, 300 amostras + 20 aquecimento):**

| Operação | p50 Sem Cache (ms) | p50 Com Cache (ms) | Variação p50 | p95 Sem Cache (ms) | p95 Com Cache (ms) | Variação p95 | p99 Sem Cache (ms) | p99 Com Cache (ms) | Variação p99 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Busca c/ resultados (`c=1`) | 8,063 | 3,855 | **-52,19%** | 8,907 | 4,520 | **-49,25%** | 9,982 | 5,538 | **-44,52%** |
| Busca c/ filtros (`c=1`) | 6,276 | 4,217 | **-32,81%** | 7,050 | 4,959 | **-29,66%** | 7,473 | 5,443 | **-27,16%** |
| Recuperação por ID (`c=1`) | 4,842 | 3,412 | **-29,53%** | 6,102 | 4,018 | **-34,15%** | 7,647 | 4,332 | **-43,35%** |
| Estatísticas (`c=1`) | 6,430 | 3,194 | **-50,33%** | 7,725 | 3,755 | **-51,39%** | 8,723 | 4,506 | **-48,34%** |
| Busca concorrente (`c=8`) | 33,074 | 24,598 | **-25,63%** | 62,389 | 56,392 | **-9,61%** | 76,607 | 79,077 | **+3,22%** *(sem melhora no p99)* |

![Hits vs Misses Redis](graficos/04_redis_hits_misses.png)

![Cache Hit Rate](graficos/05_redis_hit_rate.png)

![Latência Com Cache vs Sem Cache](graficos/06_latencia_com_vs_sem_cache.png)

**Observação honesta (Redis não é melhoria universal):** em consultas com `0%` de repetição (`filtros_distintos_30x`), a consulta prévia ao Redis acrescentou pequena sobrecarga (`p50 = 9,439 ms` vs. `6,276 ms` sem cache); além disso, na carga concorrente `c=8`, o cache reduziu `p50` (`-25,63%`) e `p95` (`-9,61%`), mas **não reduziu o `p99`** (`76,607 ms → 79,077 ms`, `+3,22%`). Em consultas repetidas sequenciais (`c=1`) e agregações (`/api/estatisticas`), o Redis reduziu consistentemente `p50`, `p95` e `p99` entre **27% e 52%**.

---

## 9. Resiliência e Recuperação

O experimento controlado (`resiliencia_resumo.csv` e `resiliencia_timeline.csv`) validou duas falhas reais na infraestrutura isolada, além de DLQ e reprocessamento idempotente:

| Métrica de Resiliência | Valor observado |
|---|---|
| Instante da interrupção abrupta (`kill`) do consumidor experimental | `4,912 s` (com `35` msgs confirmadas/indexadas) |
| Duração da indisponibilidade do consumidor | `4,224 s` |
| Lag máximo acumulado durante indisponibilidade | `175` mensagens (`210` produzidas − `35` confirmadas) |
| Tempo até `lag = 0` após reinício do consumidor (`17,283 s − 9,136 s`) | **`8,147 s`** (inclui ~`5,4 s` de expiração de sessão/rebalanceamento Kafka `session_timeout_ms=10s` + ~`2,7 s` de drenagem efetiva dos 175 registros) |
| Tempo total até encerramento do worker de recuperação (inclui `idle_timeout_ms=5000`) | `12,991 s` (`resiliencia_resumo.csv`) |
| Documentos válidos indexados após recuperação (Fase 1 + 2) | `200 / 200` (**0 perdas**) |
| Mensagens inválidas encaminhadas à DLQ (5 JSON quebrado + 5 schema inválido) | `10 / 10` (**100%**) |
| Reprocessamento (replay) de 50 documentos já indexados | Offsets `210 → 260`, contagem no ES permaneceu **`200`** (**0 duplicações**) |
| Falha temporária do `bench53-elasticsearch` (`docker stop`/`start`, +10 docs) | Consumidor falhou sem confirmar offsets (`lag = 10`, `preservou_offsets = True`); após reinício, **`210 / 210`** docs indexados, **`lag = 0`**, **0 perdas** |
| Semântica comprovada | **Entrega pelo menos uma vez (*at-least-once*) com escrita idempotente por `_id` determinístico** |

![Recuperação após Interrupção Controlada](graficos/07_resiliencia_recuperacao.png)

*(Nota de transparência: durante o instante em que `bench53-elasticsearch` esteve parado via `docker stop`, o coletor registrou `documentos_indexados = -1` em `resiliencia_timeline.csv` para indicar indisponibilidade real de `_count`, exibido como `0` no gráfico.)*

---

## 10. Discussão Técnica (Gargalos e Trade-offs)

1. **Indexação unitária síncrona + commit por mensagem no consumidor:** garante alta confiabilidade (zero perda de offsets em falha de ES) ao custo de throughput limitado (~`67 docs/s` E2E em 500 docs, ~`158 docs/s` em regime). A adoção futura de micro-lotes com `_bulk` + commit em lote multiplicaria a vazão, aumentando em contrapartida a janela de reprocessamento *at-least-once* em caso de queda.
2. **Tempo de rebalanceamento Kafka (`session_timeout_ms = 10s`):** após `kill -9` (sem `leave_group` gracioso), o novo consumidor aguarda a expiração da sessão anterior (~`5,5–10 s`) antes de assumir partições. Reduzir `session_timeout_ms` acelera a recuperação, mas aumenta sensibilidade a pausas de GC/rede.
3. **Instância única do `uvicorn` sob concorrência `c=8`:** o ganho relativo do Redis caiu de `-52,19%` (`c=1`) para `-25,63%` (`c=8`), indicando saturação do servidor HTTP único em Python antes mesmo de saturar o Redis ou o Elasticsearch.
4. **Trade-off do cache Redis:** melhora significativamente cargas com localidade temporal (redução de até `-52%` na p50), mas introduz pequena sobrecarga quando a taxa de acertos tende a `0%` e requer atenção à consistência (imediata via `POST /api/cache/invalidar` ou `REDIS_INVALIDAR_NO_CONSUMO=true`; eventual limitada ao TTL caso contrário).

---

## 11. Limitações do Experimento

- **Ambiente local em máquina única:** todos os containers e clientes executaram no mesmo host Windows 11 (12 CPUs, 31,77 GB RAM), compartilhando disco e pilha TCP loopback; os números **não devem ser extrapolados diretamente para clusters distribuídos em produção**.
- **Exceção de isolamento no OpenLDAP:** o login LDAPS utilizou o container persistente `enade-openldap` em modo estritamente somente leitura (2 logins por inicialização da API); nenhum dado do diretório ou certificado foi modificado.
- **Pilha experimental Kafka/ES sem TLS/GSSAPI:** a sobrecarga criptográfica de `SASL_SSL`/Kerberos e HTTPS TLS da pilha segura (`docker-compose.security.yml`) não foi medida nesta bateria isolada, enquanto a autenticação JWT/RBAC e o login OpenLDAP LDAPS da FastAPI estiveram 100% ativos.
- **Volume máximo de 500 documentos:** adequado ao porte acadêmico do acervo ENADE (provas de 40 questões/edição), mas insuficiente para avaliar comportamento de índice multi-gigabyte em disco no Elasticsearch.
- **Métricas de cache em memória por instância da API:** `GET /api/metricas/cache` contabiliza hits/misses por processo FastAPI; o experimento garantiu coleta na mesma instância em cada cenário.

---

## 12. Conclusão

Os resultados experimentais comprovam quantitativamente que:
1. O pipeline Kafka → Consumidor → Elasticsearch processa lotes de até `500` documentos canônicos com **0 erros** e throughput crescente até `66,98 docs/s` ponta a ponta (`1.919,74 docs/s` no produtor).
2. A API FastAPI autenticada (JWT + RBAC) respondeu com **0% de erro** em `3.900` requisições medidas, mantendo `p50 <= 9,8 ms` (`c=1`) sem cache e reduzindo `p50` em **`29,5%` a `52,2%`** com o cache Redis habilitado em consultas repetidas e agregações.
3. A taxa de acertos do Redis comportou-se exatamente conforme a localidade da carga (`0%` a `98%`), com **100% de consistência** entre `X-Cache` e `/api/metricas/cache`, validando invalidação explícita e expiração real por TTL.
4. O pipeline demonstrou **resiliência efetiva com zero perda de dados e zero duplicação** tanto na interrupção abrupta do consumidor quanto na queda temporária do Elasticsearch isolado, sob semântica *at-least-once* com escrita idempotente e isolamento de mensagens inválidas na DLQ (`10/10`).

---

## 13. Reprodutibilidade

```powershell
# 1. Instalar dependencias de benchmark (em ambiente virtual com requirements.txt ja instalado)
.\.venv\Scripts\python.exe -m pip install -r benchmarks\issue53\requirements-bench.txt

# 2. Garantir OpenLDAP ativo para emissao real de JWT e subir pilha experimental isolada
docker compose -p enade-bench53 -f docker-compose.bench53.yml up -d --wait

# 3. Executar todos os experimentos e gerar CSVs + 7 graficos PNG
.\.venv\Scripts\python.exe -m benchmarks.issue53.runner `
  --run-id r4 `
  --volumes 50 200 500 `
  --repeticoes 3 `
  --amostras-http 300 `
  --aquecimento-http 20 `
  --concorrencia-paralela 8 `
  --env-file .env `
  --output-dir docs\evidencias\issue53

# 4. Encerrar e remover exclusivamente a pilha experimental (preserva enade-*)
docker compose -p enade-bench53 -f docker-compose.bench53.yml down -v
```

---

## 14. Rastreabilidade

- **Issue:** `#53`
- **Infraestrutura isolada:** `docker-compose.bench53.yml`
- **Scripts:** `benchmarks/issue53/{config,estatisticas,gerador_dados,worker_consumidor,bench_ingestao_lag,bench_http_redis,bench_resiliencia,graficos,runner}.py`
- **Testes dos instrumentos:** `tests/test_benchmarks_issue53.py`
- **Dados brutos e consolidados:** `docs/evidencias/issue53/{config_experimento.json,resumo_consolidado.json,latencia_resumo.csv,latencia_amostras_brutas.csv,throughput_bruto.csv,throughput_consolidado.csv,kafka_consumer_lag.csv,redis_cache_metricas.csv,resiliencia_resumo.csv,resiliencia_timeline.csv}`
- **Gráficos:** `docs/evidencias/issue53/graficos/{01_latencia_percentis,02_throughput_volumes,03_kafka_consumer_lag,04_redis_hits_misses,05_redis_hit_rate,06_latencia_com_vs_sem_cache,07_resiliencia_recuperacao}.png`
