#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 BACKFOREND LTDA
"""Compara duas ou mais pastas geradas por bin/audit_runner.py em uma tabela Markdown."""
import argparse
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from analyze_spendlogs import analyze_csv, load_pricing


def main() -> None:
    ap = argparse.ArgumentParser(description="Compara rodadas salvas em runs/")
    ap.add_argument("run_dirs", nargs="+", help="Diretorios em runs/ (ex.: runs/2026-..._mar runs/2026-..._ds)")
    ap.add_argument("--pricing", default=str(SCRIPT_DIR.parent / "config/pricing.json"))
    ap.add_argument("--out", default=None, help="Salvar tabela Markdown em arquivo")
    args = ap.parse_args()

    pricing = load_pricing(Path(args.pricing))
    lines = [
        "| Run | Modelos (PRO / FLASH) | PASS | Falhas roteadas | Cache total | Reasoning | TTFT med (PRO) | USD logado | $/1M visível | Saldo Δ |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for raw_dir in args.run_dirs:
        d = Path(raw_dir)
        meta_path = d / "run_meta.json"
        if not meta_path.exists():
            print(f"[SKIP] {d}: run_meta.json nao encontrado (nao e pasta gerada pelo audit_runner).", file=sys.stderr)
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        res_path = d / "results.jsonl"
        recs = [json.loads(l) for l in res_path.read_text(encoding="utf-8").splitlines() if l.strip()] if res_path.exists() else []
        passed = sum(1 for r in recs if r.get("verdict") == "PASS")
        pass_str = f"{passed}/{len(recs)}" if recs else "-"

        csv_path = d / "spendlogs_delta.csv"
        if not csv_path.exists():
            csv_path = d / "spendlogs_raw.csv"

        if csv_path.exists():
            an = analyze_csv(csv_path, pricing_map=pricing)
            t = an["totals"]
            pro_stats = an["models"].get(meta["pro"], {})
            ttft_pro = f"{pro_stats['ttft_med_s']}s" if pro_stats.get("ttft_med_s") is not None else "-"
            fail_s = str(t["fail_calls"])
            cache_s = f"{t['cache_hit_tok_pct']}%"
            reason_s = f"{t['reasoning_pct']}%"
            usd_s = f"${t['logged_usd']:.4f}"
            vis_s = f"${t['usd_per_1m_visible_out']:.2f}" if t.get("usd_per_1m_visible_out") is not None else "-"
        else:
            fail_s = cache_s = reason_s = ttft_pro = usd_s = vis_s = "-"

        bal_s = "-"
        if meta.get("balance_start") is not None and meta.get("balance_end") is not None:
            bal_s = f"{meta['currency']} {float(meta['balance_start']) - float(meta['balance_end']):.2f}"
        elif meta.get("balance_delta") is not None:
            bal_s = f"{meta['currency']} {float(meta['balance_delta']):.2f} (delta)"

        lines.append(
            f"| `{meta['label']}` | `{meta['pro']}` / `{meta['flash']}` | {pass_str} | {fail_s} | {cache_s} | {reason_s} | {ttft_pro} | {usd_s} | {vis_s} | {bal_s} |"
        )

    out_md = "\n".join(lines) + "\n"
    print(out_md)
    if args.out:
        Path(args.out).write_text(out_md, encoding="utf-8")


if __name__ == "__main__":
    main()
