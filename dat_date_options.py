"""Helpers for DAT date selection in the GUI."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Dict, Tuple

import pandas as pd

from app_config import AppConfig
from conversion_service import daily_data_from_dat_directory


DailyData = Dict[date, pd.DataFrame]


def load_dat_date_options(dat_directory: Path, *, app_config: AppConfig) -> DailyData:
    """Load DAT readings grouped by valid output date."""
    return daily_data_from_dat_directory(dat_directory, app_config=app_config)


def dat_date_labels(daily_data: DailyData) -> Tuple[str, ...]:
    """Return valid DAT dates for display in date selectors."""
    return tuple(format_dat_date_label(run_date) for run_date in sorted(daily_data))


def format_dat_date_label(run_date: date) -> str:
    """Return a stable display label for a DAT output date."""
    return f"{run_date:%Y-%m-%d}"


def daily_data_for_label(daily_data: DailyData, selected_label: str) -> DailyData:
    """Return one date of daily data selected by a display label."""
    selected_date = _date_from_label(daily_data, selected_label)
    return {selected_date: daily_data[selected_date]}


def _date_from_label(daily_data: DailyData, selected_label: str) -> date:
    for run_date in sorted(daily_data):
        if format_dat_date_label(run_date) == selected_label:
            return run_date

    raise ValueError("Select a valid DAT date before converting.")
