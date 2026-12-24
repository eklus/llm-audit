#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 BACKFOREND LTDA
"""Extrator GraphRAG do repo eklus-llm-audit (schema comum ADR-004).

Emite o grafo ``{nodes, edges}`` construido sobre os simbolos REAIS do repo:
modulos/funcoes Python (AST), funcoes de shell (regex), presets e modelos de
``config/*.json``, cenarios e prompts de ``scenarios/suite.json`` e artefatos
de dados referenciados por literais de string no codigo.

CONTRATO
--------
* Saida: um unico JSON gravado em ``scripts/out/graph.json`` (ou ``--out``);
  stdout permanece silencioso; diagnosticos fatais vao para stderr com exit != 0.
* Determinismo byte-a-byte entre execucoes: listas ordenadas canonico,
  ``json.dump(sort_keys=True)``, nenhuma fonte de aleatoriedade/timestamp,
  caminhos sempre relativos ao repo, terminacao LF unica.
* ``nodes[].id`` unicos dentro do repo; a mesclagem prefixa por repo
  (``llm-audit:``) e preenche ``attrs.repo`` -- este extrator NAO emite isso.
* Universo de varredura = ``bin/ config/ scenarios/ tests/`` (paridade com o
  campo ``copy_include`` de ``repos.py``), para que a re-geracao em copia
  isolada do gate pos-rodada produza bytes identicos.
* Stdlib apenas (sem rede, sem credenciais). Nunca le ``config/env.json``
  (contem caminhos locais do operador -- somente o exemplo versionado e lido).

Uso
---
    python3 scripts/graphrag_generate_graph.py [--out PATH]
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO_ROOT / "scripts" / "out" / "graph.json"

CFG_PROVIDERS = "config/providers.json"
CFG_PRICING = "config/pricing.json"
CFG_ENV_EXAMPLE = "config/env.example.json"
SUITE_REL = "scenarios/suite.json"

# Contrato estavel do suite.json: validador -> funcao implementadora.
VALIDATOR_TO_SYMBOL = {
    "c4_tdd": "bin/audit_runner.py::validate_c4",
    "c5_json": "bin/audit_runner.py::validate_c5_json",
    "c6_adrs": "bin/audit_runner.py::validate_c6_adrs",
}

CONFIG_RE = re.compile(r"\b(config/(?:providers|pricing|env\.example)\.json)\b")
ARTIFACT_RE = re.compile(r"\b([A-Za-z0-9_./-]+\.(?:csv|jsonl|txt|log|md|json))\b")

# Whitelist de artefatos .json DO FLUXO DE RODADA (nao arquivos de config):
# evita colisao com o dominio config_file (config/*.json).
JSON_DATASET_WHITELIST = frozenset(
    {
        "state.json",
        "run_meta.json",
        "litellm_alerts_summary.json",
        "spendlogs_analysis.json",
    }
)


class GraphError(Exception):
    """Falha fatal (fail-fast) do extrator."""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def _glob(pattern: str) -> list[str]:
    return sorted(p.relative_to(REPO_ROOT).as_posix() for p in REPO_ROOT.glob(pattern))


def _line_of(text: str, needle: str) -> int:
    """Linha (1-based) da primeira ocorrencia de ``needle``; 1 se ausente."""
    idx = text.find(needle)
    if idx < 0:
        return 1
    return text.count("\n", 0, idx) + 1


# ---------------------------------------------------------------------------
# Coleta Python (AST)
# ---------------------------------------------------------------------------
class _PyVisitor(ast.NodeVisitor):
    """Varre uma arvore mantendo o aninhamento de escopos (modulo/class/def).

    Coleta simbolos (classes, funções/metodos) e candidatas de chamada
    (``foo(...)`` e ``alias.bar(...)``) atribuindo cada chamada ao seu
    invocador mais proximo. Chamadas em nivel de modulo sao ignoradas.
    """

    def __init__(self, rel: str) -> None:
        self.rel = rel
        self.scopes: list[str] = [""]  # "" = nivel de modulo
        self.kinds: list[str] = ["root"]
        self.symbols: list[dict] = []
        self.raw_calls: list[tuple[str, tuple, int]] = []

    def _caller_id(self) -> str:
        joined = ".".join(self.scopes[1:])
        return f"{self.rel}::{joined}"

    def _symbol_id(self, name: str) -> str:
        names = self.scopes[1:] + [name]
        joined = ".".join(names)
        return f"{self.rel}::{joined}"

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        qid = self._symbol_id(node.name)
        self.symbols.append(
            {
                "id": qid,
                "type": "class",
                "name": node.name,
                "file": self.rel,
                "line": node.lineno,
                "kind": "class",
            }
        )
        old_scopes, old_kinds = self.scopes, self.kinds
        self.scopes = old_scopes + [node.name]
        self.kinds = old_kinds + ["class"]
        for st in node.body:
            self.visit(st)
        self.scopes, self.kinds = old_scopes, old_kinds

    def _func(self, node, async_: bool) -> None:
        qid = self._symbol_id(node.name)
        parent_is_class = self.kinds[-1] == "class"
        kind = "method" if parent_is_class else ("async_def" if async_ else "def")
        self.symbols.append(
            {
                "id": qid,
                "type": "function",
                "name": node.name,
                "file": self.rel,
                "line": node.lineno,
                "kind": kind,
            }
        )
        old_scopes, old_kinds = self.scopes, self.kinds
        self.scopes = old_scopes + [node.name]
        self.kinds = old_kinds + ["function"]
        for st in node.body:
            self.visit(st)
        self.scopes, self.kinds = old_scopes, old_kinds

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._func(node, False)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._func(node, True)

    def visit_Call(self, node: ast.Call) -> None:
        if len(self.scopes) > 1:  # dentro de um frame (nao em nivel de modulo)
            func = node.func
            cand = None
            if isinstance(func, ast.Name):
                cand = ("bare", func.id, "")
            elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
                cand = ("attr", func.value.id, func.attr)
            if cand:
                self.raw_calls.append((self._caller_id(), cand, node.lineno))
        self.generic_visit(node)


def _strings_of(tree: ast.AST) -> list[str]:
    """Todas as constantes string da arvore (literais, docs e help textos)."""
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            out.append(node.value)
    return out


def _imports_of(tree: ast.AST, stem2mod: dict) -> list[dict]:
    """Importacoes de primeiro grau no corpo do modulo.

    Retorna registros ``{lineno, local, target, remote}``: ``target`` e o
    modulo varrido alvo (via mapa de stems) ou ``None`` (biblioteca externa);
    ``remote`` e o nome original importado quando conhecido.
    """
    regs: list[dict] = []
    for st in tree.body:
        if isinstance(st, ast.Import):
            for al in st.names:
                root = al.name.split(".")[0]
                regs.append(
                    {
                        "lineno": st.lineno,
                        "local": al.asname or root,
                        "target": stem2mod.get(root),
                        "remote": None,
                    }
                )
        elif isinstance(st, ast.ImportFrom):
            if st.level:  # relative imports nao usados neste repo
                continue
            target = stem2mod.get(st.module.split(".")[0])
            for al in st.names:
                regs.append(
                    {
                        "lineno": st.lineno,
                        "local": al.asname or al.name,
                        "target": target,
                        "remote": al.name,
                    }
                )
    return regs


# ---------------------------------------------------------------------------
# Orquestracao da construcao do grafo
# ---------------------------------------------------------------------------
class Graph:
    def __init__(self) -> None:
        self.nodes: dict[str, dict] = {}
        self.edges: list[dict] = []
        self.shell_strings: list[tuple[str, str]] = []

    def add_node(self, **node) -> None:
        nid = node["id"]
        if nid in self.nodes:
            raise GraphError(f"id duplicado: {nid}")
        node.setdefault("attrs", {})
        self.nodes[nid] = node

    def add_edge(self, frm: str, to: str, type_: str, file: str, line: int, **attrs) -> None:
        self.edges.append({"from": frm, "to": to, "type": type_, "file": file, "line": line, "attrs": attrs})

    def has_symbol(self, sym_id: str) -> bool:
        return sym_id in self.nodes

    # -------- resolucao de importacoes/chamadas -------------------------
    def resolve_python_edges(self, file_data: dict[str, dict]) -> None:
        for rel, data in file_data.items():
            importer_mod_id = rel  # id do modulo = proprio caminho relativo
            # imports -> bordas "imports" + tabela de aliases locais
            aliases: dict[str, tuple] = {}
            for imp in data["imports"]:
                if imp["target"]:
                    target_mod = imp["target"]
                    self.add_edge(
                        importer_mod_id,
                        target_mod,
                        "imports",
                        rel,
                        imp["lineno"],
                    )
                    remote = imp["remote"] or imp["local"]
                    aliases[imp["local"]] = (target_mod, remote)
            # chamadas -> bordas "calls" (quando o alvo pertence ao grafo)
            for caller_id, (kind, base, attr), call_line in data["calls"]:
                target_id = None
                if kind == "bare":
                    # 1) definicao no proprio modulo; 2) alias importado
                    cand = f"{rel}::{base}"
                    if self.has_symbol(cand):
                        target_id = cand
                    elif base in aliases:
                        tmod, remote = aliases[base]
                        cand2 = f"{tmod}::{remote}"
                        if self.has_symbol(cand2):
                            target_id = cand2
                else:  # attr: alias.base(...)
                    if base in aliases:
                        tmod, _remote = aliases[base]
                        cand = f"{tmod}::{attr}"
                        if self.has_symbol(cand):
                            target_id = cand
                if target_id:
                    self.add_edge(caller_id, target_id, "calls", rel, call_line)

    # -------- coletores de alto nivel ------------------------------------
    def scan_python(self) -> dict[str, dict]:
        py_files = sorted(set(_glob("bin/*.py")) | set(_glob("tests/*.py")))
        stem2mod = {Path(rel).stem: rel for rel in py_files}
        file_data: dict[str, dict] = {}
        for rel in py_files:
            src = _read(rel)
            tree = ast.parse(src, filename=rel)
            visitor = _PyVisitor(rel)
            visitor.visit(tree)
            for sym in visitor.symbols:
                self.add_node(
                    id=sym["id"],
                    type=sym["type"],
                    name=sym["name"],
                    file=sym["file"],
                    line=sym["line"],
                    attrs={"kind": sym["kind"]},
                )
                # estrutura: modulo contem simbolo
                self.add_edge(rel, sym["id"], "contains", sym["file"], sym["line"])
            file_data[rel] = {
                "calls": visitor.raw_calls,
                "strings": _strings_of(tree),
                "imports": _imports_of(tree, stem2mod),
            }
            # modulo como no (id = caminho relativo)
            self.add_node(
                id=rel,
                type="module",
                name=Path(rel).name,
                file=rel,
                line=1,
                attrs={"kind": "python"},
            )
        return file_data

    def scan_shell(self) -> None:
        shell_files = sorted(set(_glob("bin/*.zsh")) | set(_glob("bin/*.sh")))
        for rel in shell_files:
            interpreter = "zsh" if rel.endswith(".zsh") else "bash"
            src = _read(rel)
            self.add_node(
                id=rel,
                type="script",
                name=Path(rel).name,
                file=rel,
                line=1,
                attrs={"kind": "shell", "interpreter": interpreter},
            )
            for name in re.findall(r"(?m)^\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(\)\s*\{", src):
                fid = f"{rel}::{name}"
                self.add_node(
                    id=fid,
                    type="shell_function",
                    name=name,
                    file=rel,
                    line=_line_of(src, f"{name}()"),
                    attrs={},
                )
                self.add_edge(rel, fid, "contains", rel, _line_of(src, f"{name}()"))
            self.shell_strings.append((rel, src))

    def emit_configs(self) -> None:
        # ------- presets e modelos (providers.json + pricing.json) --------
        prov_raw = _read(CFG_PROVIDERS)
        providers = json.loads(prov_raw)
        model_info: dict[str, dict] = {}
        for key, preset in providers.items():
            ln = _line_of(prov_raw, f'"{key}"')
            self.add_node(
                id=f"provider:{key}",
                type="preset",
                name=key,
                file=CFG_PROVIDERS,
                line=ln,
                attrs={
                    "models": {r: preset.get(r, "") for r in ("pro", "flash", "deep")},
                    "currency": preset.get("currency", ""),
                },
            )
            for role in ("pro", "flash", "deep"):
                model = preset.get(role)
                if not model:
                    continue
                info = model_info.setdefault(model, {"providers": [], "pricing": False, "upstreams": []})
                if key not in info["providers"]:
                    info["providers"].append(key)
                self.add_edge(f"provider:{key}", f"model:{model}", "declares_model", CFG_PROVIDERS, ln, role=role)
        pricing_raw = _read(CFG_PRICING)
        pricing = json.loads(pricing_raw)
        for name, entry in pricing.get("models", {}).items():
            info = model_info.setdefault(name, {"providers": [], "pricing": False, "upstreams": []})
            info["pricing"] = True
            up = entry.get("upstream")
            if up and up not in info["upstreams"]:
                info["upstreams"].append(up)
        for name, info in model_info.items():
            in_prov = f'"{name}"' in prov_raw
            file = CFG_PROVIDERS if in_prov else CFG_PRICING
            raw = prov_raw if in_prov else pricing_raw
            ln = _line_of(raw, f'"{name}"')
            self.add_node(
                id=f"model:{name}",
                type="model",
                name=name,
                file=file,
                line=ln,
                attrs={
                    "providers": sorted(info["providers"]),
                    "pricing": info["pricing"],
                    "upstreams": sorted(info["upstreams"]),
                },
            )

        # ------- arquivos de configuracao consumidos ----------------------
        for rel, kind, raw, data in (
            (CFG_PROVIDERS, "providers", prov_raw, providers),
            (CFG_PRICING, "pricing", pricing_raw, pricing),
            (CFG_ENV_EXAMPLE, "env_template", _read(CFG_ENV_EXAMPLE), None),
        ):
            if data is None:
                data = json.loads(raw)
            self.add_node(
                id=rel,
                type="config_file",
                name=Path(rel).name,
                file=rel,
                line=1,
                attrs={"kind": kind, "keys": sorted(data.keys())},
            )

        # ------- cenarios e prompts (suite.json) --------------------------
        suite_raw = _read(SUITE_REL)
        suite = json.loads(suite_raw)
        for entry in suite:
            sid = entry["id"]
            ln = _line_of(suite_raw, f'"id": "{sid}"')
            if ln == 1 and f'"id": "{sid}"' not in suite_raw:
                ln = _line_of(suite_raw, f'"id":"{sid}"')
            self.add_node(
                id=f"scenario:{sid}",
                type="scenario",
                name=sid,
                file=SUITE_REL,
                line=ln,
                attrs={
                    "title": entry.get("title", ""),
                    "tier": entry.get("tier", ""),
                    "session": entry.get("session", ""),
                    "validator": entry.get("validator", ""),
                },
            )
            prompt_rel = entry.get("prompt")
            if prompt_rel:
                self.add_node(
                    id=prompt_rel,
                    type="prompt",
                    name=Path(prompt_rel).name,
                    file=prompt_rel,
                    line=1,
                    attrs={"scenario": sid},
                )
                self.add_edge(f"scenario:{sid}", prompt_rel, "has_prompt", SUITE_REL, ln)
            validator = VALIDATOR_TO_SYMBOL.get(entry.get("validator", ""))
            if validator:
                self.add_edge(f"scenario:{sid}", validator, "validated_by", SUITE_REL, ln, validator=entry["validator"])

    def emit_data_refs(self, file_data: dict[str, dict]) -> None:
        """Config-references e artefatos de dados citados em literais string."""
        configs_seen: dict[str, tuple] = {}
        arts_seen: dict[str, tuple] = {}
        sources = [(rel, d["strings"]) for rel, d in file_data.items()]
        sources += self.shell_strings
        for rel, strings in sources:
            for s in strings:
                for m in CONFIG_RE.findall(s):
                    if m not in configs_seen:
                        configs_seen[m] = (rel, 1)
                for m in ARTIFACT_RE.findall(s):
                    if m.startswith("config/") or "/prompts/" in m or m.endswith(".env"):
                        continue
                    if m.endswith(".json") and m.rsplit("/", 1)[-1] not in JSON_DATASET_WHITELIST:
                        continue
                    if m not in arts_seen:
                        arts_seen[m] = (rel, _first_line(rel, s))
        for cfg, (rel, ln) in configs_seen.items():
            if cfg in self.nodes:
                self.add_edge(rel, cfg, "loads_config", rel, ln, path=cfg)
        for art, (rel, ln) in arts_seen.items():
            aid = f"dataset:{art}"
            self.add_node(
                id=aid,
                type="dataset",
                name=art,
                file=rel,
                line=ln,
                attrs={},
            )
            self.add_edge(rel, aid, "references_dataset", rel, ln, literal=art)


def _first_line(rel: str, needle: str) -> int:
    """Primeira linha onde o literal aparece (heuristica p/ ancora do no)."""
    src = (REPO_ROOT / rel).read_text(encoding="utf-8")
    idx = src.find(needle)
    if idx < 0:
        return 1
    return src.count("\n", 0, idx) + 1


# ---------------------------------------------------------------------------
# Serializacao
# ---------------------------------------------------------------------------
def _serialize(graph: Graph) -> str:
    nodes = sorted(graph.nodes.values(), key=lambda n: (n["type"], n["id"]))
    seen: set[str] = set()
    for n in nodes:
        if n["id"] in seen:
            raise GraphError(f"id duplicado na saida: {n['id']}")
        seen.add(n["id"])
        if not isinstance(n["line"], int) or n["line"] < 1:
            raise GraphError(f"linha invalida em {n['id']}")
        if n["file"].startswith("/") or re.match(r"^[A-Za-z]:", n["file"]):
            raise GraphError(f"file absoluto em {n['id']}: {n['file']}")

    dedup: dict[tuple, dict] = {}
    for e in graph.edges:
        key = (e["type"], e["from"], e["to"], e["file"])
        cur = dedup.get(key)
        if cur is None or e["line"] < cur["line"]:
            dedup[key] = e
    edges = sorted(dedup.values(), key=lambda e: (e["type"], e["from"], e["to"], e["file"], e["line"]))

    payload = {"nodes": nodes, "edges": edges}
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def build() -> str:
    graph = Graph()
    file_data = graph.scan_python()
    graph.scan_shell()
    graph.emit_configs()
    graph.resolve_python_edges(file_data)
    graph.emit_data_refs(file_data)
    return _serialize(graph)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="caminho de saida do JSON (default: scripts/out/graph.json)")
    args = ap.parse_args(argv)

    try:
        text = build()
    except GraphError as exc:
        print(f"[graphrag] ERRO: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # fail-fast explícito (nenhum silncio)
        print(f"[graphrag] FALHA INESPERADA: {exc!r}", file=sys.stderr)
        return 1

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
