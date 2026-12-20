# Glossário

| Termo | Definição |
| --- | --- |
| SpendLogs | Tabela do LiteLLM que registra chamadas, tokens e custo por requisição. |
| Watermark (request_id) | Conjunto de IDs capturado antes da rodada para isolar apenas as chamadas novas (`spendlogs_delta.csv`). |
| Cache real vs. cache do proxy | Cache real vem de `usage_object.prompt_tokens_details.cached_tokens`; a coluna `cache_hit` mede outro fenômeno (cache de resposta do proxy). |
| Reasoning tokens | Tokens de pensamento retornados pelo modelo; cobrados mas invisíveis ao usuário. |
| Clock drift | Saltos de relógio (comuns em WSL2) detectados por duração negativa/excessiva; excluídos de estatísticas de latência. |
| Sandbox (`audit_sandbox/`) | Área temporária criada no workspace alvo para o cenário TDD (C4), removida ao fim da rodada. |
| Cenário (C1…C6) | Cada tarefa padronizada da suíte (bootstrap, gates, code review, TDD, leitura multi-arquivo, JSON estrito). |
| Suíte padrão | `scenarios/suite.json` — conjunto reproduzível por terceiros usando fixtures abertos. |
| Reconstrução de rodada | Reprocessamento de dados originais (spendlogs + registros de sessão) para refazer uma pasta de rodada quando artefatos intermediários faltam. |
| Snapshot legado | `runs/legacy/**` — evidências históricas imutáveis mantidas como estão. |
