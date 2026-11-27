"""Regression coverage for functionality in the original GUI/DAT application.

These tests exist specifically to prevent future threshold fixes from reverting
recorder clock adjustments, configurable defaults or timestamp decoding.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from configparser import ConfigParser
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app_config
from dat_file_reader import _header_start_datetime, apply_manual_time_offset
from temperature_schema import TIME_COLUMN, TEMPERATURE_COLUMN


class OriginalConfigFeatureTests(unittest.TestCase):
    def test_clock_correction_is_still_editable_in_defaults(self):
        names = {(field.section, field.option) for field in app_config.CONFIG_FIELDS}
        self.assertIn(("Time", "manual_offset_hours"), names)
        self.assertIn(("Time", "manual_offset_enabled_by_default"), names)
        self.assertIn(("Paths", "raw_dat_directory"), names)
        self.assertIn(("Paths", "output_directory"), names)

    def test_original_time_settings_and_minimum_buffer_coexist(self):
        parser = app_config._default_config_parser()
        parser.set("Time", "manual_offset_hours", "-2.5")
        parser.set("Time", "manual_offset_enabled_by_default", "true")
        parser.set("Workbook", "buffer_minutes", "0")  # legacy override
        config = app_config._app_config_from_parser(parser)
        self.assertEqual(config.manual_time_offset_hours, -2.5)
        self.assertTrue(config.manual_time_offset_enabled_by_default)
        self.assertEqual(config.buffer_minutes, 1)

    def test_old_user_config_keeps_clock_settings_on_upgrade(self):
        with tempfile.TemporaryDirectory() as folder:
            config_path = Path(folder) / "config.ini"
            parser = app_config._default_config_parser()
            parser.set("Time", "manual_offset_hours", "-1.5")
            parser.set("Time", "manual_offset_enabled_by_default", "true")
            parser.set("Workbook", "buffer_minutes", "0")
            with config_path.open("w", encoding="utf-8") as handle:
                parser.write(handle)
            with patch.object(app_config, "CONFIG_PATH", config_path):
                config = app_config.load_app_config()
                self.assertEqual(config.manual_time_offset_hours, -1.5)
                self.assertTrue(config.manual_time_offset_enabled_by_default)
                self.assertEqual(config.buffer_minutes, 1)
                # Editing the original defaults must still persist time settings.
                values = app_config.editable_config_values()
                self.assertEqual(values[("Time", "manual_offset_hours")], "-1.5")
                values[("Time", "manual_offset_hours")] = "-0.5"
                result = app_config.save_config_values(values)
                self.assertEqual(result.manual_time_offset_hours, -0.5)
                self.assertEqual(app_config.load_app_config().manual_time_offset_hours, -0.5)


class OriginalRecorderTimeTests(unittest.TestCase):
    def test_dat_timestamp_decoding_preserves_clock_value(self):
        epoch = int(datetime(2026, 10, 9, 10, 38, tzinfo=timezone.utc).timestamp())
        decoded = _header_start_datetime({"start_seconds": epoch, "fractional_100us": 1200})
        self.assertEqual(decoded, datetime(2026, 10, 9, 10, 38, 0, 120000))
        self.assertIsNone(decoded.tzinfo)

    def test_minus_one_hour_adjustment_rebuckets_dates(self):
        source = {
            date(2026, 10, 9): pd.DataFrame({
                TIME_COLUMN: pd.to_datetime(["2026-10-09 00:30:00", "2026-10-09 01:10:00"]),
                TEMPERATURE_COLUMN: [87.0, 90.0],
            })
        }
        corrected = apply_manual_time_offset(source, -1)
        self.assertEqual(set(corrected), {date(2026, 10, 8), date(2026, 10, 9)})
        self.assertEqual(corrected[date(2026, 10, 8)].iloc[0][TIME_COLUMN], pd.Timestamp("2026-10-08 23:30:00"))
        self.assertEqual(corrected[date(2026, 10, 9)].iloc[0][TIME_COLUMN], pd.Timestamp("2026-10-09 00:10:00"))

    def test_disabled_correction_keeps_original_data_unchanged(self):
        frame = pd.DataFrame({TIME_COLUMN: [pd.Timestamp("2026-10-09 10:00:00")], TEMPERATURE_COLUMN: [90]})
        daily_data = {date(2026, 10, 9): frame}
        self.assertIs(apply_manual_time_offset(daily_data, 0), daily_data)


@unittest.skipUnless(os.environ.get("DISPLAY") or sys.platform.startswith("win"), "Requires a graphical display")
class OriginalGUIFeatureTests(unittest.TestCase):
    def test_defaults_editor_shows_original_recorder_time_controls(self):
        import tkinter as tk
        from gui import DefaultsEditorWindow

        root = tk.Tk()
        root.withdraw()
        try:
            editor = DefaultsEditorWindow(root, on_save=lambda: None)
            keys = set(editor.field_variables)
            self.assertIn(("Time", "manual_offset_hours"), keys)
            self.assertIn(("Time", "manual_offset_enabled_by_default"), keys)
            self.assertIn(("Paths", "raw_dat_directory"), keys)
            self.assertIn(("Paths", "output_directory"), keys)
            editor.window.destroy()
        finally:
            root.destroy()

    def test_gui_contains_recorder_clock_checkbox_and_original_tabs(self):
        import tkinter as tk
        from gui import PasteurisationConverterApp

        root = tk.Tk()
        root.withdraw()
        try:
            app = PasteurisationConverterApp(root)
            self.assertEqual([app.source_tabs.tab(i, "text") for i in range(app.source_tabs.index("end"))], ["DAT files", "Pasted CSV"])
            self.assertTrue(hasattr(app, "time_offset_checkbox"))
            self.assertIn("Adjust recorder clock", app.time_offset_checkbox.cget("text"))
            self.assertEqual(app.apply_manual_time_offset.get(), app.app_config.manual_time_offset_enabled_by_default)
            self.assertTrue(hasattr(app, "dat_date_combobox"))
            self.assertTrue(hasattr(app, "convert_button"))
            # On this GUI, ticking the checkbox must route data through the offset helper.
            app.app_config = app_config._app_config_from_parser(app_config._default_config_parser())
            app.apply_manual_time_offset.set(True)
            app.app_config = __import__("dataclasses").replace(app.app_config, manual_time_offset_hours=-1)
            daily = {date(2026, 10, 9): pd.DataFrame({TIME_COLUMN: [pd.Timestamp("2026-10-09 00:30")], TEMPERATURE_COLUMN: [90.0]})}
            changed = app._apply_time_offset(daily)
            self.assertIn(date(2026, 10, 8), changed)
            app.apply_manual_time_offset.set(False)
            self.assertIs(app._apply_time_offset(daily), daily)
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
