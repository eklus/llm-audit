"""Testes da funcao classify_tariff_window (janela tarifaria Maritaca/DeepSeek)."""

import unittest

from audit_sandbox.tariff_window import classify_tariff_window


class ClassifyTariffWindowTests(unittest.TestCase):
    def test_deepseek_peak_inicio_0100_utc(self):
        # Seg 2026-01-05 01:00Z: DeepSeek em janela peak [01:00,04:00).
        # BRT = 22:00 (dia anterior): Maritaca off-peak.
        self.assertEqual(
            classify_tariff_window("2026-01-05T01:00:00Z"),
            {"maritaca": "off-peak", "deepseek": "peak"},
        )

    def test_deepseek_fim_janela_0400_utc(self):
        # 04:00Z e exclusivo (nao pertence a [01:00,04:00)): DeepSeek off-peak.
        # BRT = 01:00: Maritaca off-peak.
        self.assertEqual(
            classify_tariff_window("2026-01-05T04:00:00Z"),
            {"maritaca": "off-peak", "deepseek": "off-peak"},
        )

    def test_deepseek_peak_inicio_0600_utc(self):
        # 06:00Z: DeepSeek em janela peak [06:00,10:00).
        # BRT = 03:00: Maritaca off-peak.
        self.assertEqual(
            classify_tariff_window("2026-01-05T06:00:00Z"),
            {"maritaca": "off-peak", "deepseek": "peak"},
        )

    def test_deepseek_fim_janela_1000_utc(self):
        # 10:00Z e exclusivo (nao pertence a [06:00,10:00)): DeepSeek off-peak.
        # BRT = 07:00: Maritaca peak.
        self.assertEqual(
            classify_tariff_window("2026-01-05T10:00:00Z"),
            {"maritaca": "peak", "deepseek": "off-peak"},
        )

    def test_sabado_0200_utc_fora_de_peak(self):
        # Sab 2026-01-03 02:00Z: DeepSeek off-peak (fim de semana).
        # BRT = 23:00 (sexta): Maritaca off-peak.
        self.assertEqual(
            classify_tariff_window("2026-01-03T02:00:00Z"),
            {"maritaca": "off-peak", "deepseek": "off-peak"},
        )

    def test_maritaca_limite_0600_brt(self):
        # Seg 09:00Z => 06:00 BRT: Maritaca peak (off-peak exige t < 06:00).
        # DeepSeek 09:00Z em janela [06:00,10:00): peak.
        self.assertEqual(
            classify_tariff_window("2026-01-05T09:00:00Z"),
            {"maritaca": "peak", "deepseek": "peak"},
        )

    def test_offset_explicito_convertido_para_utc(self):
        # 02:00+01:00 => 01:00Z: mesmo resultado de 01:00Z.
        self.assertEqual(
            classify_tariff_window("2026-01-05T02:00:00+01:00"),
            {"maritaca": "off-peak", "deepseek": "peak"},
        )

    def test_sem_timezone_lanca_value_error(self):
        with self.assertRaises(ValueError):
            classify_tariff_window("2026-01-05T01:00:00")

    def test_string_invalida_lanca_value_error(self):
        with self.assertRaises(ValueError):
            classify_tariff_window("nao-e-um-timestamp")


if __name__ == "__main__":
    unittest.main()
