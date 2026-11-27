"""Read Honeywell/eZtrend DAT files into pasteurisation DataFrames."""

from __future__ import annotations

import math
import struct
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Union

import pandas as pd

from app_config import load_app_config
from temperature_schema import TEMPERATURE_COLUMN, TIME_COLUMN


PathLike = Union[str, Path]

DEFAULT_CHANNEL_FILE = load_app_config().dat_channel_file
PAGE_SIZE = 512
HEADER_SIZE = 28
HEADER_STRUCT = "<7I"
FLOAT_STRUCT = "<f"
FLOAT_BYTE_COUNT = 4
INTERVAL_DIVISOR = 10000.0
MIN_VALID_EPOCH_SECONDS = 946684800
MAX_VALID_EPOCH_SECONDS = 4102444800
MISSING_FLOAT_SENTINEL = 3.4028234663852886e38
MAX_MISSING_FLOAT_FACTOR = 0.99
TINY_FLOAT_THRESHOLD = 1e-12
FRACTIONAL_100US_TO_MICROSECONDS = 100


def data_frame_from_dat_file(dat_path: PathLike) -> pd.DataFrame:
    """Read one DAT file into the standard time/temperature DataFrame."""
    file_path = Path(dat_path)
    records = _records_from_dat_payload(file_path.read_bytes(), source_label=str(file_path))
    return _data_frame_from_records(records)


def data_frame_from_dat_directory(
    dat_directory: PathLike,
    *,
    channel_file: Optional[str] = DEFAULT_CHANNEL_FILE,
    ) -> pd.DataFrame:
    """Read DAT files under a directory into one sorted DataFrame."""
    directory = Path(dat_directory)
    records: List[Dict[str, object]] = []

    for dat_path in _dat_file_paths(directory, channel_file):
        records.extend(_records_from_dat_payload(dat_path.read_bytes(), source_label=str(dat_path)))

    if not records:
        raise ValueError(f"No DAT records were found in {directory}.")

    return _data_frame_from_records(records)


def data_frames_by_date_from_dat_directory(
    dat_directory: PathLike,
    *,
    channel_file: Optional[str] = DEFAULT_CHANNEL_FILE,
    ) -> Dict[date, pd.DataFrame]:
    """Read DAT files under a directory and split rows by date."""
    data_frame = data_frame_from_dat_directory(dat_directory, channel_file=channel_file)
    return split_data_frame_by_date(data_frame)


def split_data_frame_by_date(data_frame: pd.DataFrame) -> Dict[date, pd.DataFrame]:
    """Split a time/temperature DataFrame into one DataFrame per date."""
    prepared_data = data_frame.copy()
    prepared_data[TIME_COLUMN] = pd.to_datetime(prepared_data[TIME_COLUMN])
    prepared_data = prepared_data.sort_values(by=TIME_COLUMN, kind="mergesort")

    daily_data: Dict[date, pd.DataFrame] = {}
    date_groups = prepared_data.groupby(prepared_data[TIME_COLUMN].dt.date)
    for run_date, group in date_groups:
        daily_data[run_date] = group.reset_index(drop=True)

    return daily_data


def apply_manual_time_offset(daily_data: Dict[date, pd.DataFrame], hours: float) -> Dict[date, pd.DataFrame]:
    """Shift every reading by a manual hour offset and re-bucket by date.

    This is a manual override for cases the automatic UTC decoding in
    ``_header_start_datetime`` does not fully account for, such as a
    recorder whose on-board clock itself is set incorrectly. Re-splitting by
    date afterwards keeps output file names and date pickers consistent,
    since shifting times can move readings near midnight into a different
    calendar date.
    """
    if not hours:
        return daily_data

    non_empty_frames = [data_frame for data_frame in daily_data.values() if not data_frame.empty]
    if not non_empty_frames:
        return daily_data

    combined = pd.concat(non_empty_frames, ignore_index=True)
    combined[TIME_COLUMN] = combined[TIME_COLUMN] + pd.Timedelta(hours=hours)
    return split_data_frame_by_date(combined)


def _dat_file_paths(dat_directory: Path, channel_file: Optional[str]) -> List[Path]:
    """Return DAT paths, optionally filtered to one channel file."""
    dat_paths = [
        path for path in dat_directory.rglob("*.dat")
        if path.is_file()
        ]
    if channel_file is None:
        return sorted(dat_paths)

    channel_name = channel_file.lower()
    return sorted(path for path in dat_paths if path.name.lower() == channel_name)


def _records_from_dat_payload(payload: bytes, *, source_label: str) -> List[Dict[str, object]]:
    """Decode all records from one DAT binary payload."""
    records: List[Dict[str, object]] = []

    for page_start in range(0, len(payload), PAGE_SIZE):
        page = payload[page_start:page_start + PAGE_SIZE]
        header = _decode_page_header(page)
        if header is None:
            continue

        records.extend(_records_from_page(page, header, source_label=source_label))

    return records


