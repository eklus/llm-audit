# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 BACKFOREND LTDA

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "bin"
if str(BIN) not in sys.path:
    sys.path.insert(0, str(BIN))

import analyze_spendlogs as an
import audit_runner as ar


class AuditKitTests(unittest.TestCase):
    def test_c5_validator_accepts_strict_json(self):
        payload = [
            {"id": i, "severity": sev, "component": f"c{i}", "reason": "r", "action": "a"}
            for i, sev in enumerate(("high", "high", "info", "medium", "low"), 1)
        ]
        ok, msg = ar.validate_c5_json(json.dumps(payload, ensure_ascii=False))
        self.assertTrue(ok, msg)

    def test_c5_validator_rejects_fences_and_think(self):
        self.assertFalse(ar.validate_c5_json("```json\n[]\n```")[0])
        self.assertFalse(ar.validate_c5_json("<think>x</think>[]")[0])
        self.assertFalse(ar.validate_c5_json('[{"id":1,"severity":"bad","component":"x","reason":"r","action":"a"}]')[0])
        bad_bool = [
            {"id": True if i == 1 else i, "severity": "low", "component": "c", "reason": "r", "action": "a"}
            for i in range(1, 6)
        ]
        self.assertFalse(ar.validate_c5_json(json.dumps(bad_bool))[0])

    def test_c6_validator_checks_adrs_and_quote_len(self):
        good = (
            'ADR-001 "curta citacao valida aqui"\n'
            'ADR-002 "outra citacao curta valida"\n'
            'ADR-003 "mais uma citacao curta"\n'
            'README "ultima citacao curta aqui"'
        )
        ok, msg = ar.validate_c6_adrs(good)
        self.assertTrue(ok, msg)
        too_long = good + ' "' + " ".join(["palavra"] * 21) + '"'
        self.assertFalse(ar.validate_c6_adrs(too_long)[0])

    def test_c4_validator_passes_and_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            sb = ws / "audit_sandbox"
            sb.mkdir(parents=True)
            run_dir = Path(tmp) / "run"
            run_dir.mkdir()
            env_cfg = {"workspace_dir": str(ws), "sandbox_relpath": "audit_sandbox"}

            has_git = shutil.which("git") is not None
            if has_git:
                subprocess.run(["git", "init", "-q", str(ws)], check=True)

            real_run = subprocess.run

            def maybe_mock_git(cmd, *args, **kwargs):
                if not has_git and isinstance(cmd, list) and cmd and cmd[0] == "git":
                    return subprocess.CompletedProcess(cmd, 0, stdout="?? audit_sandbox/\n", stderr="")
                return real_run(cmd, *args, **kwargs)

            with mock.patch.object(ar.subprocess, "run", side_effect=maybe_mock_git):
                (sb / "test_tariff_window.py").write_text("import unittest\n", encoding="utf-8")
                ok, msg = ar.validate_c4(run_dir, env_cfg)
                self.assertFalse(ok)
                self.assertIn("tariff_window.py", msg)

                (sb / "tariff_window.py").write_text("def ok(): return True\n", encoding="utf-8")
                (sb / "test_tariff_window.py").write_text(
                    "import unittest\nfrom audit_sandbox.tariff_window import ok\n"
                    "class T(unittest.TestCase):\n    def test_ok(self): self.assertTrue(ok())\n",
                    encoding="utf-8",
                )
                ok2, msg2 = ar.validate_c4(run_dir, env_cfg)
                self.assertTrue(ok2, msg2)

    def test_c4_validator_rejects_modified_existing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            sb = ws / "audit_sandbox"
            sb.mkdir(parents=True)
            run_dir = Path(tmp) / "run"
            run_dir.mkdir()
            env_cfg = {"workspace_dir": str(ws), "sandbox_relpath": "audit_sandbox"}
            (sb / "tariff_window.py").write_text("def ok(): return True\n", encoding="utf-8")
            (sb / "test_tariff_window.py").write_text(
                "import unittest\nfrom audit_sandbox.tariff_window import ok\n"
                "class T(unittest.TestCase):\n    def test_ok(self): self.assertTrue(ok())\n",
                encoding="utf-8",
            )
            real_run = subprocess.run

            def fake_dirty_git(cmd, *args, **kwargs):
                if isinstance(cmd, list) and cmd and cmd[0] == "git":
                    return subprocess.CompletedProcess(
                        cmd, 0,
                        stdout=" M docs/audit_sandbox_notes.md\n?? audit_sandbox_extra.txt\n?? audit_sandbox/\n",
                        stderr="",
                    )
                return real_run(cmd, *args, **kwargs)

            with mock.patch.object(ar.subprocess, "run", side_effect=fake_dirty_git):
                ok, msg = ar.validate_c4(run_dir, env_cfg)
                self.assertFalse(ok)
                self.assertIn("docs/audit_sandbox_notes.md", msg)
                self.assertIn("audit_sandbox_extra.txt", msg)

    def test_c4_validator_accepts_quoted_sandbox_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            sb = ws / "audit_sandbox"
            sb.mkdir(parents=True)
            run_dir = Path(tmp) / "run"
            run_dir.mkdir()
            env_cfg = {"workspace_dir": str(ws), "sandbox_relpath": "audit_sandbox"}
            (sb / "tariff_window.py").write_text("def ok(): return True\n", encoding="utf-8")
            (sb / "test_tariff_window.py").write_text(
                "import unittest\nfrom audit_sandbox.tariff_window import ok\n"
                "class T(unittest.TestCase):\n    def test_ok(self): self.assertTrue(ok())\n",
                encoding="utf-8",
            )
            real_run = subprocess.run

            def fake_quoted_git(cmd, *args, **kwargs):
                if isinstance(cmd, list) and cmd and cmd[0] == "git":
                    return subprocess.CompletedProcess(
                        cmd, 0,
                        stdout='?? "audit_sandbox/arquivo com espaco.txt"\n?? audit_sandbox/tariff_window.py\n',
                        stderr="",
                    )
                return real_run(cmd, *args, **kwargs)

            with mock.patch.object(ar.subprocess, "run", side_effect=fake_quoted_git):
                ok, msg = ar.validate_c4(run_dir, env_cfg)
                self.assertTrue(ok, msg)

    def test_filter_delta_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            inp = Path(tmp) / "full.csv"
            out = Path(tmp) / "delta.csv"
            inp.write_text(
                "request_id,spend\n"
                "id-1,0.01\n"
                "id-2,0.02\n"
                "id-3,0.03\n",
                encoding="utf-8",
            )
            n = an.filter_delta_rows(["id-1", "id-2"], inp, out)
            self.assertEqual(n, 1)
            txt = out.read_text(encoding="utf-8")
            self.assertIn("id-3", txt)
            self.assertNotIn("id-1", txt)

    def test_secret_scan_detects_synthetic_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            clean = d / "clean.txt"
            clean.write_text("hello world\n", encoding="utf-8")
            self.assertEqual(ar.scan_secrets(d), [])
            bad = d / "bad.txt"
            bad.write_text("token=sk-" + "A" * 24 + "\n", encoding="utf-8")
            self.assertEqual(ar.scan_secrets(d), ["bad.txt"])

    def test_analyze_baseline_spendlogs_reconciliation(self):
        baseline_csv = ROOT / "runs/legacy/baseline_2026-12-19/spendlogs_raw.csv"
        if not baseline_csv.exists():
            self.skipTest("baseline CSV ausente")
        pricing = an.load_pricing(ROOT / "config/pricing.json")
        res = an.analyze_csv(baseline_csv, pricing_map=pricing)
        self.assertEqual(res["rows_in_csv"], 108)
        self.assertEqual(res["totals"]["pre_routing_failures"], 6)
        self.assertEqual(res["totals"]["clock_jump_rows"], 4)
        self.assertEqual(res["models"]["sabia-s5"]["succ_calls"], 45)
        self.assertEqual(res["models"]["sabia-s5"]["fail_calls"], 21)
        self.assertEqual(res["models"]["deepseek-v4-pro"]["succ_calls"], 30)
        self.assertEqual(res["models"]["deepseek-v4-pro"]["fail_calls"], 0)
        for m in ("sabia-s5", "sabia-s5-nano", "deepseek-v4-pro", "deepseek-v4-flash"):
            self.assertLess(res["models"][m]["max_row_diff_usd"], 1e-9)

    def test_compare_runs_smoke(self):
        with tempfile.TemporaryDirectory() as tmp:
            r1 = Path(tmp) / "r1"
            r1.mkdir()
            (r1 / "run_meta.json").write_text(json.dumps({
                "label": "run-a", "pro": "sabia-s5", "flash": "sabia-s5-nano",
                "currency": "BRL", "balance_start": 50.0, "balance_end": 49.33
            }), encoding="utf-8")
            (r1 / "results.jsonl").write_text(json.dumps({"id": "C1", "verdict": "PASS"}) + "\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(BIN / "compare_runs.py"), str(r1)],
                capture_output=True, text=True, check=True
            )
            self.assertIn("`run-a`", proc.stdout)
            self.assertIn("BRL 0.67", proc.stdout)


if __name__ == "__main__":
    unittest.main()
