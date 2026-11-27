"""Load and normalise timestamped temperature readings."""

from __future__ import annotations

from io import StringIO
from pathlib import Path
from typing import Iterable, Mapping, Optional, Union

import pandas as pd

from app_config import AppConfig, load_app_config
from temperature_schema import EXCEL_COLUMNS, TEMPERATURE_COLUMN, TIME_COLUMN


PathLike = Union[str, Path]
EXPECTED_SOURCE_COLUMN_COUNT = 2

__all__ = [
    "PathLike",
    "data_frame_from_csv",
    "data_frame_from_records",
    "data_frame_from_text",
    "prepare_temperature_data",
    ]


def data_frame_from_csv(
    csv_path: PathLike,
    *,
    separator: Optional[str] = None,
    app_config: Optional[AppConfig] = None,
    ) -> pd.DataFrame:
    """Load a two-column CSV file into the standard temperature DataFrame."""
    config = _app_config_or_default(app_config)
    data_frame = pd.read_csv(csv_path, sep=separator or config.csv_separator, header=None)

    _validate_column_count(data_frame)

    data_frame.columns = EXCEL_COLUMNS
    return prepare_temperature_data(data_frame, app_config=config)


def data_frame_from_records(
    records: Iterable[Mapping[str, object]],
    *,
    app_config: Optional[AppConfig] = None,
    ) -> pd.DataFrame:
    """Build standard temperature data from iterable record dictionaries.

    This is intended for non-file sources, including real-time monitoring
    adapters that receive readings incrementally.
    """
    data_frame = pd.DataFrame.from_records(records)
    if data_frame.empty:
        return pd.DataFrame(columns=EXCEL_COLUMNS)

    return prepare_temperature_data(data_frame, app_config=app_config)


def data_frame_from_text(
    csv_text: str,
    *,
    separator: Optional[str] = None,
    app_config: Optional[AppConfig] = None,
    ) -> pd.DataFrame:
    """Convert pasted two-column CSV text into the standard DataFrame."""
    cleaned_csv_text = csv_text.strip()
    if not cleaned_csv_text:
        raise ValueError("No CSV data supplied.")

    config = _app_config_or_default(app_config)
    data_frame = pd.read_csv(StringIO(cleaned_csv_text), sep=separator or config.csv_separator, header=None)

    _validate_column_count(data_frame)

    data_frame.columns = EXCEL_COLUMNS
    return prepare_temperature_data(data_frame, app_config=config)


def prepare_temperature_data(data_frame: pd.DataFrame, *, app_config: Optional[AppConfig] = None) -> pd.DataFrame:
    """Validate, normalise, sort, and de-duplicate temperature data."""
    config = _app_config_or_default(app_config)
    missing_columns = set(EXCEL_COLUMNS) - set(data_frame.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"DataFrame is missing required columns: {missing}")

    prepared_data = data_frame.loc[:, EXCEL_COLUMNS].copy()

    prepared_data[TIME_COLUMN] = _parse_timestamp_column(prepared_data[TIME_COLUMN], config)
    prepared_data[TEMPERATURE_COLUMN] = pd.to_numeric(prepared_data[TEMPERATURE_COLUMN], errors="raise")

    prepared_data = prepared_data.sort_values(by=TIME_COLUMN, kind="mergesort")
    prepared_data = _collapse_duplicate_timestamps(prepared_data)

    return prepared_data.reset_index(drop=True)


def _parse_timestamp_column(values: pd.Series, app_config: AppConfig) -> pd.Series:
    """Parse timestamps using configured formats, then mixed inference."""
    raw_values = values.astype("string").str.strip()
    parsed_values = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")
    timestamp_formats = (app_config.timestamp_input_format, *app_config.timestamp_input_fallback_formats)

    for timestamp_format in timestamp_formats:
        missing = parsed_values.isna()
        if not missing.any():
            break

        parsed_values.loc[missing] = pd.to_datetime(raw_values.loc[missing], format=timestamp_format, errors="coerce")

    missing = parsed_values.isna()
    if missing.any():
        parsed_values.loc[missing] = _parse_mixed_timestamps(raw_values.loc[missing], dayfirst=False)

    missing = parsed_values.isna()
    if missing.any():
        parsed_values.loc[missing] = _parse_mixed_timestamps(raw_values.loc[missing], dayfirst=True)

    failed_values = raw_values.loc[parsed_values.isna()].dropna().unique()
    if len(failed_values) > 0:
        raise ValueError(
            "Could not parse timestamp "
            f"{failed_values[0]!r}. The importer tried the configured "
            "timestamp formats and mixed-format inference."
            )

    return parsed_values


def _parse_mixed_timestamps(values: pd.Series, *, dayfirst: bool) -> pd.Series:
    """Parse unknown timestamp layouts with pandas mixed-format inference."""
    return pd.to_datetime(values, format="mixed", dayfirst=dayfirst, errors="coerce")


def _collapse_duplicate_timestamps(data_frame: pd.DataFrame) -> pd.DataFrame:
    """Collapse overlapping exports to one conservative reading per time."""
    return data_frame.groupby(
        TIME_COLUMN,
        as_index=False,
        sort=False,
    )[TEMPERATURE_COLUMN].min()


def _validate_column_count(data_frame: pd.DataFrame) -> None:
    """Ensure raw source data has exactly the expected two columns."""
    found_columns = data_frame.shape[1]
    if found_columns == EXPECTED_SOURCE_COLUMN_COUNT:
        return

    raise ValueError(f"Expected {EXPECTED_SOURCE_COLUMN_COUNT} columns, found {found_columns}.")


def _app_config_or_default(app_config: Optional[AppConfig]) -> AppConfig:
    """Return the provided config or the current config file values."""
    return app_config or load_app_config()
