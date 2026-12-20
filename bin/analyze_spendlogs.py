#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 BACKFOREND LTDA
"""Analisador quantitativo de exports do LiteLLM_SpendLogs (100% Python stdlib).

Principios aplicados:
- Prompt caching real vem de usage_object (prompt_tokens_details.cached_tokens ou
  cache_read_input_tokens), NUNCA da coluna cache_hit (que mede cache de resposta).
- Saltos de relogio (ex.: WSL2) sao detectados (dur_s < 0 ou dur_s > 200s) e
  excluidos das estatisticas de latencia/TTFT, sem descartar custo nem tokens.
- Chamadas nao-streaming do classificador de Bash (50k-60k prompt, cached=0,
  ttft ~= dur_s) sao separadas do TTFT de streaming.
"""
import argparse
import csv
import json
import math
import statistics
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple


def parse_ts(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    s = str(val).strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    if "." in s:
        head, tail = s.split(".", 1)
        tz = ""
        for sep in ("+", "-"):
            idx = tail.find(sep)
            if idx != -1:
                tz = tail[idx:]
                tail = tail[:idx]
                break
        tail = tail.ljust(6, "0")[:6]
        s = f"{head}.{tail}{tz}"
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def percentile(values: List[float], p: float) -> Optional[float]:
    if not values:
        return None
    sv = sorted(values)
    if len(sv) == 1:
        return sv[0]
    k = (len(sv) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sv[int(k)]
    return sv[f] + (sv[c] - sv[f]) * (k - f)


def parse_usage(raw: Optional[str]) -> Tuple[int, int]:
    if not raw:
        return 0, 0
    try:
        uo = json.loads(raw) if isinstance(raw, str) else raw
    except (json.JSONDecodeError, TypeError):
        return 0, 0
    if not isinstance(uo, dict):
        return 0, 0
    ptd = uo.get("prompt_tokens_details") or {}
    ctd = uo.get("completion_tokens_details") or {}
    cached = ptd.get("cached_tokens")
    if cached is None:
        cached = uo.get("cache_read_input_tokens")
    reason = ctd.get("reasoning_tokens")
    return int(cached or 0), int(reason or 0)


def filter_delta_rows(before_ids: Iterable[str], csv_in: Path, csv_out: Path) -> int:
    seen = {x.strip() for x in before_ids if x.strip()}
    count = 0
    with csv_in.open(encoding="utf-8", newline="") as fin:
        reader = csv.DictReader(fin)
        fieldnames = reader.fieldnames or []
        with csv_out.open("w", encoding="utf-8", newline="") as fout:
            writer = csv.DictWriter(fout, fieldnames=fieldnames)
            writer.writeheader()
            for row in reader:
                rid = (row.get("request_id") or "").strip()
                if rid and rid in seen:
                    continue
                writer.writerow(row)
                count += 1
    return count


def load_pricing(path: Optional[Path]) -> Dict[str, dict]:
    if not path or not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and isinstance(data.get("models"), dict):
        return data["models"]
    return data if isinstance(data, dict) else {}


def analyze_csv(
    csv_path: Path,
    pricing_map: Optional[Dict[str, dict]] = None,
    model_substring: Optional[str] = None,
    clock_jump_max_s: float = 200.0,
) -> dict:
    pricing_map = pricing_map or {}
    with csv_path.open(encoding="utf-8", newline="") as fh:
        rows_raw = list(csv.DictReader(fh))

    parsed: List[dict] = []
    pre_routing_failures = 0
    for r in rows_raw:
        mg = (r.get("model_group") or "").strip()
        status = (r.get("status") or "").strip().lower()
        if model_substring and mg and model_substring.lower() not in mg.lower():
            continue
        if model_substring and not mg:
            continue

        if status != "success" and not mg:
            pre_routing_failures += 1
            continue

        st = parse_ts(r.get("startTime"))
        en = parse_ts(r.get("endTime"))
        cs = parse_ts(r.get("completionStartTime"))
        dur_s = (en - st).total_seconds() if (st and en) else None
        ttft_s = (cs - st).total_seconds() if (st and cs and cs >= st) else None
        req_dur_ms_raw = r.get("request_duration_ms")
        req_dur_s = (float(req_dur_ms_raw) / 1000.0) if req_dur_ms_raw not in (None, "") else None

        p_tok = int(float(r.get("prompt_tokens") or 0))
        c_tok = int(float(r.get("completion_tokens") or 0))
        spend = float(r.get("spend") or 0.0)
        cached_tok, reason_tok = parse_usage(r.get("usage_object"))

        is_clock_jump = False
        if dur_s is not None and (dur_s < 0 or dur_s > clock_jump_max_s):
            is_clock_jump = True

        # Classificador de Bash (chamada nao-streaming ~50k-60k prompt, cached=0)
        is_classifier_succ = (
            status == "success"
            and 50000 <= p_tok <= 60000
            and cached_tok == 0
            and dur_s is not None
            and ttft_s is not None
            and abs(dur_s - ttft_s) < 0.05
        )
        is_classifier_fail = (status != "success" and 50000 <= p_tok <= 65000)

        exp_spend = None
        if status == "success" and mg in pricing_map:
            pm = pricing_map[mg]
            p_in = float(pm["input_cost_per_token"])
            p_out = float(pm["output_cost_per_token"])
            p_cache = float(pm.get("cache_read_input_token_cost", 0.0))
            exp_spend = (p_tok - cached_tok) * p_in + cached_tok * p_cache + c_tok * p_out

        parsed.append(
            {
                "request_id": (r.get("request_id") or "").strip(),
                "startTime": (r.get("startTime") or "").strip(),
                "model_group": mg,
                "provider": (r.get("custom_llm_provider") or "").strip(),
                "status": status,
                "prompt_tokens": p_tok,
                "completion_tokens": c_tok,
                "cached_tokens": cached_tok,
                "reasoning_tokens": reason_tok,
                "visible_out_tokens": max(0, c_tok - reason_tok),
                "spend": spend,
                "expected_spend": exp_spend,
                "dur_s": dur_s,
                "ttft_s": ttft_s,
                "req_dur_s": req_dur_s,
                "is_clock_jump": is_clock_jump,
                "is_classifier_succ": is_classifier_succ,
                "is_classifier_fail": is_classifier_fail,
            }
        )

    models = sorted({p["model_group"] for p in parsed if p["model_group"]})
    per_model: Dict[str, dict] = {}
    totals = {
        "succ_calls": 0,
        "fail_calls": 0,
        "pre_routing_failures": pre_routing_failures,
        "prompt_tokens": 0,
        "cached_tokens": 0,
        "completion_tokens": 0,
        "reasoning_tokens": 0,
        "visible_out_tokens": 0,
        "logged_usd": 0.0,
        "clock_jump_rows": 0,
    }

    for m in models:
        all_m = [p for p in parsed if p["model_group"] == m]
        succ = [p for p in all_m if p["status"] == "success"]
        fail = [p for p in all_m if p["status"] != "success"]
        clean = [p for p in succ if not p["is_clock_jump"] and p["dur_s"] is not None]
        stream = [p for p in clean if not p["is_classifier_succ"] and p["ttft_s"] is not None]
        warm = [p for p in succ if not p["is_classifier_succ"] and p["cached_tokens"] > 0]

        tot_in = sum(p["prompt_tokens"] for p in succ)
        tot_cached = sum(p["cached_tokens"] for p in succ)
        tot_out = sum(p["completion_tokens"] for p in succ)
        tot_reason = sum(p["reasoning_tokens"] for p in succ)
        tot_vis = sum(p["visible_out_tokens"] for p in succ)
        tot_spend = sum(p["spend"] for p in succ)
        clock_jumps = sum(1 for p in succ if p["is_clock_jump"])

        expected_vals = [p["expected_spend"] for p in succ if p["expected_spend"] is not None]
        exp_total = sum(expected_vals) if len(expected_vals) == len(succ) and succ else None
        max_row_diff = (
            max(abs(p["spend"] - p["expected_spend"]) for p in succ if p["expected_spend"] is not None)
            if exp_total is not None
            else None
        )

        no_cache_usd = None
        cache_savings_usd = None
        cache_savings_pct = None
        if m in pricing_map and succ:
            pm = pricing_map[m]
            no_cache_usd = tot_in * float(pm["input_cost_per_token"]) + tot_out * float(pm["output_cost_per_token"])
            cache_savings_usd = no_cache_usd - tot_spend
            cache_savings_pct = (100.0 * cache_savings_usd / no_cache_usd) if no_cache_usd > 0 else 0.0

        warm_in = sum(p["prompt_tokens"] for p in warm)
        warm_cached = sum(p["cached_tokens"] for p in warm)
        warm_ge90 = sum(1 for p in warm if p["prompt_tokens"] > 0 and (p["cached_tokens"] / p["prompt_tokens"]) >= 0.90)

        ttft_vals = [p["ttft_s"] for p in stream]
        dur_vals = [p["dur_s"] for p in stream]
        clean_dur_sum = sum(p["dur_s"] for p in clean if p["dur_s"] is not None)
        clean_out_sum = sum(p["completion_tokens"] for p in clean)

        per_model[m] = {
            "succ_calls": len(succ),
            "fail_calls": len(fail),
            "fail_rate_pct": round(100.0 * len(fail) / len(all_m), 1) if all_m else 0.0,
            "classifier_succ": sum(1 for p in succ if p["is_classifier_succ"]),
            "classifier_fail": sum(1 for p in fail if p["is_classifier_fail"]),
            "prompt_tokens": tot_in,
            "cached_tokens": tot_cached,
            "cache_hit_tok_pct": round(100.0 * tot_cached / tot_in, 1) if tot_in else 0.0,
            "warm_calls_n": len(warm),
            "warm_calls_ge90": warm_ge90,
            "warm_cache_hit_pct": round(100.0 * warm_cached / warm_in, 1) if warm_in else 0.0,
            "completion_tokens": tot_out,
            "reasoning_tokens": tot_reason,
            "reasoning_pct": round(100.0 * tot_reason / tot_out, 1) if tot_out else 0.0,
            "visible_out_tokens": tot_vis,
            "logged_usd": round(tot_spend, 6),
            "expected_usd": round(exp_total, 6) if exp_total is not None else None,
            "max_row_diff_usd": round(max_row_diff, 10) if max_row_diff is not None else None,
            "cache_savings_usd": round(cache_savings_usd, 6) if cache_savings_usd is not None else None,
            "cache_savings_pct": round(cache_savings_pct, 1) if cache_savings_pct is not None else None,
            "usd_per_1m_total": round(1e6 * tot_spend / (tot_in + tot_out), 4) if (tot_in + tot_out) else 0.0,
            "usd_per_1m_visible_out": round(1e6 * tot_spend / tot_vis, 2) if tot_vis else None,
            "stream_n": len(stream),
            "ttft_med_s": round(statistics.median(ttft_vals), 2) if ttft_vals else None,
            "ttft_mean_s": round(statistics.mean(ttft_vals), 2) if ttft_vals else None,
            "ttft_p90_s": round(percentile(ttft_vals, 90), 2) if ttft_vals else None,
            "dur_med_s": round(statistics.median(dur_vals), 2) if dur_vals else None,
            "dur_mean_s": round(statistics.mean(dur_vals), 2) if dur_vals else None,
            "dur_p90_s": round(percentile(dur_vals, 90), 2) if dur_vals else None,
            "eff_out_tps": round(clean_out_sum / clean_dur_sum, 1) if clean_dur_sum > 0 else None,
            "clock_jump_rows": clock_jumps,
        }

        totals["succ_calls"] += len(succ)
        totals["fail_calls"] += len(fail)
        totals["prompt_tokens"] += tot_in
        totals["cached_tokens"] += tot_cached
        totals["completion_tokens"] += tot_out
        totals["reasoning_tokens"] += tot_reason
        totals["visible_out_tokens"] += tot_vis
        totals["logged_usd"] += tot_spend
        totals["clock_jump_rows"] += clock_jumps

    totals["logged_usd"] = round(totals["logged_usd"], 6)
    totals["cache_hit_tok_pct"] = (
        round(100.0 * totals["cached_tokens"] / totals["prompt_tokens"], 1) if totals["prompt_tokens"] else 0.0
    )
    totals["reasoning_pct"] = (
        round(100.0 * totals["reasoning_tokens"] / totals["completion_tokens"], 1) if totals["completion_tokens"] else 0.0
    )
    tot_all_tok = totals["prompt_tokens"] + totals["completion_tokens"]
    totals["usd_per_1m_total"] = round(1e6 * totals["logged_usd"] / tot_all_tok, 4) if tot_all_tok else 0.0
    totals["usd_per_1m_visible_out"] = (
        round(1e6 * totals["logged_usd"] / totals["visible_out_tokens"], 2) if totals["visible_out_tokens"] else None
    )

    clock_jumps_detail = [
        {"request_id": p["request_id"], "startTime": p["startTime"], "model_group": p["model_group"], "dur_s": round(p["dur_s"], 2)}
        for p in parsed
        if p["is_clock_jump"] and p["dur_s"] is not None
    ]

    return {
        "source_csv": str(csv_path),
        "rows_in_csv": len(rows_raw),
        "rows_matched": len(parsed) + pre_routing_failures,
        "totals": totals,
        "models": per_model,
        "clock_jumps": clock_jumps_detail,
    }


def render_markdown(report: dict, balance_note: Optional[str] = None) -> str:
    t = report["totals"]
    lines = [
        "### Resumo quantitativo (SpendLogs via `usage_object`)",
        "",
        f"- **Chamadas OK / Falhas roteadas:** {t['succ_calls']} / {t['fail_calls']} (falhas pré-roteamento: {t['pre_routing_failures']})",
        f"- **Prompt tokens:** {t['prompt_tokens']:,} | **Cached:** {t['cached_tokens']:,} (**{t['cache_hit_tok_pct']}%**)",
        f"- **Output tokens:** {t['completion_tokens']:,} | **Reasoning:** {t['reasoning_tokens']:,} (**{t['reasoning_pct']}%**)",
        f"- **Custo logado (USD config):** **${t['logged_usd']:.6f}** | **$/1M totais:** ${t['usd_per_1m_total']:.4f} | **$/1M visíveis:** ${t['usd_per_1m_visible_out'] or 0:.2f}",
    ]
    if balance_note:
        lines.append(f"- **Reconciliação de painel:** {balance_note}")
    if t["clock_jump_rows"]:
        lines.append(f"- **Alerta clock drift:** {t['clock_jump_rows']} linha(s) com `dur_s < 0` ou `> 200s` (excluídas de TTFT/duração).")
    lines += [
        "",
        "| Modelo | OK / Falha | Cache total | Cache quente | Output (Reason %) | TTFT med / P90 | Dur med | Logged USD | $/1M visível |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m, d in report["models"].items():
        ttft_str = f"{d['ttft_med_s']}s / {d['ttft_p90_s']}s" if d["ttft_med_s"] is not None else "-"
        dur_str = f"{d['dur_med_s']}s" if d["dur_med_s"] is not None else "-"
        warm_str = f"{d['warm_cache_hit_pct']}% ({d['warm_calls_ge90']}/{d['warm_calls_n']} ≥90%)" if d["warm_calls_n"] else "-"
        vis_cost = f"${d['usd_per_1m_visible_out']:.2f}" if d["usd_per_1m_visible_out"] is not None else "-"
        lines.append(
            f"| `{m}` | {d['succ_calls']} / {d['fail_calls']} ({d['fail_rate_pct']}%) | {d['cache_hit_tok_pct']}% | {warm_str} | {d['completion_tokens']:,} ({d['reasoning_pct']}%) | {ttft_str} | {dur_str} | ${d['logged_usd']:.6f} | {vis_cost} |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description="Analisa CSV exportado de LiteLLM_SpendLogs")
    ap.add_argument("csv_path", help="Caminho para spendlogs_raw.csv ou spendlogs_delta.csv")
    ap.add_argument("--pricing", default=None, help="Caminho para config/pricing.json")
    ap.add_argument("--model-filter", default=None, help="Substring para filtrar model_group (ex.: sabia ou deepseek)")
    ap.add_argument("--balance-start", type=float, default=None)
    ap.add_argument("--balance-end", type=float, default=None)
    ap.add_argument("--currency", default="USD")
    ap.add_argument("--output-json", default=None)
    ap.add_argument("--output-md", default=None)
    args = ap.parse_args()

    pricing = load_pricing(Path(args.pricing)) if args.pricing else {}
    report = analyze_csv(Path(args.csv_path), pricing_map=pricing, model_substring=args.model_filter)

    bal_note = None
    if args.balance_start is not None and args.balance_end is not None:
        delta = args.balance_start - args.balance_end
        logged = report["totals"]["logged_usd"]
        if args.currency.upper() == "BRL" and logged > 0:
            bal_note = f"R$ {delta:.2f} debitado vs ${logged:.6f} logado (câmbio implícito R$ {delta/logged:.2f}/USD)"
        else:
            diff_pct = (100.0 * (delta - logged) / logged) if logged > 0 else 0.0
            bal_note = f"{args.currency.upper()} {delta:.2f} debitado vs ${logged:.6f} logado ({diff_pct:+.1f}%)"
        report["reconciliation"] = bal_note

    md = render_markdown(report, bal_note)
    print(md)
    if args.output_json:
        Path(args.output_json).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.output_md:
        Path(args.output_md).write_text(md, encoding="utf-8")


if __name__ == "__main__":
    main()