def _records_from_page(page: bytes, header: Dict[str, int], *, source_label: str) -> List[Dict[str, object]]:
    """Decode sample records from one valid DAT page."""
    records: List[Dict[str, object]] = []
    start_time = _header_start_datetime(header)
    interval_seconds = _header_interval_seconds(header)

    for sample_index in range(_header_sample_count(header)):
        record = _record_from_sample(page, sample_index, start_time, interval_seconds, source_label)
        if record is not None:
            records.append(record)

    return records


def _record_from_sample(
    page: bytes,
    sample_index: int,
    start_time: datetime,
    interval_seconds: float,
    source_label: str,
    ) -> Optional[Dict[str, object]]:
    """Decode one DAT sample into a record dictionary."""
    offset = HEADER_SIZE + sample_index * FLOAT_BYTE_COUNT
    if offset + FLOAT_BYTE_COUNT > len(page):
        return None

    raw_value = struct.unpack_from(FLOAT_STRUCT, page, offset)[0]
    temperature = _normalise_temperature(raw_value)
    if temperature is None:
        return None

    timestamp = start_time + timedelta(seconds=interval_seconds * sample_index)
    return {
        TIME_COLUMN: timestamp,
        TEMPERATURE_COLUMN: temperature,
        "Source": source_label,
        }


def _decode_page_header(page: bytes) -> Optional[Dict[str, int]]:
    """Decode and validate the header for one 512-byte DAT page."""
    if len(page) < HEADER_SIZE:
        return None

    values = struct.unpack_from(HEADER_STRUCT, page, 0)
    header = {
        "start_seconds": values[1],
        "interval_raw": values[3],
        "page_index": values[4],
        "end_seconds": values[5],
        "fractional_100us": values[6],
        }

    if not _header_times_are_valid(header):
        return None
    if header["interval_raw"] <= 0:
        return None
    if not _sample_count_is_valid(header):
        return None

    return header


def _header_times_are_valid(header: Dict[str, int]) -> bool:
    """Return whether header timestamps are plausible."""
    start_seconds = header["start_seconds"]
    end_seconds = header["end_seconds"]
    return (
        MIN_VALID_EPOCH_SECONDS <= start_seconds <= MAX_VALID_EPOCH_SECONDS
        and MIN_VALID_EPOCH_SECONDS <= end_seconds <= MAX_VALID_EPOCH_SECONDS
        and end_seconds >= start_seconds
        )


def _sample_count_is_valid(header: Dict[str, int]) -> bool:
    """Return whether the page sample count fits in one page."""
    sample_count = _header_sample_count(header)
    max_sample_count = (PAGE_SIZE - HEADER_SIZE) // FLOAT_BYTE_COUNT
    return 1 <= sample_count <= max_sample_count


def _header_interval_seconds(header: Dict[str, int]) -> float:
    """Return the page sample interval in seconds."""
    return header["interval_raw"] / INTERVAL_DIVISOR


def _header_sample_count(header: Dict[str, int]) -> int:
    """Return the number of samples described by one page header."""
    interval_seconds = _header_interval_seconds(header)
    if interval_seconds <= 0:
        return 0

    duration_seconds = header["end_seconds"] - header["start_seconds"]
    return int(round(duration_seconds / interval_seconds)) + 1


def _header_start_datetime(header: Dict[str, int]) -> datetime:
    """Return the page start timestamp.

    The recorder's on-board clock writes its own wall-clock reading directly
    into this field, with no timezone conversion of its own. Decoding it
    through the conversion PC's local timezone (the previous behaviour of
    ``datetime.fromtimestamp``) silently added that PC's UTC offset on top of
    the recorder's reading, which is what produced timestamps exactly one
    hour fast whenever the PC's clock was set to British Summer Time.
    Decoding as UTC and discarding the timezone leaves the recorder's own
    reading untouched, so results no longer depend on the PC's clock
    settings and stay correct across the BST/GMT changeover.
    """
    fractional_microseconds = header["fractional_100us"] * FRACTIONAL_100US_TO_MICROSECONDS
    return datetime.fromtimestamp(
        header["start_seconds"], tz=timezone.utc,
    ).replace(tzinfo=None) + timedelta(microseconds=fractional_microseconds)


def _normalise_temperature(value: float) -> Optional[float]:
    """Clean invalid DAT float values."""
    if not math.isfinite(value):
        return None
    if abs(value) >= MISSING_FLOAT_SENTINEL * MAX_MISSING_FLOAT_FACTOR:
        return None
    if abs(value) < TINY_FLOAT_THRESHOLD:
        return 0.0
    return value


def _data_frame_from_records(records: List[Dict[str, object]]) -> pd.DataFrame:
    """Convert decoded DAT records into the standard DataFrame."""
    data_frame = pd.DataFrame.from_records(records)
    if data_frame.empty:
        return pd.DataFrame(columns=[TIME_COLUMN, TEMPERATURE_COLUMN])

    data_frame = data_frame[[TIME_COLUMN, TEMPERATURE_COLUMN]]
    data_frame[TIME_COLUMN] = pd.to_datetime(data_frame[TIME_COLUMN])
    data_frame[TEMPERATURE_COLUMN] = pd.to_numeric(data_frame[TEMPERATURE_COLUMN], errors="coerce")
    return data_frame.sort_values(by=TIME_COLUMN, kind="mergesort").reset_index(drop=True)
