# Posicionamento público do problema (curto)

Provedores LLM mudam preços, regras de cache e limites com frequência. Auditar custos e
comportamentos exige metodologia reproduzível, não anedotas. O `eklus-llm-audit` nasceu
como o harness interno da EklUS para medir exatamente isso — reconciliação financeira,
eficiência de prompt caching, tokens de reasoning e desempenho agêntico (TDD/code review).

A comunidade ganha acesso à trilha pública de benchmarks e aos instrumentos de medição
(licença Apache-2.0), enquanto estudos de caso internos permanecem documentados como
referência histórica. Os primeiros resultados publicados cobrem dois provedores
(Maritaca e DeepSeek) nas mesmas tarefas, com transparência sobre limitações
(reconstruções parciais, erros ortográficos residuais em PT-BR, drop de reasoning etc.).

Escopo desta página: posicionamento do problema. Estratégia comercial interna fica fora
do repositorio público.
