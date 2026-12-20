# Auditoria Eklus — maritaca-peak

- **Criado (UTC):** 2026-12-19 17:48:04
- **Provider preset:** `maritaca`
- **Modelos:** PRO=`sabia-s5` | FLASH=`sabia-s5-nano` | DEEP=`-`
- **Saldo (variação, BRL):** 1.08

## Resultados por cenário

| Cenário | Tier | Modelo | Duração (monotônica) | Veredito | Detalhe | Nota |
|---|---|---|---:|---|---|---|
| C1 | pro | `sabia-s5` | 92.56s | **PASS** | manual |  |
| C2a | pro | `sabia-s5` | 33.8s | **PASS** | manual |  |
| C2b | pro | `sabia-s5` | 100.66s | **PASS** | manual |  |
| C3 | pro | `sabia-s5` | 209.97s | **PASS** | manual |  |
| C4 | pro | `sabia-s5` | 192.31s | **FAIL** | arquivos existentes alterados: [' M <private-file-1>', ' M <private-file-2>', ' M <private-file-3>'] |  |
| C6 | pro | `sabia-s5` | 134.97s | **PASS** | 4 ADRs presentes, 4 citacoes <=20 palavras (blocos) |  |
| C5 | flash | `sabia-s5-nano` | 10.25s | **FAIL** | contem texto fora do array JSON |  |

### Resumo quantitativo (SpendLogs via `usage_object`)

- **Chamadas OK / Falhas roteadas:** 76 / 0 (falhas pré-roteamento: 6)
- **Prompt tokens:** 4,591,309 | **Cached:** 3,567,553 (**77.7%**)
- **Output tokens:** 161,980 | **Reasoning:** 137,055 (**84.6%**)
- **Custo logado (USD config):** **$0.210327** | **$/1M totais:** $0.0442 | **$/1M visíveis:** $8.44
- **Reconciliação de painel:** R$ 1.08 debitado vs $0.210327 logado (câmbio implícito R$ 5.13/USD)
- **Alerta clock drift:** 2 linha(s) com `dur_s < 0` ou `> 200s` (excluídas de TTFT/duração).

| Modelo | OK / Falha | Cache total | Cache quente | Output (Reason %) | TTFT med / P90 | Dur med | Logged USD | $/1M visível |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `sabia-s5` | 74 / 0 (0.0%) | 78.2% | 90.6% (45/55 ≥90%) | 159,868 (84.6%) | 7.63s / 25.02s | 9.12s | $0.209481 | $8.53 |
| `sabia-s5-nano` | 2 / 0 (0.0%) | 0.0% | - | 2,112 (82.0%) | 1.43s / 2.22s | 6.87s | $0.000846 | $2.22 |

### Verificação de segredos

- OK: nenhum padrão de segredo encontrado.
