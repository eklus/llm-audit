# Metodologia da Auditoria Comparativa Eklus

## 1. Desenho experimental

A suíte avalia provedores e modelos LLM **dentro do harness real do Eklus** (LiteLLM proxy, virtual key escopada, personas, skills e auto-mode do Claude Code), cobrindo 6 famílias de tarefa em 7 execuções:

| ID | Tier | Sessão | Objetivo | Validador automático |
|---|---|---|---|---|
| **C1** | PRO | Nova | Bootstrap, carregamento de contexto/persona e visão do workflow ai-driven | Revisão humana |
| **C2p** | PRO | Reuso (`C1`) | Leitura guiada de documentação exemplo com **cache quente (turno 1)** | Revisão humana |
| **C3p** | PRO | Nova | Code review estático de script exemplo (fixture público) sem editar | Conferência contra código numerado |
| **C4** | PRO | Nova | Ciclo agêntico TDD completo (`RED` → `GREEN`) em `audit_sandbox/` sem tocar arquivos existentes | `unittest discover` + `git status` |
| **C6p** | PRO | Nova | Leitura multi-arquivo (4 ADRs de exemplo), dependências cruzadas e citações literais (`<= 20` palavras) | Presença dos 4 docs + contagem de palavras |
| **C5** | FLASH | Nova | Classificação de 5 logs em **JSON estrito** (sem markdown, sem `<think>`) | Parse JSON + esquema exato |

### Por que `C6p` roda antes de `C5`?
Executar `C6p` (PRO) logo após `C4` (PRO) mantém todas as tarefas PRO em bloco e deixa `C5` (FLASH) por último, evitando um restart/troca de chave virtual desnecessária (`PRO -> FLASH -> PRO`).

### Por que `C5` força `PRO=flash` e `FLASH=flash`?
No Claude Code dentro do container `app`, o loop principal consome o modelo definido no slot PRO. Declarar o modelo leve nos dois slots garante que o cenário `C5` teste efetivamente o tier leve (ex.: `sabia-s5-nano` ou `deepseek-v4-flash`) e passe pelo ciclo de inicialização do provedor.

---

## 2. Métricas e regras anti-viés

### Prompt caching real (não usar `cache_hit`)
No `LiteLLM_SpendLogs`, a coluna `cache_hit` mede **cache de resposta do proxy**, gravando `False` ou `None` mesmo quando >99% do prompt foi lido do cache do provedor. O `analyze_spendlogs.py` lê exclusivamente:
- `metadata.usage_object.prompt_tokens_details.cached_tokens` (fallback: `metadata.usage_object.cache_read_input_tokens`)
- `metadata.usage_object.completion_tokens_details.reasoning_tokens`

São reportadas duas taxas de cache:
- **Cache total:** `sum(cached_tokens) / sum(prompt_tokens)` em todas as chamadas `success`.
- **Cache quente:** apenas turnos com `cached_tokens > 0`, excluindo cold starts e o classificador não-streaming.

### Latência streaming vs. classificador não-streaming
Chamadas internas do classificador de Bash (típico: 50k–60k tokens de prompt, `cached=0`, `ttft_s ~= dur_s`) são separadas das chamadas de streaming para não distorcer a mediana e o P90 do TTFT percebido pelo usuário.

### Imunidade a clock drift do WSL2
- Durações ponta a ponta de cenário usam `time.monotonic()` no `audit_runner.py`.
- Isolamento de chamadas no Postgres usa diferença de `request_id` (`baseline_request_ids.txt`), nunca faixa fixa de `startTime`.
- Linhas com `dur_s < 0` ou `dur_s > 200s` são marcadas como `clock_jump_rows` e excluídas de TTFT/duração, mas **mantidas** no cálculo de custo e tokens.

### Reconciliação financeira
- **Custo logado (USD config):** somatório de `spend` no `LiteLLM_SpendLogs`, conferido linha a linha contra `config/pricing.json`.
- **Custo real (painel):** `balance_start - balance_end` no console oficial do provedor.
- **Eficiência normalizada:** `USD / 1M tokens totais (in+out)` e `USD / 1M tokens visíveis (completion - reasoning)` — crucial porque modelos com alto percentual de `reasoning` geram custo/latência invisível maior para entregar a mesma resposta.
- **Janela tarifária:** sempre registrar se cada rodada ocorreu em horário `peak` ou `off-peak` (BRT para Maritaca; UTC seg–sex para DeepSeek).

---

## 3. Segurança e higiene de evidências

- `audit_env.zsh` nunca exporta `api_key`, `messages`, `response` ou `proxy_server_request` do Postgres.
- `audit_runner.py` executa varredura automática por padrões `sk-`, `github_pat_`, `AI_PROVIDER_*_TOKEN=`, `Bearer <long>` e pelo valor literal de `LITELLM_MASTER_KEY` (se presente no ambiente, sem imprimi-lo).
- O `audit_sandbox/` é removido ao final de cada rodada (exceto com `--keep-sandbox`) para manter o workspace alvo limpo.
