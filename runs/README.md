# Convenções das rodadas (`runs/`)

## 1. Padrão oficial de pastas

Cada execução do `bin/audit_runner.py` cria uma pasta por provedor/rodada:

```text
runs/<YYYY-MM-DDTHH-MM-SSZ>_<label>/
```

- Timestamp UTC (`%Y-%m-%dT%H-%M-%SZ`), seguido de `_` e do rótulo (`--label`) sanitizado.
- Uma pasta por provedor/rodada; nunca sobrescreve anterior.
- Conteúdo típico: `run_meta.json`, `state.json`, `results.jsonl`, `responses/`, `artifacts/`, `litellm.log`, sumário de alertas da rodada, `spendlogs_full.csv`, `spendlogs_delta.csv`, `spendlogs_analysis.json`, `secret_scan.txt` e `report.md`.
- Retomada após interrupção: `python3 bin/audit_runner.py --resume runs/<pasta-da-rodada>`.

Exemplos: `runs/2026-12-19T17-48-04Z_maritaca-peak/`, `runs/2026-12-20T..._deepseek-offpeak/`.

## 2. Comparação entre rodadas

Use `bin/compare_runs.py` com duas ou mais pastas padrão:

```bash
python3 bin/compare_runs.py \
  runs/<run-1> \
  runs/<run-2> \
  --pricing config/pricing.json \
  --out comparativo.md
```

- Argumentos posicionais: dois ou mais diretórios de rodada (obrigatórios).
- `--pricing`: mapa de tarifas (default: `config/pricing.json`).
- `--out`: opcional; salva a tabela Markdown além de imprimir.
- Pastas sem `run_meta.json` (como snapshots legados) são puladas com aviso `[SKIP]`.

## 3. Snapshot legado (`runs/legacy/baseline_2026-12-19/`)

- Pasta **read-only**, anterior ao runner (sem `run_meta.json`); não mover nem apagar arquivos internos (inclusive `spendlogs_raw.csv`).
- Consumida pelo teste `test_analyze_baseline_spendlogs_reconciliation` (`tests/test_audit_kit.py`).
- Análise por fatiamento de modelo:

```bash
python3 bin/analyze_spendlogs.py runs/legacy/baseline_2026-12-19/spendlogs_raw.csv \
  --pricing config/pricing.json --model-filter sabia
```

## 4. Rodadas reconstruídas

A pasta `2026-12-19T17-48-04Z_maritaca-peak/` foi reconstruída fielmente a partir de `spendlogs_delta.csv` (82 linhas) e dos registros da sessão (`results.jsonl` e afins). Artefatos originais NÃO recuperados (mantidos ausentes por design): `litellm.log`, `responses/*` e scripts auxiliares do cenário `C4`. Reconstruções são marcadas com `"reconstructed": true` no `run_meta.json` e nunca devem inventar conteúdo ausente.

## 5. Higiene e anonimização (hardening de divulgação)

Em 2026-12-19 estas pastas passaram por um ciclo de higienização para publicação pública, **sem alterar os valores medidos**:

- O rótulo da rodada v2 foi renomeado para um nome neutro (`maritaca-peak`); métricas e vereditos permaneceram idênticos.
- Manifestos operacionais, sumários legados de alertas do proxy, saldos de conta e dumps de configuração foram removidos ou reduzidos a metadados genéricos.
- Listas de arquivos privados em artefatos do cenário `C4` foram substituídas por descritores anonimizados (`<private-file-N>`).
- Caminhos absolutos do host foram trocados por caminhos relativos (`spendlogs_analysis.json`).
- Metadados de versão/topologia do ambiente foram omitidos da publicação; o `run_meta.json` mantém apenas campos funcionais.

### 5.1 Hashes SHA-256 (estado pós-sanitização)

| Arquivo | SHA-256 |
|---|---|
| `runs/2026-12-19T17-48-04Z_maritaca-peak/report.md` | `1bda589c4bcd921c3c146d95b56a76c3b053a3d86e886653cbeb880f605ae238` |
| `runs/2026-12-19T17-48-04Z_maritaca-peak/results.jsonl` | `2387797237edb99adeab057829dcb0faa56b89e054a640f3eab3dc23b20d6226` |
| `runs/2026-12-19T17-48-04Z_maritaca-peak/run_meta.json` | `f52a40f03eea3e59911b03123f9a31560fde9b03799dd3f8e1d864b00c50fa4b` |
| `runs/2026-12-19T17-48-04Z_maritaca-peak/artifacts/C4_git_status.txt` | `f549e21aa3780d2d09d95cad2186cb6cc6a1b79ce1c99b31889623a6f443a734` |
| `runs/2026-12-19T17-48-04Z_maritaca-peak/spendlogs_analysis.json` | `e4e42ed548701baa3ced0b5be1fbcecdcacdc9f9a3627b1abf640fece107f35e` |
| `runs/legacy/baseline_2026-12-19/timestamps_raw.csv` | `c6fd49d52d6b34e943f29843dcd4f504c42db65bf0cf11e779e97bc2b7a022f5` |
| `runs/legacy/baseline_2026-12-19/spendlogs_raw.csv` (âncora de integridade, intacto) | `b67f247d6948f766cd60d562d2aaaf022ec9d3dcb4901bef75ed41f970b052cc` |

### 5.2 Sanitizações anteriores (histórico)

- Sanitização de caminho pessoal apenas na linha de traceback de `runs/legacy/baseline_2026-12-19/C4_maritaca_tests.txt` (dados numéricos intactos): SHA-256 pré-sanitização `e9b74816c963af51ed6f3a70d2746f4523523a2163d622230249b61850452510`; pós-sanitização `a8e28ab4cb0ec9cbb20393f018adacab5a756c204de84a88e4fed9f83b89ce17`.
- Sanitização do cabeçalho proprietário de `runs/legacy/baseline_2026-12-19/C4_maritaca_test_tariff_window.py` (substituído por SPDX/Apache-2.0; lógica dos testes intacta): SHA-256 pré `7f79069377481c045aec5eecdb92b7e4a6048a3ea155e995649afba62a176768`, pós `7c781f6f58c338f21afe27d4e4ddb0232d2a7e49a2a9bc74088755a82b5a2891`.
