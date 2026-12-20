# ADR-002: Política de cache de leitura

- Status: Aceita
- Contexto: leituras repetidas encareciam latência e custo.
- Decisão: cache de 5 minutos por chave, invalidação por versão de dado.
- Relacionado: ADR-001, ADR-003.
