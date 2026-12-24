---
project: eklus-llm-audit
---

# PRD: Extrator GraphRAG do Repo eklus-llm-audit

**Projeto afetado:** eklus-llm-audit (1 script extrator).

## 1. Introduction/Overview

O onboarding gerou a topologia e o `repos.py` com **placeholder** de extrator
(`scripts/graphrag_generate_graph.py`) para este repo. Para o índice semântico
(GraphRAG) funcionar, o repo precisa de um **extrator real**: um script que emite o
grafo de símbolos (`nodes`/`edges`) no schema comum (ADR-004). Esta PRD escreve
esse extrator, depois que a PRD de setup documentou o tech stack do repo.

## 2. Goals

- Um extrator para o repo, emitindo `{nodes, edges}` no schema comum.
- Determinístico (mesma entrada → saída byte-idêntica).
- Zero alteração em código de produto (apenas o script novo).

## User Stories
### US-001: Extrator GraphRAG do repo eklus-llm-audit

**type:** feature

**required_intelligence:** "pro"

**Description:** Como a persona eklus-llm-audit-dev, analisar o tech stack e os símbolos reais de eklus-llm-audit/ (entidades, use cases, endpoints, tabelas, datasets...) e escrever `eklus-llm-audit/scripts/graphrag_generate_*.{py,ts,dart}` que emite o JSON no schema comum `{nodes, edges}`.

**Acceptance Criteria:**

- [x] O script roda e emite `nodes[]` + `edges[]` válidos.
- [x] `nodes[].file`/`line` relativos ao repo (nunca absolutos).
- [x] Determinístico (duas execuções → bytes idênticos).
- [x] Header de copyright no script.
- [x] Nenhum arquivo de código de produto alterado (só o script novo).
- [x] Checagem final: `python3 -m py_compile` do novo script sem erros e testes existentes (`tests/`) verdes após a mudança.

## 4. Functional Requirements

- FR-1: schema comum — `nodes`: id/type/name/file/line/attrs; `edges`: from/to/type/file/line.
- FR-2: determinismo byte-a-byte (duas execuções → bytes idênticos).
- FR-3: `nodes[].file`/`line` relativos ao repo; `attrs.repo` preenchido pela mesclagem.

## 5. Non-Goals (Out of Scope)

- Chunking/embedding/API de consulta (fora do Módulo 3).
- Atualizar o `repos.py` (o catálogo `prd-graphrag-catalogo-repos` faz isso).
- Regenerar os grafos na própria PRD (o `graphrag-run.sh run && merge` faz isso depois).
- Alterar código de produto.

## 6. Design Considerations

Estratégia de parseamento por tech stack: AST (TypeScript/Dart/Python), introspecção (FastAPI/Pydantic), parsing (YAML/HCL/OpenAPI). A PRD de setup deste repo já documentou o stack em `<repo>/docs/ARCHITECTURE.md` — usar como fonte.

## 7. Technical Considerations

- **Tier:** `required_intelligence "pro"` — síntese arquitetural (escolher a estratégia de parseamento); rebaixar para `deep-context` se o corpus do repo superar 100k tokens (AGENTS.md §0.4).
- **Copyright:** header de copyright do titular do repo (cliente) em todo script gerado.
- **Determinismo:** o gate pós-rodada (Check 3) re-executa o extrator e compara bytes.
- **TDD RED (extrator):** o RED deste extrator é a verificação de determinismo — rodar o script duas vezes (`node` ou `python3`) e comparar a saída com `diff`, sem exigir test runner do repo; bytes idênticos é o critério.
- **RED-NA:** se o repo do cliente não tiver suíte de testes configurada, o RED é dispensado (quality-gate-only); a verificação de determinismo acima permanece como âncora do RED e gate pós-rodada (Check 3).

## 8. Success Metrics

- O extrator emite JSON válido.
- `graphrag-run.sh run && merge` exit 0 (gate Checks 1-5).
- `repos.py` sem placeholders (após a `prd-graphrag-catalogo-repos`).

## 9. Open Questions

- ~~Repo ainda vazio (sem código)~~ — **RESOLVIDA (2026-12-23)**: inventário confirma código real em `bin/` (`audit_runner.py`, `analyze_spendlogs.py`, `compare_runs.py`, `audit_env.zsh`) e `tests/test_audit_kit.py`; extrator aplicável.
- Extratores em linguagens sem suporte a AST/parseamento: estratégia manual + nota no `round_notes.json`.
