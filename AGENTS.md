# AGENTS.md — Guia de Agente (repositório público)

Este arquivo orienta agentes de IA que trabalham neste repositório. Mantenha-o simples:
comandos reais, layout e fronteiras. Sem jargões internos.

## Comandos principais

```bash
python3 -m unittest discover -s tests -v          # testes do kit
python3 bin/audit_runner.py --list-providers      # presets disponíveis
python3 bin/audit_runner.py --list-scenarios      # cenários disponíveis
python3 bin/audit_runner.py --provider maritaca --dry-run   # valida configuração
python3 bin/compare_runs.py runs/<run1> runs/<run2> [--out comparativo.md]
```

## Layout

| Caminho | Conteúdo |
| --- | --- |
| `bin/` | Runner, analisador de SpendLogs, comparador e helpers de ambiente |
| `config/` | Presets (`providers.json`, `pricing.json`) e `env.example.json` |
| `scenarios/` | Suítes de cenários e prompts |
| `fixtures/public/` | Material aberto dos cenários públicos |
| `tests/` | Testes unitários do kit |
| `runs/` | Saídas padronizadas das rodadas (`runs/README.md` tem o padrão) |
| `docs/` | Metodologia, baseline operacional e guias |

## Fronteiras

- `config/env.json` **nunca** é versionado (contém caminhos locais): use
  `config/env.example.json` como referência.
- `runs/legacy/**` são snapshots read-only — nunca edite, mova ou apague arquivos internos.
- Antes de qualquer publicação, sanitize caminhos pessoais e dados sensíveis; nada de
  credenciais entra no repositório (scan automático `secret_scan.txt` nas rodadas).

## Licença e ponteiros

- Licença: `LICENSE` (Apache-2.0). Atribuição/marcas: `NOTICE`.
- Contribuição: `CONTRIBUTING.md`. Segurança: `SECURITY.md`.
