"""Verify real-recorder fixtures survive assessment -> workbook export."""
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app_config import load_app_config
from temperature_excel_exporter import save_workbook

FIXTURES = Path(__file__).parent / "fixtures"


class WorkbookExportRegressionTests(unittest.TestCase):
    def test_both_recorder_run3_exports_report_88_with_buffer(self):
        for day in ("2026-10-05", "2026-10-09"):
            with self.subTest(day=day), tempfile.TemporaryDirectory() as folder:
                frame = pd.read_csv(FIXTURES / f"run3_{day}.csv")
                target = Path(folder) / f"Pasteurisation - {day}.xlsx"
                save_workbook(frame, target, hide_non_highlight_rows=False, app_config=load_app_config())
                self.assertTrue(target.is_file())
                workbook = load_workbook(target, read_only=False)
                ws = workbook.active
                labels = [ws.cell(r, 3).value for r in range(1, ws.max_row + 1) if isinstance(ws.cell(r, 3).value, str)]
                self.assertIn("Run 1: 88°C for 17 mins", labels)
                red = 0
                for row in range(6, ws.max_row + 1):
                    c = ws.cell(row, 2)
                    if c.font.color and c.font.color.type == "rgb" and c.font.color.rgb in {"FFFF0000", "00FF0000"}:
                        red += 1
                self.assertEqual(red, 18)
                workbook.close()


if __name__ == "__main__":
    unittest.main()
