"""Regression tests for buffered, highest-temperature pasteurisation selection."""
import unittest
from dataclasses import replace
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app_config import load_app_config
from pasteurisation_assessment import assess_runs
from temperature_schema import TIME_COLUMN, TEMPERATURE_COLUMN


class ThresholdSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = replace(load_app_config(), buffer_minutes=1)

    def assess(self, temperatures, *, buffer=None, gaps=None):
        if gaps is None:
            timestamps = pd.date_range("2026-10-15 10:00", periods=len(temperatures), freq="min")
        else:
            timestamps = pd.to_datetime(gaps)
        frame = pd.DataFrame({TIME_COLUMN: timestamps, TEMPERATURE_COLUMN: temperatures})
        return assess_runs(frame, app_config=self.config, buffer_minutes=buffer)

    def assert_threshold(self, temperatures, expected, **kwargs):
        runs = self.assess(temperatures, **kwargs)
        self.assertEqual(len(runs), 1)
        self.assertTrue(runs[0]["passed"])
        self.assertEqual(runs[0]["criterion"]["temperature_celsius"], expected)
        return runs[0]

    def test_all_five_thresholds_with_one_extra_reading(self):
        for threshold, nominal in [(86, 28), (87, 22), (88, 17), (89, 13), (90, 10)]:
            with self.subTest(threshold=threshold):
                self.assert_threshold([threshold] * (nominal + 1), threshold)

    def test_each_nominal_count_alone_is_incomplete(self):
        for threshold, nominal in [(86, 28), (87, 22), (88, 17), (89, 13), (90, 10)]:
            with self.subTest(threshold=threshold):
                runs = self.assess([threshold] * nominal)
                self.assertEqual(runs[0]["status"], "incomplete")

    def test_eighty_nine_without_buffer_falls_back_to_eighty_eight(self):
        run = self.assert_threshold([88] * 6 + [89] * 13, 88)
        self.assertEqual(len(run["highlight_positions"]), 19)

    def test_eighty_nine_with_buffer_beats_earlier_eighty_eight(self):
        # 88 qualifies earlier, but 89 qualifies later and should win.
        self.assert_threshold([88] * 18 + [89] * 14, 89)

    def test_ninety_with_two_extra_readings_wins(self):
        self.assert_threshold([88] * 20 + [90] * 12, 90)

    def test_two_reading_override_rejects_one_extra_reading(self):
        runs = self.assess([90] * 11, buffer=2)
        self.assertEqual(runs[0]["status"], "incomplete")
        self.assert_threshold([90] * 12, 90, buffer=2)

    def test_lower_threshold_can_win_with_stricter_buffer(self):
        self.assert_threshold([88] * 6 + [89] * 13, 88, buffer=2)

    def test_nonconsecutive_threshold_readings_do_not_accumulate(self):
        # 90-degree streaks of 7 readings cannot combine into 14.
        self.assert_threshold([90] * 7 + [89] + [90] * 7, 89)

    def test_cold_dip_creates_separate_hot_runs(self):
        runs = self.assess([90] * 11 + [80] + [90] * 10)
        self.assertEqual([r["status"] for r in runs], ["complete", "incomplete"])

    def test_large_time_gap_breaks_run(self):
        times = list(pd.date_range("2026-10-15 10:00", periods=6, freq="min"))
        times += list(pd.date_range("2026-10-15 10:12", periods=5, freq="min"))
        runs = self.assess([90] * 11, gaps=times)
        self.assertEqual([r["status"] for r in runs], ["incomplete", "incomplete"])

    def test_highest_temperature_independent_of_criterion_order(self):
        reversed_config = replace(self.config, pasteurisation_criteria=tuple(reversed(self.config.pasteurisation_criteria)))
        frame = pd.DataFrame({TIME_COLUMN: pd.date_range("2026-10-15", periods=32, freq="min"), TEMPERATURE_COLUMN: [88] * 18 + [89] * 14})
        runs = assess_runs(frame, app_config=reversed_config)
        self.assertEqual(runs[0]["criterion"]["temperature_celsius"], 89)

    def test_negative_buffer_rejected(self):
        with self.assertRaises(ValueError):
            self.assess([90] * 11, buffer=-1)


if __name__ == "__main__":
    unittest.main()
