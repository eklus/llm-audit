# eklus-llm-audit

Kit independente e reproduzível (100% **Python 3 stdlib + zsh/bash**, sem `pip install`) para auditar provedores e modelos LLM dentro do fluxo **Eklus Engine / LiteLLM / Claude Code**.

Mantido em repositório próprio e independente, para que os cenários de escrita (`C4` / `audit_sandbox/`) nunca poluam o histórico Git do projeto auditado.

> **TL;DR (EN):** Reproducible LLM audit harness for LiteLLM gateways: cost reconciliation, prompt caching, reasoning tokens, and agentic TDD benchmarks (Python stdlib only).

**Status da rodada v2 (Maritaca):** **76 OK / 0 falhas roteadas** na rodada publicada `2026-12-19T17-48-04Z_maritaca-peak` (reconstrução parcial a partir de `spendlogs_delta.csv` + registros da sessão; artefatos ausentes listados em `runs/README.md`). Limitações conhecidas documentadas em `docs/`.

**Gráficos comparativos da baseline (Maritaca × DeepSeek):** consulte a seção **Benchmarks (gráficos)** adiante neste documento.

## O que este projeto resolve

- **Sem dependência de `/tmp`:** todas as funções de troca de modelo e exportação do Postgres ficam em `bin/audit_env.zsh`.
- **Configuração dinâmica de modelos:** troque provedor/modelo por preset em `config/providers.json` ou via `--pro` / `--flash` / `--deep` sem editar código.
- **Imune a clock drift do WSL2:** o orquestrador mede durações com `time.monotonic()` e isola os registros do `LiteLLM_SpendLogs` por diferença de `request_id` (`baseline_request_ids.txt` -> `spendlogs_delta.csv`).
- **Retomável:** se o terminal fechar no meio de uma rodada, use `--resume <pasta-em-runs>`.
- **Métricas reais de Prompt Caching e Reasoning:** lê `metadata.usage_object` em vez da coluna `cache_hit` (que mede cache de resposta do proxy).
- **Validadores automáticos e scan de segredos:** valida `C4` (`unittest discover` + `git status`), `C5` (JSON estrito 5/5) e `C6` (ADRs e citações `<= 20` palavras), e varre os arquivos da rodada antes de encerrar.

## Estrutura do projeto

```text
llm-audit/
├── README.md
├── LICENSE                         # Apache-2.0
├── NOTICE                          # Atribuição e marcas
├── CONTRIBUTING.md
├── SECURITY.md
├── AGENTS.md                       # Guia enxuto para agentes
├── .gitignore
├── config/
│   ├── env.example.json            # Template de configuração (copie p/ env.json)
│   ├── env.json                    # Configuração LOCAL (fora do Git)
│   ├── providers.json              # Presets (maritaca, deepseek e novos que você adicionar)
│   └── pricing.json                # Tarifas USD/token (verificadas em 18–19 Dez 2026)
├── scenarios/
│   ├── suite.json                  # Suíte padrão (fixtures públicos)
│   └── prompts/                    # Prompts dos cenários (C1–C5)
├── fixtures/
│   └── public/                     # Material aberto dos cenários públicos
├── bin/
│   ├── setup.sh                    # Verifica dependências e roda os testes do kit
│   ├── audit_env.zsh               # Funções Docker/Compose/Postgres sem /tmp
│   ├── audit_runner.py             # Orquestrador interativo resumível
│   ├── analyze_spendlogs.py        # Analisador quantitativo de CSV do SpendLogs
│   └── compare_runs.py             # Tabela comparativa Markdown entre 2+ rodadas
├── tests/
│   └── test_audit_kit.py           # Testes automatizados do próprio kit
├── docs/
│   ├── ARCHITECTURE.md             # Arquitetura curada do kit
│   ├── GLOSSARY.md                 # Glossário de domínio
│   ├── BUSINESS.md                 # Posicionamento público do problema
│   ├── PASSO_A_PASSO.md            # Guia operacional completo (início ao comparativo)
│   ├── METODOLOGIA.md              # Desenho experimental e critérios de avaliação
│   └── BASELINE_2026-12-19.md      # Resultados consolidados da baseline Maritaca vs DeepSeek
└── runs/
    ├── README.md                   # Padrão de pastas e convenções das rodadas
    ├── legacy/baseline_2026-12-19/ # Snapshot histórico read-only (pré-runner)
    └── <timestamp>_<label>/        # Rodadas geradas pelo audit_runner.py
```

## Quickstart

```bash
cd llm-audit
cp config/env.example.json config/env.json   # edite conforme seu ambiente
./bin/setup.sh
```

