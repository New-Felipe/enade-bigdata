# ENADE Big Data — Arquitetura Integrada, Contratos e Evidências (Issue #54 — Fase 1)

> **Escopo desta entrega (Fase 1 — Backend):** este documento consolida a arquitetura, os contratos da API, as evidências reais de integração ponta a ponta do backend, segurança e desempenho já incorporados à `main` (até o merge da PR #62 em `411d7a3382ffbd4e26a8d54ea4b045300163b41a`), mais a ponte em lote `producer/publicar_lote_canonico.py`.
> **Pendência explícita:** a interface web (**Issue #52 / PR #60**) permanece em desenvolvimento separado e **a plataforma não é declarada concluída** até que a integração frontend ↔ backend seja validada na Fase 2 da Issue #54.

---

## 1. Arquitetura Atual e Diagrama de Componentes

```mermaid
flowchart LR
    subgraph Extracao["1. Processamento Documental (Issue #47)"]
        PDF["PDFs Oficiais INEP<br/>(2017 / 2021)"]
        EXT["Extrator PyMuPDF + OCR<br/>extractor/gerar_questoes*.py"]
        CAN["Conversor Canônico + Imagens<br/>extractor/gerar_canonicos*.py"]
        PDF --> EXT --> CAN
    end

    subgraph Mensageria["2. Pipeline Kafka (Issues #48 e #51)"]
        PUB["Publicador em Lote / Unitário<br/>producer/publicar_lote_canonico.py<br/>producer/publicar_questao.py"]
        KFK["Apache Kafka 3.9.1<br/>enade-questoes (3 part.)"]
        DLQ["Dead Letter Queue<br/>enade-questoes-dlq"]
        CONS["Consumidor + Validador<br/>consumer/consumir_questoes.py"]
        CAN --> PUB --> KFK --> CONS
        CONS -. rejeitadas .-> DLQ
    end

    subgraph Dados["3. Persistência e Cache (Issues #49 e #50)"]
        ES["Elasticsearch 8.15.3<br/>Índice enade-questoes<br/>(analyzer: brazilian)"]
        RDS["Redis 7.4<br/>Cache + Sessões/Listas"]
        CONS --> ES
        CONS -. invalidação opcional .-> RDS
    end

    subgraph Seguranca["4. Identidade e Segurança (Issue #51)"]
        LDAP["OpenLDAP 2.5<br/>LDAPS :636 / StartTLS :389"]
        KDC["MIT Kerberos KDC<br/>Realm ENADE.LOCAL"]
        KDC -. SASL_SSL / GSSAPI .-> KFK
    end

    subgraph Servico["5. API REST e Exportação (Issues #50 e #51)"]
        API["FastAPI (api/main.py)<br/>JWT HS256 + RBAC + Rate Limit<br/>Busca + Sessões + JSON/PDF"]
        API --> ES
        API --> RDS
        API --> LDAP
    end

    subgraph Cliente["6. Interface Web (Issue #52 — Pendente)"]
        FE["Frontend Web<br/>PR #60 (Em desenvolvimento)"]
        FE -. Fase 2 .-> API
    end
```

---

## 2. Fluxo de Dados Ponta a Ponta (Backend Validado)

1. **Coleta e Extração (`extractor/`):**
   - Entrada: PDFs oficiais do INEP (prova e gabarito) posicionados conforme `data/catalogo.json` (2021) ou em `data/raw/enade/2017/sistemas_de_informacao/` (2017).
   - `extractor/gerar_questoes.py` (2021) ou `extractor/gerar_questoes_2017.py` (2017) segmenta as 40 questões (35 objetivas e 5 discursivas), remove páginas de rascunho/questionário e grava os JSONs intermediários.
   - `extractor/gerar_canonicos.py` / `extractor/gerar_canonicos_2017.py` associa o gabarito oficial, classifica FG/CE, recupera figuras/diagramas/alternativas gráficas em PNG, converte ao JSON Schema canônico (`docs/schemas/questao.schema.json`) e gera `relatorio_processamento.json`.
2. **Publicação em Lote no Apache Kafka (`producer/publicar_lote_canonico.py`):**
   - Valida previamente todo o diretório de JSONs canônicos contra `docs/schemas/questao.schema.json` e regras semânticas (`scripts/validar_modelo.py`), bloqueando IDs duplicados ou documentos inválidos antes do envio (fail-fast por padrão; suporta `--dry-run` e `--ignorar-invalidos`).
   - Publica cada questão com chave determinística `key = id.encode("utf-8")` e `acks="all"`, compatível com `PLAINTEXT` (dev/isolado) e `SASL_SSL`/`GSSAPI` (Kerberos). A reexecução do publicador envia novas mensagens ao tópico Kafka (o broker não bloqueia mensagens repetidas entre execuções), sendo a idempotência quanto ao estado final garantida na indexação do Elasticsearch por `_id = questao["id"]`.
3. **Consumo, Validação, DLQ e Indexação (`consumer/consumir_questoes.py`):**
   - Consome de `enade-questoes` com `enable_auto_commit=False`.
   - Valida UTF-8, sintaxe JSON, JSON Schema Draft 2020-12 e regras semânticas; mensagens inválidas ou nulas são encaminhadas com metadados de rastreio e payload Base64 para `enade-questoes-dlq`.
   - Questões válidas são indexadas em `enade-questoes` no Elasticsearch usando `_id = questao["id"]` (idempotência de escrita / atualização sem duplicatas).
   - O offset da partição é confirmado manualmente (`commit`) somente após indexação ou envio à DLQ bem-sucedido; opcionalmente dispara invalidação *best-effort* no cache Redis (`REDIS_INVALIDAR_NO_CONSUMO=true`).
4. **Consulta, Cache, Sessões e Exportação (`api/`):**
   - Usuários autenticam-se em `POST /api/auth/login` contra OpenLDAP (LDAPS/StartTLS) e recebem JWT HS256 de curta duração com perfis resolvidos no servidor (`estudante` ou `professor`).
   - Consultas (`GET /api/questoes`, `GET /api/questoes/{questao_id}`, `GET /api/estatisticas`) usam cache Redis versionado por `epoch` com cabeçalho `X-Cache: HIT|MISS|BYPASS` e fallback transparente ao Elasticsearch.
   - Sessões e listas persistentes ficam armazenadas no Redis com IDs aleatórios de 256 bits e verificação estrita de proprietário (HTTP `403` em acesso cruzado).
   - Exportações JSON e PDF preservam enunciado, alternativas, imagens incorporadas (com validação contra *path traversal*), metadados e rastreabilidade; política RBAC restringe o gabarito oficial consolidado ao perfil `professor`.

---

## 3. Perfis Docker Compose Disponíveis

| Perfil | Arquivo(s) | Serviços | Finalidade | Observação de Segurança |
| :--- | :--- | :--- | :--- | :--- |
| Desenvolvimento base | `docker-compose.yml` | `enade-kafka`, `enade-elasticsearch`, `enade-redis`, `enade-openldap`, `enade-kdc` | Execução local e testes de desenvolvimento | Kafka `PLAINTEXT` e ES sem `xpack.security`; não expor em rede pública |
| Pilha segura serviço-a-serviço | `docker-compose.yml` + `docker-compose.security.yml` | `enade-openldap`, `enade-kdc`, `enade-kafka-krb5`, `enade-elasticsearch-sec`, `enade-elasticsearch-sec-bootstrap` + perfil `clients` (`python-producer-krb5`, `python-consumer-krb5`, `python-unauth-krb5`) | Validação e operação com autenticação mútua e TLS | Kafka `SASL_SSL`/`GSSAPI` + ACLs deny-by-default; ES HTTPS + contas `svc_api`/`svc_consumer` |
| Infraestrutura experimental isolada | `docker-compose.bench53.yml` (`-p enade-bench53`) | `bench53-kafka` (`:39092`), `bench53-elasticsearch` (`:19200`), `bench53-redis` (`:26379`) | Benchmarks da Issue #53 e teste E2E isolado da Issue #54 | Isolado de volumes persistentes `enade-*`; modo desenvolvimento sem TLS/GSSAPI |

---

## 4. Contratos da API REST e Matriz RBAC

Todos os endpoints de negócio estão expostos na aplicação FastAPI (`api/main.py`, versão `0.2.0`), com especificação interativa em `/docs` e `/openapi.json`.

| Método | Rota | Público | `estudante` | `professor` | Cache Redis | Descrição |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `GET` | `/health` | `200` | `200` | `200` | — | Liveness da API (independente de ES/Redis) |
| `GET` | `/health/ready` | `200`/`503` | `200`/`503` | `200`/`503` | — | Readiness de Elasticsearch e Redis |
| `POST` | `/api/auth/login` | `200`/`401`/`403`/`429` | — | — | — | Login LDAP (LDAPS/StartTLS) → JWT HS256 |
| `GET` | `/api/auth/me` | `401` | `200` | `200` | — | Identidade e perfis do token atual |
| `GET` | `/api/questoes` | `401` | `200` | `200` | `HIT`/`MISS`/`BYPASS` | Busca textual (`termo`, `ano`, `curso`, `tipo_questao`, `limite`) |
| `GET` | `/api/questoes/{questao_id}` | `401` | `200`/`404` | `200`/`404` | `HIT`/`MISS`/`BYPASS` | Recuperação individual por ID canônico |
| `GET` | `/api/estatisticas` | `401` | **`403`** | `200` | `HIT`/`MISS`/`BYPASS` | Agregações por ano, curso e tipo |
| `GET` | `/api/metricas/cache` | `401` | **`403`** | `200` | — | Contadores `hits`, `misses`, `hit_rate`, `invalidations` |
| `POST` | `/api/cache/invalidar` | `401` | **`403`** | `200` | — | Invalidação atômica global ou por `questao_id` |
| `POST` | `/api/sessoes` | `401` | `201` | `201` | Redis | Cria sessão persistente vinculada ao usuário |
| `GET` | `/api/sessoes/{session_id}` | `401` | `200` (dono) / `403` | `200` (dono) / `403` | Redis | Consulta sessão (isolamento estrito entre usuários) |
| `DELETE` | `/api/sessoes/{session_id}` | `401` | `204` (dono) / `403` | `204` (dono) / `403` | Redis | Encerra sessão do próprio usuário |
| `GET` | `/api/lista` | `401` | `200` | `200` | Redis | Lista persistente ativa (`incluir_questoes` opcional) |
| `POST` | `/api/lista/questoes` | `401` | `200`/`404` | `200`/`404` | Redis | Valida existência no ES e adiciona à lista (deduplicada) |
| `DELETE` | `/api/lista/questoes/{questao_id}` | `401` | `200`/`404` | `200`/`404` | Redis | Remove questão da lista persistente |
| `DELETE` | `/api/lista` | `401` | `200` | `200` | Redis | Limpa todos os itens da lista ativa |
| `GET` | `/api/lista/exportar/{json\|pdf}` | `401` | `200` (`gabarito=false`) / **`403`** (`true`) | `200` (`true`/`false`) | — | Exporta lista da sessão em JSON ou PDF |
| `POST` | `/api/exportar/{json\|pdf}` | `401` | `200` (`gabarito=false`) / **`403`** (`true`) | `200` (`true`/`false`) | — | Exporta seleção por `questao_ids` ou `session_id` |

> **Nota para a Fase 2 (Frontend):** `api/main.py` ainda não registra `CORSMiddleware` (alteração postergada para coordenação com o frontend da PR #60, que utiliza Vite/React em origem distinta durante desenvolvimento).

---

## 5. Evidência do Teste Integrado Real e Separação de Escopos

Para preservar rigor metodológico, distinguem-se explicitamente três escopos: **(A)** o fluxo ponta a ponta executado em ambiente experimental isolado, **(B)** as verificações independentes da pilha protegida e **(C)** o que não foi executado nesta Fase 1.

### 5.A. Fluxo E2E executado em ambiente experimental isolado (`enade-bench53` + `enade-openldap` somente leitura)

> **Escopo de segurança deste E2E:** o Kafka (`bench53-kafka:39092`) e o Elasticsearch (`bench53-elasticsearch:19200`) deste teste operaram em **modo experimental isolado sem TLS/GSSAPI** (para não modificar volumes ou índices persistentes `enade-*`), combinados com autenticação LDAPS real somente leitura em `enade-openldap` (`ldaps://localhost:636`). A pilha Kerberos/HTTPS foi verificada separadamente na Seção 5.B.

| Etapa | Componente Executado | Resultado Medido |
| :--- | :--- | :--- |
| 1. Entrada oficial | `enade_2021_sistemas_de_informacao_prova.pdf` (`6.921.221 B`) + `gabarito.pdf` (`522.400 B`) | Arquivos oficiais do INEP (sem substituição sintética) |
| 2. Extração e conversão | `extractor.gerar_questoes` + `extractor.gerar_canonicos` (`1,328 s`) | **40/40** JSONs canônicos válidos (`35` objetivas, `5` discursivas, `0` pendentes) + **9 PNGs** recuperados (`Q09`, `Q10`, `Q21`, `Q32`, `Q33 A–E`) |
| 3. Publicação em lote | `producer/publicar_lote_canonico.py` → `bench53-kafka:39092` | **40** publicadas (`0` falhas) + `1` mensagem inválida deliberada para validar DLQ |
| 4. Consumo e indexação | `consumer/consumir_questoes.py` (`10,495 s`, exit `0`) → `bench53-elasticsearch:19200` | **40/40** indexadas em `enade-questoes`, **1** rejeitada encaminhada à `enade-questoes-dlq`, **`LAG = 0`** |
| 5. API + Segurança LDAPS | `api/main.py` + `enade-openldap` (`ldaps://localhost:636`) | `/health` `200`, `/health/ready` `200` (`es: ok`, `redis: ok`); sem token `401`; logins reais `estudante1` e `professor1`; RBAC `403` em estatísticas, métricas de cache, gabarito para estudante e sessão cruzada |
| 6. Integridade documental | `Q09`, `Q33`, `Disc Q01` + `GET /api/estatisticas` | `Q09`: 1 imagem UML + gabarito `C` + pág. 17; `Q33`: `anulada=true`, `gabarito=null`, 5 alternativas gráficas; `Disc Q01`: `alternativas=[]`; estatísticas: `40` total (`35` obj, `5` disc; `30` SI, `10` FG) |
| 7. Cache Redis | `bench53-redis:26379` | Sequência comprovada na busca `termo=UML&ano=2021`: `MISS` → `HIT` → `POST /api/cache/invalidar` → `MISS` |
| 8. Exportação JSON e PDF | `GET /api/lista/exportar/*` e `POST /api/exportar/*` | PDF estudante: `169.194 B`, `4` páginas, **6 imagens reais embutidas**, sem gabarito; PDF professor: `169.882 B`, `5` páginas, **6 imagens reais embutidas**, com `Gabarito Oficial Consolidado` |

### 5.B. Verificações independentes da pilha protegida (`docker-compose.security.yml`, somente leitura)

- `RUN_LIVE_SECURITY_TESTS=1 pytest tests/test_integracao_ldap_real.py tests/test_seguranca_servicos.py -v`: **7 passed, 2 subtests passed** em `2,71 s` (LDAPS `:636`, StartTLS `:389`, anti-injeção LDAP, Elasticsearch HTTPS `:9201` rejeitando anônimo `401`, credencial errada `AuthenticationException`, escrita bloqueada para `svc_api` com `AuthorizationException` e leitura autorizada via `svc_api` + JWT `professor1`).
- `enade-kafka-krb5` (`SASL_SSL`/`GSSAPI`, leitura via `kafka-topics.sh` e `kafka-acls.sh`): tópicos `enade-questoes` e `enade-questoes-dlq` ativos e ACLs de menor privilégio confirmadas (`User:producer` WRITE/DESCRIBE; `User:consumer` READ/DESCRIBE + WRITE/DESCRIBE na DLQ + READ no grupo `enade-validacao`).
- Índice persistente `enade-questoes` em `enade-elasticsearch-sec`: contagem preservada (`3` documentos, sem alterações).

### 5.C. Funcionalidades não executadas nesta Fase 1

- Reexecução ponta a ponta do pipeline OCR do ENADE 2017 (dependente de Tesseract OCR Windows local; validado na auditoria da PR #57).
- Execução do lote completo de 40 questões ENADE 2021 diretamente sobre a pilha persistente `enade-kafka-krb5`/`enade-elasticsearch-sec` (evitada nesta fase para preservar intactos os volumes e o índice persistente de 3 documentos).
- Toda a camada de interface web, CORS, fluxo no navegador e capturas de tela da **Issue #52 / PR #60**.

---

## 6. Consolidação das Métricas Experimentais da Issue #53 (Execução `r4`)

Os dados abaixo reutilizam integralmente as medições auditadas e versionadas pela PR #62 em [relatorio_issue53.md](../evidencias/issue53/relatorio_issue53.md) e [resumo_consolidado.json](../evidencias/issue53/resumo_consolidado.json), sem repetição desnecessária de benchmarks.

### 6.1 Latência HTTP (3.900 requisições medidas em 13 cenários, 0 erros, JWT/RBAC ativo)

| Cenário (`v=500`) | Concorrência | Sem Cache (`p50` / `p95` / `p99` ms) | Com Cache (`p50` / `p95` / `p99` ms) | Variação `p50` | RPS (Sem → Com) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `busca_com_resultados_v500` | `c=1` | `8,063` / `8,907` / `9,982` | `3,855` / `4,520` / `5,538` | **`-52,19%`** | `121,28` → `246,86` |
| `busca_com_filtros_v500` | `c=1` | `6,276` / `7,050` / `7,473` | `4,217` / `4,959` / `5,443` | **`-32,81%`** | `156,86` → `242,08` |
| `recuperacao_por_id_v500` | `c=1` | `4,842` / `6,102` / `7,647` | `3,412` / `4,018` / `4,332` | **`-29,53%`** | `202,96` → `288,71` |
| `estatisticas_v500` (`professor`) | `c=1` | `6,430` / `7,725` / `8,723` | `3,194` / `3,755` / `4,506` | **`-50,33%`** | `150,44` → `301,01` |
| `busca_concorrente_c8_v500` | `c=8` | `33,074` / `62,389` / `76,607` | `24,598` / `56,392` / **`79,077`** | `-25,63%` (`p99`: **`+3,22%`**) | `206,25` → `261,46` |

### 6.2 Throughput de Ingestão e Consumer Lag Kafka (3 repetições/volume, 3 partições, 0 erros)

| Volume | Produtor (`docs/s`) | Consumidor+ES (`docs/s`) | E2E c/ refresh (`docs/s`) | Duração E2E média (`s`) |
| :---: | :---: | :---: | :---: | :---: |
| `50` docs | `342,58` | `11,54` | `11,11` | `4,5029` |
| `200` docs | `1092,72` | `37,56` | `36,15` | `5,5329` |
| `500` docs | `1919,74` | `69,61` | `66,98` | `7,4736` |

- **Consumer lag observado:** `consumidor_acompanhando` (`100` docs): lag máximo `72` → `0` em `3,868 s`; `producao_mais_rapida_que_consumo` (rajada `150` docs): lag máximo `150` → `0` em `7,574 s`.

### 6.3 Cache Redis Hit Rate e Resiliência

- **Hit rate (8 cenários em [redis_cache_metricas.csv](../evidencias/issue53/redis_cache_metricas.csv), 100% de aderência entre `X-Cache` e `/api/metricas/cache`):** `0%` (frio e `filtros_distintos_30x`), `50%` (2×), `76,67%` (misto 30×), `90%` (após invalidação explícita e após expiração TTL de 2 s), `98%` (50× repetida) e controle `cache_desabilitado_300x` (`300` bypass).
- **Resiliência e idempotência ([resiliencia_resumo.csv](../evidencias/issue53/resiliencia_resumo.csv)):** `kill` abrupto do consumidor aos `4,912 s` (`4,224 s` de indisponibilidade, lag máximo `175`), recuperação até `lag=0` em `8,147 s` após reinício (`12,991 s` total incluindo `idle_timeout_ms=5000`), `200/200` documentos válidos indexados, `10/10` inválidos na DLQ, `0` perdas; replay de `50` docs manteve `200` docs (`0` duplicatas — *at-least-once* com `_id` determinístico); parada/retorno do Elasticsearch (`+10` docs) preservou offsets (`lag=10`) e recuperou para `210/210` docs com `lag=0`.

### 6.4 Gráficos Consolidados (Issue #53)

- [01_latencia_percentis.png](../evidencias/issue53/graficos/01_latencia_percentis.png) — Percentis p50/p95/p99 de latência HTTP.
- [02_throughput_volumes.png](../evidencias/issue53/graficos/02_throughput_volumes.png) — Throughput de ingestão (50/200/500 docs).
- [03_kafka_consumer_lag.png](../evidencias/issue53/graficos/03_kafka_consumer_lag.png) — Evolução do consumer lag Kafka.
- [04_redis_hits_misses.png](../evidencias/issue53/graficos/04_redis_hits_misses.png) — Distribuição de hits/misses/bypass no Redis.
- [05_redis_hit_rate.png](../evidencias/issue53/graficos/05_redis_hit_rate.png) — Taxa de acerto por cenário de carga.
- [06_latencia_com_vs_sem_cache.png](../evidencias/issue53/graficos/06_latencia_com_vs_sem_cache.png) — Comparação de latência com vs. sem cache.
- [07_resiliencia_recuperacao.png](../evidencias/issue53/graficos/07_resiliencia_recuperacao.png) — Linha do tempo de falha e recuperação.

---

## 7. Limitações Conhecidas e Fronteira Fase 1 vs. Fase 2

### Limitações Técnicas e Experimentais (Preservadas Integralmente)

1. **Ambiente local em máquina única** (Windows 11, 12 CPUs, 31,77 GB RAM): resultados da Issue #53 e do teste E2E representam medições controladas locais e **não devem ser apresentados como métricas de produção**.
2. **Infraestrutura experimental sem TLS/GSSAPI:** os benchmarks da Issue #53 e o teste E2E em `enade-bench53` utilizaram Kafka e Elasticsearch em modo desenvolvimento isolado (sem TLS/Kerberos), enquanto a pilha protegida (`docker-compose.security.yml`) foi validada separadamente em modo seguro; em produção o custo de TLS/GSSAPI soma-se à latência base.
3. **Uso somente leitura do OpenLDAP persistente:** `enade-openldap` foi consultado estritamente em modo leitura para emissão de JWTs reais durante os benchmarks e o teste E2E, preservando dados e volumes.
4. **Limites do cache Redis observados:** sob concorrência `c=8`, o `p99` aumentou `+3,22%` (`76,607 ms` → `79,077 ms`), e em cargas sem repetição (`0%` hit rate) o pipeline de cache adiciona pequena sobrecarga.
5. **Consumidor experimental e ausência de transação distribuída:** o consumidor da Issue #53 reutilizou os módulos do projeto sem configurar implantação gerenciada, e não há transação distribuída 2PC entre Kafka e Elasticsearch (semântica *at-least-once* mitigada por `_id` determinístico).
6. **Licenciamento Kerberos no Elasticsearch:** o realm Kerberos nativo do Elasticsearch requer licença comercial Platinum/Enterprise; utiliza-se HTTPS TLS + contas de menor privilégio (`svc_api` e `svc_consumer`) suportadas na licença Basic.
7. **Dependência local de PDFs e Tesseract:** PDFs oficiais do INEP não são versionados (`data/raw/` no `.gitignore`); o pipeline do ENADE 2017 depende de Tesseract OCR instalado localmente no Windows (`C:\Program Files\Tesseract-OCR\tesseract.exe`).
8. **CORS da API para o frontend:** `api/main.py` ainda não inclui `CORSMiddleware` configurável por ambiente — ponto a alinhar com a PR #60 na Fase 2.

### O que já é demonstrável agora vs. o que depende da Issue #52

- **Demonstrável hoje (Fase 1):** extração oficial ENADE 2021 (40 questões + 9 imagens), publicação em lote no Kafka (`producer/publicar_lote_canonico.py`), consumo + validação + DLQ + indexação no Elasticsearch, consulta/filtros/estatísticas/cache/sessões/exportação JSON e PDF na API autenticada com OpenLDAP LDAPS + JWT + RBAC, verificação da pilha segura Kerberos `SASL_SSL` e Elasticsearch HTTPS, além dos 7 gráficos e tabelas da Issue #53.
- **Aguardando a conclusão da Issue #52 (PR #60 — Fase 2):** interface web de login LDAP/JWT, busca/filtros/exibição visual de imagens no navegador, montagem e exportação de listas pela UI, capturas de tela da interface, validação de compatibilidade CORS/contrato entre `frontend/` e `api/` e apresentação final da plataforma completa.
