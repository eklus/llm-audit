# Passo a Passo Operacional — Auditoria Eklus LLM

Este guia cobre todo o ciclo: instalação, preparação do ambiente, execução de `C1` → `C2p` → `C3p` → `C4` → `C6p` → `C5`, reteste isolado (`--only C4`), análise de logs e restauração do ambiente.

---

## 1. Localizar e inicializar o kit (uma única vez)

1. Clone/puxe este repositório e entre na pasta:
   ```text
   llm-audit/
   ```
2. Execute o setup:
   ```bash
   cd llm-audit
   ./bin/setup.sh
   ```
   O script:
   - Verifica `python3`, `docker`, `git` e `zsh`.
   - Aplica `chmod +x` nos scripts em `bin/`.
   - Roda `tests/test_audit_kit.py` e `--dry-run`.
3. *(Opcional)* Se você possui um override local do compose, coloque-o em `config/local-override.yml` e ajuste `config/env.json`:
   ```json
   "compose_override": "config/local-override.yml"
   ```
   Se não usa override local (a imagem publicada já resolve), defina `"compose_override": ""`.

---

## 2. Checklist pré-voo (antes de cada rodada)

1. **Relógio do WSL2 sincronizado** (evita saltos de ±280 s nas métricas do Postgres):
   ```bash
   sudo hwclock -s
   date -u '+%Y-%m-%d %H:%M:%S UTC'
   ```
2. **Workspace alvo limpo** (sem `audit_sandbox/` residual):
   ```bash
   git -C <WORKSPACE> status --short
   ```
3. **Containers no ar** (nomes configuráveis em `config/env.json`; ex.: app, litellm e db):
   ```bash
   docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}'
   ```
4. **Anote o saldo inicial** no painel do provedor (valores conforme a sua conta).
5. **Confira a janela tarifária** (UTC / BRT) e anote no `--label` se está rodando em `peak` ou `offpeak`.

---

## 3. Rodada completa (`C1` → `C2p` → `C3p` → `C4` → `C6p` → `C5`)

Use **duas janelas de terminal**:
- **Terminal A (orquestrador):** onde roda `bin/audit_runner.py`.
- **Terminal B (agente):** onde você inicia o agente na raiz do workspace alvo (`cd <WORKSPACE> && <comando-do-seu-agente>`).

No **Terminal A**, dispare a rodada:

```bash
cd llm-audit

# Exemplo com preset Maritaca:
python3 bin/audit_runner.py \
  --provider maritaca \
  --label maritaca-peak \
  --balance-start 100.00

# Exemplo com preset DeepSeek:
python3 bin/audit_runner.py \
  --provider deepseek \
  --label deepseek-offpeak \
  --balance-start 10.00

# Exemplo com modelo ad-hoc (sem editar providers.json):
python3 bin/audit_runner.py \
  --pro meu-modelo-pro \
  --flash meu-modelo-flash \
  --currency USD \
  --label teste-novo-provedor \
  --balance-start 10.00
```

O que acontece a cada cenário:
1. O runner configura os modelos via `audit_set_models` **apenas quando o tier muda** (`pro` para `C1..C6p`, depois `flash` para `C5`).
2. Captura automaticamente o **watermark de `request_id`** antes do primeiro cenário (imune a clock drift).
3. Exibe se a sessão deve ser **NOVA** ou **REUTILIZADA** (`C2p` reutiliza a janela do `C1` para testar cache quente!).
4. Exibe o prompt exato para copiar e colar no Terminal B.
5. Você pressiona `ENTER` ao enviar o prompt (inicia `time.monotonic()`) e pressiona `ENTER` quando aparecer `Worked for ... / done ...`.
6. Você cola a resposta crua no Terminal A e finaliza com `Ctrl+D` em linha nova — **dica:** se a resposta for longa, salve em `/tmp/resp.txt` e digite `@/tmp/resp.txt` + `Ctrl+D`.
7. Para `C4`, `C5` e `C6p`, o runner executa os validadores automáticos (`unittest discover`, JSON estrito, ADRs/citações) e pergunta se você aceita o veredito (`ENTER`) ou quer sobrescrever (`PASS`/`FAIL`).
8. Ao final de todos os cenários:
   - Solicita o **saldo final** no painel.
   - Salva os logs do proxy e resume eventuais erros num sumário de alertas da rodada.
   - Exporta apenas as linhas novas de `LiteLLM_SpendLogs` para `spendlogs_delta.csv` e gera `spendlogs_analysis.json`.
   - Remove `audit_sandbox/` do workspace alvo (use `--keep-sandbox` se quiser inspecionar depois).
   - Faz varredura de segredos (`secret_scan.txt`).
   - Gera `runs/<timestamp>_<label>/report.md`.

### Se fechar o Terminal A por acidente

Nada é perdido porque `state.json` e `results.jsonl` são atualizados a cada cenário. Retome com:

```bash
python3 bin/audit_runner.py --resume runs/<pasta-da-rodada>
```

---

## 4. Reteste rápido isolado (ex.: validar correção do `C4`)

```bash
python3 bin/audit_runner.py \
  --provider maritaca \
  --label maritaca-c4-retest \
  --only C4 \
  --balance-start 100.00
```

> **Dica:** se quiser manter o `audit_sandbox/` após o reteste para inspeção visual, acrescente `--keep-sandbox`.

---

## 5. Comparar rodadas e analisar a baseline

Padrão de pastas e convenções: ver `runs/README.md`.

Comparar duas ou mais rodadas novas:

```bash
python3 bin/compare_runs.py \
  runs/2026-12-20T..._maritaca-peak \
  runs/2026-12-20T..._deepseek-offpeak \
  --out comparativo.md
```

Fatiar e reanalisar a baseline histórica (`runs/legacy/baseline_2026-12-19/spendlogs_raw.csv`):

```bash
python3 bin/analyze_spendlogs.py runs/legacy/baseline_2026-12-19/spendlogs_raw.csv \
  --pricing config/pricing.json --model-filter sabia \
  --balance-start <saldo-inicial> --balance-end <saldo-final> --currency BRL

python3 bin/analyze_spendlogs.py runs/legacy/baseline_2026-12-19/spendlogs_raw.csv \
  --pricing config/pricing.json --model-filter deepseek \
  --balance-start <saldo-inicial> --balance-end <saldo-final> --currency USD
```

---

## 6. Restaurar o ambiente ao concluir

Volte os modelos padrão no arquivo de ambiente configurado (`.env`) e confirme que não sobrou arquivo não rastreado:

```bash
zsh -c 'source bin/audit_env.zsh && audit_set_models deepseek-v4-pro deepseek-v4-flash ""'
rm -rf <WORKSPACE>/audit_sandbox
git -C <WORKSPACE> status --short
```

*(Caso `config/env.json` tenha `compose_override`, exporte `AUDIT_COMPOSE_OVERRIDE="$(pwd)/config/local-override.yml"` antes do comando `zsh -c` acima.)*
