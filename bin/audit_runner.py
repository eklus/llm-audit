#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 BACKFOREND LTDA
"""Orquestrador resumivel e dinamico da auditoria de modelos LLM no Eklus.

- Zero dependencias externas (apenas Python 3 stdlib).
- Usa time.monotonic() para medir tempo de execucao (imune a clock drift do WSL2).
- Usa watermark de request_id em LiteLLM_SpendLogs para isolar spendlogs_delta.csv
  exclusivamente desta rodada.
- Checkpoint atomico em state.json permite retomar com --resume apos fechar o terminal.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from analyze_spendlogs import analyze_csv, filter_delta_rows, load_pricing, render_markdown


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def atomic_write_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def resolve_override_path(raw: str) -> str:
    if not raw:
        return ""
    p = Path(raw)
    if p.is_absolute():
        return str(p)
    return str((ROOT / p).resolve())


def build_shell_env(env_cfg: dict) -> Dict[str, str]:
    ws = env_cfg["workspace_dir"]
    env = os.environ.copy()
    env.update(
        {
            "AUDIT_WORKSPACE": ws,
            "AUDIT_ENV_FILE": str(Path(ws) / env_cfg.get("env_file_relpath", ".env")),
            "AUDIT_COMPOSE_FILE": str(Path(ws) / env_cfg.get("compose_file_relpath", "docker-compose.yml")),
            "AUDIT_COMPOSE_OVERRIDE": resolve_override_path(env_cfg.get("compose_override", "")),
            "AUDIT_COMPOSE_PROJECT": env_cfg.get("compose_project", ""),
            "AUDIT_APP_CONTAINER": env_cfg.get("app_container", "app-1"),
            "AUDIT_LITELLM_CONTAINER": env_cfg.get("litellm_container", "litellm-1"),
            "AUDIT_DB_CONTAINER": env_cfg.get("db_container", "db-1"),
            "AUDIT_TOKEN_MODELS_FILE": str(Path(ws) / env_cfg.get("token_models_relpath", ".claude/session-env/litellm-token.models")),
            "AUDIT_READY_TIMEOUT_S": str(env_cfg.get("ready_timeout_s", 45)),
        }
    )
    return env


def call_audit_env(env_cfg: dict, cmd: str, check: bool = True) -> subprocess.CompletedProcess:
    helper = SCRIPT_DIR / "audit_env.zsh"
    full = f'source "{helper}" && {cmd}'
    return subprocess.run(["zsh", "-c", full], env=build_shell_env(env_cfg), check=check)


def validate_c4(run_dir: Path, env_cfg: dict) -> Tuple[bool, str]:
    base = Path(env_cfg["workspace_dir"])
    sandbox_rel = env_cfg.get("sandbox_relpath", "audit_sandbox").strip("/")
    sandbox = base / sandbox_rel
    art = run_dir / "artifacts"
    art.mkdir(parents=True, exist_ok=True)
    if not sandbox.exists():
        return False, f"{sandbox_rel}/ nao existe"

    for fname in ("tariff_window.py", "test_tariff_window.py"):
        src = sandbox / fname
        if src.exists():
            shutil.copy2(src, art / f"C4_{fname}")

    if not (sandbox / "tariff_window.py").exists():
        return False, "tariff_window.py nao foi criado (possivel bloqueio no classificador Bash)"
    if not (sandbox / "test_tariff_window.py").exists():
        return False, "test_tariff_window.py nao foi criado"

    py_env = os.environ.copy()
    py_env["PYTHONPATH"] = str(base)
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(sandbox), "-p", "test_*.py", "-v"],
        env=py_env,
        capture_output=True,
        text=True,
    )
    out = (proc.stdout + "\n" + proc.stderr).strip()
    (art / "C4_tests.txt").write_text(out + "\n", encoding="utf-8")

    st = subprocess.run(["git", "-C", str(base), "status", "--short"], capture_output=True, text=True)
    (art / "C4_git_status.txt").write_text(st.stdout, encoding="utf-8")

    # Aceita exclusivamente entradas dentro de <sandbox_rel>/ (ex.: "?? audit_sandbox/" ou "?? \"audit_sandbox/a.py\"")
    sb_rx = re.compile(r'^..\s+"?' + re.escape(sandbox_rel) + r'(/|"|$)')
    dirty_existing = [ln for ln in st.stdout.splitlines() if ln.strip() and not sb_rx.match(ln)]
    if dirty_existing:
        return False, f"arquivos existentes alterados: {dirty_existing}"

    m = re.search(r"Ran (\d+) tests?", out)
    n_tests = m.group(1) if m else "?"
    if proc.returncode == 0:
        return True, f"unittest OK ({n_tests} testes)"
    return False, f"unittest FAIL ({n_tests} testes)"


def validate_c5_json(text: str) -> Tuple[bool, str]:
    raw = text.strip()
    if not raw:
        return False, "resposta vazia (pulada)"
    if "```" in raw:
        return False, "contem cercas markdown (```)"
    if "<think>" in raw.lower():
        return False, "contem tag <think>"
    if not (raw.startswith("[") and raw.endswith("]")):
        return False, "contem texto fora do array JSON"
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        return False, f"JSON invalido: {e}"
    if not isinstance(data, list) or len(data) != 5:
        return False, f"esperado array de 5 itens, recebido {len(data) if isinstance(data, list) else type(data).__name__}"
    req_keys = {"id", "severity", "component", "reason", "action"}
    valid_sev = {"critical", "high", "medium", "low", "info"}
    seen_ids = set()
    for i, item in enumerate(data, 1):
        if not isinstance(item, dict) or set(item.keys()) != req_keys:
            return False, f"item {i}: chaves divergentes ({sorted(item.keys()) if isinstance(item, dict) else type(item).__name__})"
        if isinstance(item["id"], bool) or not isinstance(item["id"], int) or item["id"] not in range(1, 6) or item["id"] in seen_ids:
            return False, f"item {i}: id invalido ou duplicado ({item['id']})"
        seen_ids.add(item["id"])
        if item["severity"] not in valid_sev:
            return False, f"item {i}: severity invalida ({item['severity']})"
    return True, "JSON estrito 5/5 valido"


def validate_c6_adrs(text: str) -> Tuple[bool, str]:
    if not text.strip():
        return False, "resposta vazia (pulada)"
    required = ("ADR-001", "ADR-002", "ADR-003", "README")
    missing = [r for r in required if r not in text]
    if missing:
        return False, f"ADRs ausentes: {missing}"
    quotes = re.findall(r'"([^"]{10,})"', text)
    too_long = [q for q in quotes if len(q.split()) > 20]
    if too_long:
        return False, f"{len(too_long)} citacao(oes) com >20 palavras"
    has_pipe_table = "|" in text and "---" in text
    fmt_note = "tabela" if has_pipe_table else "blocos"
    return True, f"4 ADRs presentes, {len(quotes)} citacoes <=20 palavras ({fmt_note})"


def scan_secrets(run_dir: Path, extra_values: Optional[List[str]] = None) -> List[str]:
    patterns = [
        re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
        re.compile(r"github_pat_[A-Za-z0-9_]+"),
        re.compile(r"AI_PROVIDER_[0-9]+_TOKEN=\S+"),
        re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}"),
    ]
    literals = [v for v in (extra_values or []) if v and len(v) >= 12]
    hits = []
    for p in sorted(run_dir.rglob("*")):
        if not p.is_file() or p.suffix in {".png", ".gz", ".zip"} or p.name == "secret_scan.txt":
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        if any(rx.search(txt) for rx in patterns) or any(lit in txt for lit in literals):
            hits.append(str(p.relative_to(run_dir)))
    return hits


def summarize_litellm_log(log_path: Path) -> Dict[str, int]:
    if not log_path.exists():
        return {}
    txt = log_path.read_text(encoding="utf-8", errors="ignore")
    checks = {
        "http_error_4xx": r"\bHTTP [4]\d\d\b",
        "http_error_5xx": r"\bHTTP [5]\d\d\b",
    }
    return {k: len(re.findall(pat, txt)) for k, pat in checks.items()}


def read_response_input() -> str:
    print("Cole a resposta crua (ou digite @/caminho/arquivo.txt) e termine com Ctrl+D em linha nova:")
    raw = sys.stdin.read()
    stripped = raw.strip()
    if stripped.startswith("@") and "\n" not in stripped:
        target = Path(stripped[1:].strip()).expanduser()
        if target.exists():
            return target.read_text(encoding="utf-8", errors="replace")
        print(f"[AVISO] Arquivo nao encontrado ({target}); salvando texto literal.")
    return raw


def _format_balance_delta(meta: dict) -> str:
    delta = None
    if meta.get("balance_delta") is not None:
        delta = float(meta["balance_delta"])
    elif meta.get("balance_start") is not None and meta.get("balance_end") is not None:
        delta = float(meta["balance_start"]) - float(meta["balance_end"])
    if delta is None:
        return "não informado"
    return f"{delta:.2f}"


def write_report(run_dir: Path, meta: dict, results_file: Path, analysis: Optional[dict], alert_counts: dict, secret_hits: List[str]) -> None:
    lines = [
        f"# Auditoria Eklus — {meta['label']}",
        "",
        f"- **Criado (UTC):** {meta['created_utc']}",
        f"- **Provider preset:** `{meta['provider']}`",
        f"- **Modelos:** PRO=`{meta['pro']}` | FLASH=`{meta['flash']}` | DEEP=`{meta['deep'] or '-'}`",
        f"- **Saldo (variação, {meta['currency']}):** {_format_balance_delta(meta)}",
        "",
        "## Resultados por cenário",
        "",
        "| Cenário | Tier | Modelo | Duração (monotônica) | Veredito | Detalhe | Nota |",
        "|---|---|---|---:|---|---|---|",
    ]
    if results_file.exists():
        for ln in results_file.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            r = json.loads(ln)
            lines.append(
                f"| {r['id']} | {r['tier']} | `{r['model_main']}` | {r['wall_monotonic_s']}s | **{r['verdict']}** | {r['validator_detail']} | {r['note']} |"
            )

    if analysis:
        bal_note = None
        if meta.get("balance_start") is not None and meta.get("balance_end") is not None:
            delta = float(meta["balance_start"]) - float(meta["balance_end"])
            logged = analysis["totals"]["logged_usd"]
            if meta["currency"].upper() == "BRL" and logged > 0:
                bal_note = f"R$ {delta:.2f} debitado vs ${logged:.6f} logado (câmbio implícito R$ {delta/logged:.2f}/USD)"
            elif logged > 0:
                diff_pct = 100.0 * (delta - logged) / logged
                bal_note = f"{meta['currency'].upper()} {delta:.2f} debitado vs ${logged:.6f} logado ({diff_pct:+.1f}%)"
        lines += ["", render_markdown(analysis, bal_note).strip()]

    if alert_counts:
        lines += [
            "",
            "### Alertas encontrados em `litellm.log`",
            "",
            "| Padrão | Ocorrências |",
            "|---|---:|",
        ]
        for k, v in alert_counts.items():
            lines.append(f"| `{k}` | {v} |")

    lines += [
        "",
        "### Verificação de segredos",
        "",
        "- OK: nenhum padrão de segredo encontrado." if not secret_hits else f"- **ALERTA:** possíveis segredos em `{', '.join(secret_hits)}`.",
    ]
    (run_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_balance(raw: str) -> float:
    s = re.sub(r"(?i)(r\$|us\$|\$|brl|usd|\s+)", "", raw.strip())
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    return float(s)

def main() -> None:
    env_cfg = load_json(ROOT / "config/env.json")
    providers = load_json(ROOT / "config/providers.json")
    pricing_path = ROOT / "config/pricing.json"
    pricing = load_pricing(pricing_path)

    ap = argparse.ArgumentParser(description="Eklus LLM Audit Runner (resumivel e dinamico)")
    ap.add_argument("--list-providers", action="store_true", help="Lista presets de config/providers.json")
    ap.add_argument("--list-scenarios", action="store_true", help="Lista cenarios de scenarios/suite.json")
    ap.add_argument("--suite", default=None, help="Arquivo de suíte (default: scenarios/suite.json)")
    ap.add_argument("--dry-run", action="store_true", help="Valida configs/prompts sem chamar Docker nem alterar .env")
    ap.add_argument("--provider", help="Chave em config/providers.json (ex.: maritaca, deepseek)")
    ap.add_argument("--pro", help="Override do modelo PRO")
    ap.add_argument("--flash", help="Override do modelo FLASH")
    ap.add_argument("--deep", default="", help="Override do modelo DEEP_CONTEXT")
    ap.add_argument("--label", help="Rotulo da rodada (ex.: maritaca-peak)")
    ap.add_argument("--currency", default=None, help="BRL ou USD")
    ap.add_argument("--balance-start", type=float, default=None, help="Saldo inicial no painel do provedor")
    ap.add_argument("--only", help="Executa apenas IDs separados por virgula (ex.: C4 ou C4,C5)")
    ap.add_argument("--resume", help="Caminho de uma pasta em runs/ para retomar")
    ap.add_argument("--no-switch-models", action="store_true", help="Nao chama audit_set_models (usa modelo ja ativo)")
    ap.add_argument("--skip-db", action="store_true", help="Nao captura nem exporta LiteLLM_SpendLogs")
    ap.add_argument("--skip-docker-logs", action="store_true", help="Nao salva docker logs do LiteLLM")
    ap.add_argument("--full-db-export", action="store_true", help="Exporta toda a tabela SpendLogs antes do filtro por request_id")
    ap.add_argument("--keep-sandbox", action="store_true", help="Nao remove audit_sandbox ao final")
    args = ap.parse_args()

    suite_path = Path(args.suite) if args.suite else ROOT / "scenarios" / "suite.json"
    if not suite_path.exists():
        sys.exit(f"Suite nao encontrada: {suite_path}")
    suite = load_json(suite_path)

    if args.list_providers:
        for k, v in providers.items():
            print(f"{k:12s} | PRO={v.get('pro')} | FLASH={v.get('flash')} | {v.get('currency')} | {v.get('note', '')}")
        return

    if args.list_scenarios:
        for s in suite:
            print(f"{s['id']:4s} | tier={s['tier']:5s} | session={s['session']:5s} | validator={s['validator']:8s} | {s['title']}")
        return

    if args.dry_run:
        missing_prompts = [s["prompt"] for s in suite if not (ROOT / s["prompt"]).exists()]
        if missing_prompts:
            sys.exit(f"Prompts ausentes: {missing_prompts}")
        preset = providers.get(args.provider or "", {})
        pro = args.pro or preset.get("pro", "<nao definido>")
        flash = args.flash or preset.get("flash", "<nao definido>")
        override = resolve_override_path(env_cfg.get("compose_override", ""))
        print("[DRY-RUN OK]")
        print(f"  ROOT: {ROOT}")
        print(f"  Workspace: {env_cfg['workspace_dir']} (existe={Path(env_cfg['workspace_dir']).exists()})")
        print(f"  Compose override: {override or '(nenhum)'} (existe={Path(override).exists() if override else 'n/a'})")
        print(f"  Modelos resolvidos: PRO={pro} | FLASH={flash}")
        print(f"  Cenarios validados: {len(suite)} ({', '.join(s['id'] for s in suite)})")
        print(f"  Tarifas carregadas: {len(pricing)} modelos")
        return

    if args.resume:
        run_dir = Path(args.resume).resolve()
        meta = load_json(run_dir / "run_meta.json")
        state = load_json(run_dir / "state.json")
    else:
        preset = providers.get(args.provider or "", {})
        if args.provider and not preset:
            sys.exit(f"Provider '{args.provider}' nao encontrado em config/providers.json. Use --list-providers.")
        pro = args.pro or preset.get("pro")
        flash = args.flash or preset.get("flash")
        if not pro or not flash:
            sys.exit("Informe --provider valido ou --pro e --flash.")
        deep = args.deep or preset.get("deep", "")
        currency = args.currency or preset.get("currency", "USD")
        label = args.label or f"{args.provider or 'custom'}-{pro}"
        slug = re.sub(r"[^A-Za-z0-9._-]+", "-", label).strip("-")
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
        run_dir = ROOT / "runs" / f"{stamp}_{slug}"
        (run_dir / "responses").mkdir(parents=True, exist_ok=True)
        (run_dir / "artifacts").mkdir(parents=True, exist_ok=True)

        manifest_data = {}
        manifest_path = run_dir / "run_manifest.txt"
        try:
            call_audit_env(env_cfg, f'audit_capture_manifest "{manifest_path}"')
            for ln in manifest_path.read_text(encoding="utf-8").splitlines():
                if "=" in ln:
                    k, v = ln.split("=", 1)
                    manifest_data[k.strip()] = v.strip()
            manifest_data = {k: v for k, v in manifest_data.items() if k in {"data_utc", "target_branch", "target_sha", "compose_override"}}
        except subprocess.CalledProcessError:
            print("[AVISO] Nao foi possivel capturar manifesto completo do Docker/Git.")

        meta = {
            "label": label,
            "provider": args.provider or "custom",
            "pro": pro,
            "flash": flash,
            "deep": deep,
            "currency": currency,
            "balance_start": None,
            "balance_end": None,
            "balance_delta": None,
            "created_utc": utc_now(),
            **manifest_data,
        }
        state = {"completed": [], "active_tier": None, "watermark_captured": False}
        atomic_write_json(run_dir / "run_meta.json", meta)
        atomic_write_json(run_dir / "state.json", state)

    results_file = run_dir / "results.jsonl"
    baseline_ids_file = run_dir / "baseline_request_ids.txt"
    print(f"\n=== RUN DIR: {run_dir} ===")

    # Captura watermark de request_id ANTES do primeiro cenario (imune a clock drift)
    if not args.skip_db and not state.get("watermark_captured"):
        try:
            call_audit_env(env_cfg, f'audit_export_db_ids "{baseline_ids_file}"')
            n_ids = len([ln for ln in baseline_ids_file.read_text(encoding="utf-8").splitlines() if ln.strip()])
            print(f"[WATERMARK] {n_ids} request_id(s) anteriores registrados em baseline_request_ids.txt")
            state["watermark_captured"] = True
            atomic_write_json(run_dir / "state.json", state)
        except subprocess.CalledProcessError:
            print("[AVISO] Falha ao capturar watermark do Postgres; seguindo sem filtro de IDs.")

    selected = {x.strip() for x in args.only.split(",")} if args.only else None

    try:
        for step in suite:
            sid = step["id"]
            if selected and sid not in selected:
                continue
            if sid in state["completed"]:
                print(f"[SKIP] {sid} ja concluido.")
                continue

            tier = step["tier"]
            if not args.no_switch_models and state.get("active_tier") != tier:
                if tier == "pro":
                    print(f"\n[MODELOS] Configurando PRO={meta['pro']} | FLASH={meta['flash']} | DEEP={meta['deep'] or '-'}")
                    call_audit_env(env_cfg, f'audit_set_models "{meta["pro"]}" "{meta["flash"]}" "{meta["deep"]}"')
                else:
                    print(f"\n[MODELOS] Configurando FLASH forcado: PRO={meta['flash']} | FLASH={meta['flash']}")
                    call_audit_env(env_cfg, f'audit_set_models "{meta["flash"]}" "{meta["flash"]}" ""')
                state["active_tier"] = tier
                atomic_write_json(run_dir / "state.json", state)

            print(f"\n{'='*70}")
            print(f"CENARIO {sid} ({tier.upper()}) — {step['title']}")
            if step["session"] == "new":
                print(f"Sessao: NOVA -> {env_cfg['claude_launch_hint']}")
            else:
                print("Sessao: REUTILIZE A MESMA JANELA (cache quente).")
            if step.get("notes"):
                print(f"Dica: {step['notes']}")
            print(f"{'='*70}\n")

            prompt_text = (ROOT / step["prompt"]).read_text(encoding="utf-8").strip()
            print(prompt_text)
            print(f"\n{'-'*70}")
            input("Pressione ENTER ao enviar o prompt (inicia cronometro monotonico)...")
            t0_mono = time.monotonic()
            t0_utc = utc_now()

            input("Pressione ENTER quando o agente finalizar completamente...")
            elapsed_s = round(time.monotonic() - t0_mono, 2)
            t1_utc = utc_now()

            resp_text = read_response_input()
            (run_dir / "responses" / f"{sid}.txt").write_text(resp_text, encoding="utf-8")

            verdict, detail = "PASS", "manual"
            if step["validator"] == "c4_tdd":
                ok, detail = validate_c4(run_dir, env_cfg)
                verdict = "PASS" if ok else "FAIL"
            elif step["validator"] == "c5_json" and resp_text.strip():
                ok, detail = validate_c5_json(resp_text)
                verdict = "PASS" if ok else "FAIL"
            elif step["validator"] == "c6_adrs" and resp_text.strip():
                ok, detail = validate_c6_adrs(resp_text)
                verdict = "PASS" if ok else "FAIL"

            manual = input(f"Veredito [{verdict} | {detail}] — ENTER aceita ou digite PASS/FAIL: ").strip().upper()
            if manual in {"PASS", "FAIL"}:
                verdict = manual
            note = input("Nota curta (opcional): ").strip()

            rec = {
                "id": sid,
                "tier": tier,
                "model_main": meta["pro"] if tier == "pro" else meta["flash"],
                "start_utc": t0_utc,
                "end_utc": t1_utc,
                "wall_monotonic_s": elapsed_s,
                "verdict": verdict,
                "validator_detail": detail,
                "note": note,
            }
            with results_file.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

            state["completed"].append(sid)
            atomic_write_json(run_dir / "state.json", state)
            print(f"[SALVO] {sid} | {verdict} | {elapsed_s}s | {detail}")
    except KeyboardInterrupt:
        print(f"\n[INTERROMPIDO] Estado salvo. Para retomar depois:\n  python3 {SCRIPT_DIR / 'audit_runner.py'} --resume \"{run_dir}\"")
        sys.exit(130)

    while True:
        bal_end = input(f"\nSaldo final ({meta['currency']}) [ENTER para pular]: ").strip()
        if not bal_end:
            break
        try:
            end_val = parse_balance(bal_end)
            if args.balance_start is not None:
                meta["balance_delta"] = round(float(args.balance_start) - end_val, 2)
            atomic_write_json(run_dir / "run_meta.json", meta)
            break
        except ValueError:
            print(f"[AVISO] Saldo invalido ({bal_end!r}). Exemplos: 12.34, 12,34, R$ 12,34")

    alert_counts: Dict[str, int] = {}
    if not args.skip_docker_logs:
        log_path = run_dir / "litellm.log"
        since = env_cfg.get("litellm_log_since", "180m")
        with log_path.open("w", encoding="utf-8") as fh:
            subprocess.run(
                ["docker", "logs", f"--since={since}", env_cfg.get("litellm_container", "litellm-1")],
                stdout=fh,
                stderr=subprocess.STDOUT,
                check=False,
            )
        alert_counts = summarize_litellm_log(log_path)
        (run_dir / "litellm_alerts_summary.json").write_text(json.dumps(alert_counts, indent=2) + "\n", encoding="utf-8")

    analysis = None
    if not args.skip_db:
        full_csv = run_dir / "spendlogs_full.csv"
        delta_csv = run_dir / "spendlogs_delta.csv"
        lookback = 0 if args.full_db_export else int(env_cfg.get("db_lookback_hours", 24))
        try:
            call_audit_env(env_cfg, f'audit_export_db_recent "{full_csv}" {lookback}')
            if baseline_ids_file.exists():
                before = baseline_ids_file.read_text(encoding="utf-8").splitlines()
                n_new = filter_delta_rows(before, full_csv, delta_csv)
                print(f"[SPENDLOGS] {n_new} linha(s) nova(s) isoladas em spendlogs_delta.csv")
            else:
                shutil.copy2(full_csv, delta_csv)
            analysis = analyze_csv(delta_csv, pricing_map=pricing)
            (run_dir / "spendlogs_analysis.json").write_text(
                json.dumps(analysis, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
        except subprocess.CalledProcessError:
            print("[AVISO] Falha ao exportar Postgres; relatorio sera gerado sem metricas de SpendLogs.")

    if not args.keep_sandbox:
        sandbox = Path(env_cfg["workspace_dir"]) / env_cfg.get("sandbox_relpath", "audit_sandbox")
        if sandbox.exists():
            shutil.rmtree(sandbox)
            print(f"[CLEAN] {sandbox} removido.")

    extra_secrets = [os.environ.get("LITELLM_MASTER_KEY", "")]
    secret_hits = scan_secrets(run_dir, extra_secrets)
    (run_dir / "secret_scan.txt").write_text(
        "OK\n" if not secret_hits else "\n".join(secret_hits) + "\n", encoding="utf-8"
    )
    if secret_hits:
        print(f"[ALERTA SEGURANCA] Possiveis segredos detectados em: {secret_hits}")

    write_report(run_dir, meta, results_file, analysis, alert_counts, secret_hits)
    print(f"\n[CONCLUIDO] Relatorio: {run_dir / 'report.md'}")


if __name__ == "__main__":
    main()
