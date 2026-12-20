# Arquitetura do kit (curada)

O `eklus-llm-audit` é um harness reproduzível de auditoria de provedores LLM executados
atrás de um proxy LiteLLM. Fluxo principal:

```text
config/env.json ──► bin/audit_runner.py ──► captura de watermark (request_ids)
        │                    ├── executa cenários da suíte (scenarios/)
        │                    │     └── validadores automáticos (C4 TDD, C5 JSON, C6 ADRs)
        │                    ├── exporta spendlogs do Postgres (delta por request_id)
        │                    ├── bin/analyze_spendlogs.py (métricas de cache/reasoning/custo)
        │                    └── relatório da rodada (report.md + scans)
        └────────────────────► bin/compare_runs.py compara 2+ rodadas (Markdown)
```

## Componentes

| Módulo | Responsabilidade |
| --- | --- |
| `audit_runner.py` | Orquestração interativa resumível; checkpoints atômicos; flags de operação parcial |
| `analyze_spendlogs.py` | Leitura de CSV do `LiteLLM_SpendLogs`; métricas por modelo; isolamento de clock drift |
| `compare_runs.py` | Consolidação comparativa entre rodadas |
| `audit_env.zsh` | Integração Docker Compose/Postgres parametrizada por variáveis `AUDIT_*` |
| `setup.sh` | Verificação de dependências + testes + dry-run inicial |

## Princípios

- Stdlib only (Python 3 puro) — sem `pip install`.
- Configuração por ambiente (`config/env.json`, variáveis de ambiente), nunca hardcoded.
- Dados primeiro: métricas derivam exclusivamente de `spendlogs_delta.csv` e do campo
  `metadata.usage_object` (cache real), jamais da coluna de cache do proxy.
- Sanidade anti-segredo: toda rodada termina com varredura (`secret_scan.txt`).
- Extensibilidade: novos provedores entram por `providers.json` + `pricing.json`; novos
  cenários por `suite.json`/prompts; trilhas públicas usam fixtures abertos.
