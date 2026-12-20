# Baseline — Auditoria 18–19 Dez 2026

Snapshot limpo (zero segredos) da primeira rodada comparativa entre:

- **Maritaca:** `sabia-s5` (PRO) / `sabia-s5-nano` (FLASH) — via `openai/`
- **DeepSeek:** `deepseek-v4-pro` (PRO) / `deepseek-v4-flash` (FLASH) — via `anthropic/`

Como o `spendlogs_raw.csv` reúne os dois provedores no mesmo arquivo (108 linhas), use `--model-filter` no analisador para fatiar por provedor:

```bash
python3 ../../../bin/analyze_spendlogs.py spendlogs_raw.csv --pricing ../../../config/pricing.json --model-filter sabia --balance-start <saldo-inicial> --balance-end <saldo-final> --currency BRL
python3 ../../../bin/analyze_spendlogs.py spendlogs_raw.csv --pricing ../../../config/pricing.json --model-filter deepseek --balance-start <saldo-inicial> --balance-end <saldo-final> --currency USD
```

Para os números consolidados e achados de infraestrutura desta rodada, consulte `../../../docs/BASELINE_2026-12-19.md`.
