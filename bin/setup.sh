#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 BACKFOREND LTDA
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
echo "=== Setup eklus-llm-audit em $ROOT ==="

for cmd in python3 docker git zsh; do
  if command -v "$cmd" >/dev/null 2>&1; then
    echo "[OK] $cmd -> $(command -v "$cmd")"
  else
    echo "[AVISO] $cmd nao encontrado no PATH."
  fi
done

chmod +x "$ROOT"/bin/*.py "$ROOT"/bin/*.sh "$ROOT"/bin/*.zsh

echo ""
echo "=== Executando testes internos do kit ==="
python3 -m unittest discover -s "$ROOT/tests" -p "test_*.py" -v

echo ""
echo "=== Validando configuracao com --dry-run ==="
python3 "$ROOT/bin/audit_runner.py" --dry-run --provider maritaca

echo ""
echo "[PRONTO] Ambiente verificado. Consulte docs/PASSO_A_PASSO.md para rodar a proxima auditoria."
