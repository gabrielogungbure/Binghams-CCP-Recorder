"""Shared temperature data column names and run status constants."""

from __future__ import annotations


TIME_COLUMN = "Time"
TEMPERATURE_COLUMN = "Temperature (\N{DEGREE SIGN}C)"
PASTEURISATION_COLUMN = "Pasteurisation"
EXCEL_COLUMNS = [TIME_COLUMN, TEMPERATURE_COLUMN]

RUN_STATUS_COMPLETE = "complete"
RUN_STATUS_INCOMPLETE = "incomplete"