Trilha padrão (reproduzível por terceiros, sem repositórios privados):

```bash
python3 bin/audit_runner.py --provider maritaca --dry-run
python3 bin/audit_runner.py --provider maritaca
```

Listar presets e cenários disponíveis:

```bash
python3 bin/audit_runner.py --list-providers
python3 bin/audit_runner.py --list-scenarios
```

Rodar uma auditoria completa com preset existente:

```bash
python3 bin/audit_runner.py --provider maritaca --label maritaca-peak --balance-start 100.00
```

Rodar qualquer modelo novo direto pela CLI (sem editar JSON):

```bash
python3 bin/audit_runner.py --pro meu-modelo-pro --flash meu-modelo-flash --currency USD --label meu-teste --balance-start 10.00
```

Retestar apenas um cenário isolado (ex.: `C4` após ajuste do seu `litellm_config.yaml`):

```bash
python3 bin/audit_runner.py --provider maritaca --label maritaca-c4-retest --only C4
```

Retomar uma rodada interrompida:

```bash
python3 bin/audit_runner.py --resume runs/<pasta-da-rodada>
```

Comparar duas ou mais rodadas concluídas:

```bash
python3 bin/compare_runs.py runs/<rodada-1> runs/<rodada-2> --out comparativo.md
```

## Como adicionar um novo provedor ou cenário

- **Novo provedor:** adicione uma entrada em `config/providers.json` (chaves `pro`, `flash`, `deep`, `currency`, `note`) e, para reconciliar custo teórico e economia de cache, adicione as tarifas unitárias USD/token em `config/pricing.json` copiadas do seu `litellm_config.yaml`.
- **Novo cenário:** crie `scenarios/prompts/C7.md` e adicione o objeto correspondente em `scenarios/suite.json` (`id`, `title`, `tier`, `session`, `validator`, `prompt`, `notes`).

## Troubleshooting rápido

| Sintoma | Causa provável | Ação |
|---|---|---|
| `compose_override configurado ... nao existe` | Override local ausente ou caminho incorreto | Ajuste `compose_override` em `config/env.json` apontando para `config/local-override.yml` (ou defina `""` se não precisar mais de override) |
| `audit_runner.py` avisa falha no watermark/DB | Container de banco parado ou com nome diferente | Cheque `docker ps` e ajuste `db_container` em `config/env.json` |
| Duração negativa ou `> 200s` no `SpendLogs` | Clock drift do WSL2 | Execute `sudo hwclock -s` antes da rodada; o `audit_runner.py` usa `time.monotonic()` e o `analyze_spendlogs.py` isola saltos automaticamente |
| `C4` falha só com `test_tariff_window.py` criado | Bloqueio no classificador de Bash (erro de compatibilidade de parâmetros) | Inspecione os logs salvos em `runs/<run>/` |
| `C4` no teste manual dá `ModuleNotFoundError` | Invocar `unittest` com caminho absoluto no Python 3.10 | Use `PYTHONPATH="$BASE" python3 -m unittest discover -s "$BASE/audit_sandbox" -p "test_*.py" -v` |

## Benchmarks (gráficos)

Painéis gerados nas rodadas de auditoria Maritaca × DeepSeek (`runs/`, baseline `2026-12-19`; ativos em [`docs/assets/`](docs/assets/)):

![Confiabilidade, latência streaming e tempo total](docs/assets/grafico_confiabilidade-100_gargalo-latencia-tempo-total.png)

![Custo por cenário e eficiência unitária](docs/assets/grafico_custo-por-cenario_eficiencia-unitaria.png)

![Linha do tempo da suíte (57 chamadas)](docs/assets/grafico_linha-do-tempo.png)

![Classificador de Bash e composição do output](docs/assets/grafico_classificador-de-bash_e_composicao-do-output.png)

---

## Licença, contribuições e contato

- Código e documentação sob **Apache-2.0** (ver `LICENSE`); atribuição e marcas em `NOTICE`.
- Contribuições: `CONTRIBUTING.md` · Segurança: reporte privado via GitHub *Private Vulnerability Reporting* (ver `SECURITY.md`).
- Ecossistema: [Backforend / Eklus Engine](https://backforend.com/eklus?utm_source=github-llm-audit&utm_medium=readme&utm_campaign=llm-audit)
- Contato institucional: `contato@backforend.com.br` · `legal@backforend.com.br`.
- Rodadas publicadas: baseline v1 (`baseline_2026-12-19`, Maritaca vs DeepSeek) e rodada v2 (`2026-12-19T17-48-04Z_maritaca-peak`, reconstrução parcial — artefatos ausentes listados em `runs/README.md`). Limitações conhecidas documentadas em `docs/`.
