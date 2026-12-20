# Contribuindo com o eklus-llm-audit

Obrigado por contribuir! Este repositório é mantido sob a **Apache License 2.0** — veja
`LICENSE` e `NOTICE`. Não exigimos CLA formal: contribuições enviadas voluntariamente
ficam sob os termos da própria licença (§5 da Apache-2.0). Uma DCO pode ser avaliada no
futuro caso necessário.

## Como contribuir

1. Abra uma *issue* descrevendo o problema ou a proposta (bugs, novos provedores,
   melhorias de métricas, documentação).
2. Para mudanças de código, abra um Pull Request com descrições claras; se possível,
   aponte em qual arquivo/métrica a mudança impacta.
3. Mantenha o escopo pequeno e verificável. Refatoração expansiva não acompanhada de
   evidência tende a ser recusada.

## Adicionando um novo provedor

1. Acrescente a entrada em `config/providers.json`:
   chaves `pro`, `flash`, `deep`, `currency` e `note`.
2. Acrescente as tarifas unitárias USD/token em `config/pricing.json`
   (`upstream`, `input_cost_per_token`, `output_cost_per_token`,
   `cache_read_input_token_cost`).
3. Confirme que seu proxy LiteLLM expõe os modelos e rode uma rodada de fumaça:
   `python3 bin/audit_runner.py --provider <nome> --label <rótulo> --balance-start <saldo>`.
4. Atualize qualquer documentação afetada (README/docs) apenas se necessário.

## Checklist de Pull Request

- [ ] `python3 -m unittest discover -s tests -v` passa (10/10).
- [ ] Nenhum segredo, token, caminho pessoal ou credencial foi introduzido.
- [ ] Cabeçalhos SPDX (`Apache-2.0`) presentes nos arquivos de código alterados.
- [ ] Commits descritivos (padrão convencional: `feat:`, `fix:`, `docs:`, `chore:`).
- [ ] Mudanças de dados rodam contra cópias locais de `runs/`; snapshots legados
      (`runs/legacy/**`) permanecem intactos.

## Conduta

Seja respeitoso e focado em evidências. Discussões técnicas são bem-vindas; ataques
pessoais não.
