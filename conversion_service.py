"""Shared conversion workflow for the GUI application."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import pandas as pd

from app_config import AppConfig, load_app_config, output_file_name
from conversion_report import conversion_summary
from dat_file_reader import data_frames_by_date_from_dat_directory, split_data_frame_by_date
from pasteurisation_assessment import RUN_STATUS_INCOMPLETE, RunAssessment, assess_runs, run_status
from temperature_data import data_frame_from_text
from temperature_excel_exporter import save_workbook


_DEFAULT_CONFIG = load_app_config()
DEFAULT_OUTPUT_DIRECTORY = _DEFAULT_CONFIG.output_directory
DEFAULT_RAW_DAT_DIRECTORY = _DEFAULT_CONFIG.raw_dat_directory
DEFAULT_CSV_SEPARATOR = _DEFAULT_CONFIG.csv_separator

__all__ = [
    "ConversionResult",
    "DailyAssessment",
    "DailyWorkbookAssessment",
    "RunAssessment",
    "build_output_path",
    "conversion_summary",
    "convert_daily_data",
    "daily_data_from_csv_text",
    "daily_data_from_dat_directory",
    "save_daily_workbooks",
    ]


@dataclass(frozen=True)
class DailyAssessment:
    """Pasteurisation assessment for one date of temperature data."""

    run_date: date
    runs: Tuple[RunAssessment, ...]

    @property
    def no_runs_found(self) -> bool:
        """Return whether the data contains no pasteurisation runs."""
        return not self.runs

    @property
    def has_incomplete_runs(self) -> bool:
        """Return whether any detected run is incomplete."""
        return any(run_status(run) == RUN_STATUS_INCOMPLETE for run in self.runs)


@dataclass(frozen=True)
class DailyWorkbookAssessment(DailyAssessment):
    """Pasteurisation assessment tied to the workbook generated for a date."""

    output_path: Path


@dataclass(frozen=True)
class ConversionResult:
    """Result of a workbook conversion request."""

    saved_paths: Tuple[Path, ...]
    skipped_paths: Tuple[Path, ...]
    incomplete_paths: Tuple[Path, ...]
    no_run_paths: Tuple[Path, ...]
    assessments: Tuple[DailyWorkbookAssessment, ...]

    def summary(self) -> str:
        """Return the human-readable summary shown by the GUI."""
        return conversion_summary(self.saved_paths, self.skipped_paths, self.incomplete_paths, self.no_run_paths)


def build_output_path(
    output_directory: Path,
    run_date: Optional[date] = None,
    *,
    app_config: Optional[AppConfig] = None,
    ) -> Path:
    """Build the dated pasteurisation workbook path."""
    config = _app_config_or_default(app_config)
    output_date = run_date or date.today()
    file_name = output_file_name(config.output_filename_template, output_date)
    return output_directory / file_name


def daily_data_from_csv_text(
    csv_text: str,
    *,
    separator: Optional[str] = None,
    app_config: Optional[AppConfig] = None,
    ) -> Dict[date, pd.DataFrame]:
    """Convert pasted CSV text into one DataFrame per timestamp date."""
    config = _app_config_or_default(app_config)
    data_frame = data_frame_from_text(csv_text, separator=separator or config.csv_separator, app_config=config)
    return split_data_frame_by_date(data_frame)


def daily_data_from_dat_directory(
    dat_directory: Path,
    *,
    channel_file: Optional[str] = None,
    app_config: Optional[AppConfig] = None,
    ) -> Dict[date, pd.DataFrame]:
    """Read DAT files below a directory into one DataFrame per date."""
    config = _app_config_or_default(app_config)
    return data_frames_by_date_from_dat_directory(dat_directory, channel_file=channel_file or config.dat_channel_file)


def assess_temperature_data(
    data_frame: pd.DataFrame,
    *,
    app_config: Optional[AppConfig] = None,
    ) -> Tuple[RunAssessment, ...]:
    """Assess one prepared or raw temperature DataFrame without side effects."""
    config = _app_config_or_default(app_config)
    return tuple(assess_runs(data_frame, app_config=config))


def assess_daily_workbooks(
    daily_data: Dict[date, pd.DataFrame],
    output_directory: Path,
    *,
    generated_paths: Optional[Sequence[Path]] = None,
    app_config: Optional[AppConfig] = None,
    ) -> Tuple[DailyWorkbookAssessment, ...]:
    """Assess daily data and attach the output workbook path for each date."""
    config = _app_config_or_default(app_config)
    generated_path_set = set(generated_paths) if generated_paths is not None else None
    assessments: List[DailyWorkbookAssessment] = []

    for run_date, data_frame in sorted(daily_data.items()):
        output_path = build_output_path(output_directory, run_date, app_config=config)
        if (
            generated_path_set is not None
            and output_path not in generated_path_set
            ):
            continue

        assessments.append(
            DailyWorkbookAssessment(
                run_date=run_date,
                output_path=output_path,
                runs=assess_temperature_data(data_frame, app_config=config),
                )
            )

    return tuple(assessments)


def convert_daily_data(
    daily_data: Dict[date, pd.DataFrame],
    output_directory: Path,
    *,
    hide_non_highlight_rows: Optional[bool] = None,
    app_config: Optional[AppConfig] = None,
    ) -> ConversionResult:
    """Convert already-loaded daily data into workbooks and issue metadata."""
    config = _app_config_or_default(app_config)
    output_directory.mkdir(parents=True, exist_ok=True)
    saved_paths, skipped_paths = save_daily_workbooks(
        daily_data,
        output_directory,
        hide_non_highlight_rows=hide_non_highlight_rows,
        app_config=config,
        )
    assessments = assess_daily_workbooks(daily_data, output_directory, generated_paths=saved_paths, app_config=config)
    incomplete_paths = tuple(assessment.output_path for assessment in assessments if assessment.has_incomplete_runs)
    no_run_paths = tuple(assessment.output_path for assessment in assessments if assessment.no_runs_found)

    return ConversionResult(
        saved_paths=tuple(saved_paths),
        skipped_paths=tuple(skipped_paths),
        incomplete_paths=incomplete_paths,
        no_run_paths=no_run_paths,
        assessments=assessments,
        )


def save_daily_workbooks(
    daily_data: Dict[date, pd.DataFrame],
    output_directory: Path,
    *,
    hide_non_highlight_rows: Optional[bool] = None,
    app_config: Optional[AppConfig] = None,
    ) -> Tuple[List[Path], List[Path]]:
    """Save one workbook per date, skipping files that already exist."""
    config = _app_config_or_default(app_config)
    saved_paths: List[Path] = []
    skipped_paths: List[Path] = []
    output_dates_by_path: Dict[Path, date] = {}

    for run_date, data_frame in sorted(daily_data.items()):
        output_path = build_output_path(output_directory, run_date, app_config=config)
        if output_path in output_dates_by_path:
            previous_date = output_dates_by_path[output_path]
            raise ValueError(
                f"Output filename template maps both {previous_date} and "
                f"{run_date} to {output_path.name}."
                )
        output_dates_by_path[output_path] = run_date

        if config.skip_existing_workbooks and output_path.exists():
            skipped_paths.append(output_path)
            continue

        save_workbook(
            data_frame,
            output_path,
            hide_non_highlight_rows=(
                config.hide_non_highlight_rows_by_default
                if hide_non_highlight_rows is None
                else hide_non_highlight_rows
                ),
            app_config=config,
            )
        saved_paths.append(output_path)

    return saved_paths, skipped_paths


def _app_config_or_default(app_config: Optional[AppConfig]) -> AppConfig:
    """Return the provided config or the current config file values."""
    return app_config or load_app_config()
