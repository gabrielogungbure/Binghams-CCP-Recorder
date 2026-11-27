"""Regression cases derived from Gabriel's R915597 DAT recording."""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app_config import load_app_config
from pasteurisation_assessment import assess_runs

FIXTURES = Path(__file__).parent / "fixtures"


class RealRecorderRun3Tests(unittest.TestCase):
    def test_october_5_and_9_run3_select_88(self):
        for date in ("2026-10-05", "2026-10-09"):
            with self.subTest(date=date):
                frame = pd.read_csv(FIXTURES / f"run3_{date}.csv")
                assessment = assess_runs(frame)
                self.assertEqual(len(assessment), 1)
                self.assertEqual(assessment[0]["criterion"]["temperature_celsius"], 88.0)
                self.assertEqual(len(assessment[0]["highlight_positions"]), 18)

    def test_legacy_zero_buffer_cannot_select_89(self):
        legacy_config = replace(load_app_config(), buffer_minutes=0)
        for date in ("2026-10-05", "2026-10-09"):
            with self.subTest(date=date):
                frame = pd.read_csv(FIXTURES / f"run3_{date}.csv")
                assessment = assess_runs(frame, app_config=legacy_config)
                self.assertEqual(assessment[0]["criterion"]["temperature_celsius"], 88.0)

    def test_explicit_zero_buffer_cannot_bypass_requirement(self):
        frame = pd.read_csv(FIXTURES / "run3_2026-10-05.csv")
        assessment = assess_runs(frame, buffer_minutes=0)
        self.assertEqual(assessment[0]["criterion"]["temperature_celsius"], 88.0)


if __name__ == "__main__":
    unittest.main()
