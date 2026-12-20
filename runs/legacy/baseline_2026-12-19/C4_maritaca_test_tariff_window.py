# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 BACKFOREND LTDA

"""TDD suite para classify_tariff_window (audit_sandbox/tariff_window.py).

Cobre as fronteiras das janelas tarifarias:
- DeepSeek: seg-sex, 01:00Z..04:00Z e 06:00Z..10:00Z sao peak.
- Maritaca: BRT (UTC-3), 22:00..06:00 locais sao off-peak, todos os dias.
"""

import unittest

from audit_sandbox.tariff_window import classify_tariff_window


class ClassifyTariffWindowTest(unittest.TestCase):
    """Fronteiras da regra DeepSeek em dia util (segunda = weekday 0)."""

    def test_deepseek_peak_at_window_starts(self):
        # Segunda-feira 2026-12-21: 01:00Z inicia janela 1; 06:00Z inicia janela 2.
        self.assertEqual(
            classify_tariff_window("2026-12-21T01:00:00Z"),
            {"maritaca": "off-peak", "deepseek": "peak"},
        )
        self.assertEqual(
            classify_tariff_window("2026-12-21T06:00:00Z"),
            {"maritaca": "off-peak", "deepseek": "peak"},
        )

    def test_deepseek_off_peak_at_window_ends(self):
        # 04:00Z e 10:00Z sao limites superiores exclusivos -> off-peak.
        self.assertEqual(
            classify_tariff_window("2026-12-21T04:00:00Z"),
            {"maritaca": "off-peak", "deepseek": "off-peak"},
        )
        self.assertEqual(
            classify_tariff_window("2026-12-21T10:00:00Z"),
            {"maritaca": "peak", "deepseek": "off-peak"},
        )

    def test_saturday_0200z_is_off_peak_for_both(self):
        # Sabado 2026-12-19 02:00Z: fora da regra DeepSeek (fim de semana),
        # e no Brasil ainda sexta 23:00 -> dentro da janela maritaca off-peak.
        self.assertEqual(
            classify_tariff_window("2026-12-19T02:00:00Z"),
            {"maritaca": "off-peak", "deepseek": "off-peak"},
        )

    """Fronteiras da regra Maritaca no horario local BRT (UTC-3)."""

    def test_maritaca_brt_edges(self):
        # 05:00 BRT (dom) -> off; 06:00 BRT (dom) -> peak;
        # 21:00 BRT (seg) -> peak; 22:00 BRT (seg) -> off.
        self.assertEqual(classify_tariff_window("2026-12-20T08:00:00Z")["maritaca"], "off-peak")
        self.assertEqual(classify_tariff_window("2026-12-20T09:00:00Z")["maritaca"], "peak")
        self.assertEqual(classify_tariff_window("2026-12-21T00:00:00Z")["maritaca"], "peak")
        self.assertEqual(classify_tariff_window("2026-12-21T01:00:00Z")["maritaca"], "off-peak")

    def test_z_and_offset_forms_are_equivalent(self):
        zulu = classify_tariff_window("2026-12-21T06:00:00Z")
        offset = classify_tariff_window("2026-12-21T06:00:00+00:00")
        self.assertEqual(zulu, offset)
        self.assertEqual(zulu, {"maritaca": "off-peak", "deepseek": "peak"})

    def test_result_shape_midday_utc_weekday(self):
        # Segunda 12:00Z: fora das janelas DeepSeek, dentro do dia util BRT.
        result = classify_tariff_window("2026-12-21T12:00:00Z")
        self.assertEqual(set(result.keys()), {"maritaca", "deepseek"})
        self.assertIn(result["maritaca"], {"peak", "off-peak"})
        self.assertIn(result["deepseek"], {"peak", "off-peak"})
        self.assertEqual(result, {"maritaca": "peak", "deepseek": "off-peak"})

    """Rejeicao de entradas invalidas ou sem fuso explicito."""

    def test_missing_timezone_raises_value_error(self):
        with self.assertRaises(ValueError):
            classify_tariff_window("2026-12-19T02:00:00")

    def test_malformed_strings_raise_value_error(self):
        for bad in ("", "   ", "nao-e-data", "2026-13-45T01:00:00Z", "2026-12-19"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    classify_tariff_window(bad)


if __name__ == "__main__":
    unittest.main()
