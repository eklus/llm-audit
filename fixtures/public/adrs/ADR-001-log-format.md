# ADR-001: Formato de log estruturado

- Status: Aceita
- Contexto: logs dispersos dificultavam busca por incidentes.
- Decisão: todo serviço emite JSON com timestamp UTC, correlação e nível.
- Relacionado: ADR-002.
