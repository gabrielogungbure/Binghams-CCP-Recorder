"""Assess temperature readings against pasteurisation criteria."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

import pandas as pd

from app_config import AppConfig, load_app_config
from temperature_data import prepare_temperature_data
from temperature_schema import (
    RUN_STATUS_COMPLETE,
    RUN_STATUS_INCOMPLETE,
    TEMPERATURE_COLUMN,
    TIME_COLUMN,
    )


RunAssessment = Dict[str, object]
ONE_MINUTE = pd.Timedelta(minutes=1)

__all__ = [
    "RUN_STATUS_COMPLETE",
    "RUN_STATUS_INCOMPLETE",
    "RunAssessment",
    "assess_runs",
    "format_temperature_label",
    "run_status",
    ]


def assess_runs(
    data_frame: pd.DataFrame,
    *,
    buffer_minutes: Optional[int] = None,
    app_config: Optional[AppConfig] = None,
    ) -> List[RunAssessment]:
    """Assess hot runs against the configured pasteurisation criteria.

    Args:
        data_frame: Raw or prepared temperature readings.
        buffer_minutes: Optional extra readings required beyond each criterion.
        app_config: Optional parsed application config.
    """
    config = _app_config_or_default(app_config)
    effective_buffer_minutes = _effective_buffer_minutes(buffer_minutes, config)
    prepared_data = prepare_temperature_data(data_frame, app_config=config)
    return _assess_prepared_pasteurisation_runs(prepared_data, effective_buffer_minutes, config)


def run_status(run: Mapping[str, object]) -> str:
    """Return a normalised run status.

    Older callers may still pass assessments using ``passed`` or the previous
    ``failed`` / ``in_progress`` labels. Normalising here avoids repeated
    compatibility logic in GUI and report code.
    """
    status = run.get("status")
    if isinstance(status, str):
        if status == "passed":
            return RUN_STATUS_COMPLETE
        if status in {"failed", "in_progress"}:
            return RUN_STATUS_INCOMPLETE
        return status

    return RUN_STATUS_COMPLETE if bool(run["passed"]) else RUN_STATUS_INCOMPLETE


def format_temperature_label(temperature: float) -> str:
    """Format whole-number temperature thresholds without decimal places."""
    if temperature.is_integer():
        return str(int(temperature))
    return str(temperature)


def _assess_prepared_pasteurisation_runs(
    data_frame: pd.DataFrame,
    buffer_minutes: int,
    app_config: AppConfig,
    ) -> List[RunAssessment]:
    """Assess pasteurisation runs in already-normalised data."""
    if buffer_minutes < 0:
        raise ValueError("buffer_minutes must be zero or greater.")

    runs: List[RunAssessment] = []
    hot_runs = _find_hot_runs(data_frame, app_config)

    for run_number, bounds in enumerate(hot_runs, start=1):
        start_position, end_position = bounds
        candidate = _select_passing_streak(
            data_frame,
            start_position,
            end_position,
            app_config.pasteurisation_criteria,
            buffer_minutes,
            app_config,
            )

        if candidate is None:
            runs.append(_incomplete_run(run_number, start_position, end_position))
            continue

        criterion, streak_start, streak_end = candidate
        highlight_positions = tuple(range(streak_start, streak_end + 1))
        temperature_label = format_temperature_label(criterion["temperature_celsius"])
        runs.append(
            {
                "number": run_number,
                "start_position": start_position,
                "end_position": end_position,
                "annotation_position": streak_start,
                "annotation": (
                    f"Run {run_number}: Pasteurisation complete "
                    f"({temperature_label}\N{DEGREE SIGN}C "
                    f"for {criterion['hold_minutes']} mins)"
                    ),
                "passed": True,
                "status": RUN_STATUS_COMPLETE,
                "highlight_positions": highlight_positions,
                "criterion": criterion,
                }
            )

    return runs


def _incomplete_run(
    run_number: int,
    start_position: int,
    end_position: int,
    ) -> RunAssessment:
    """Return an incomplete run assessment."""
    return {
        "number": run_number,
        "start_position": start_position,
        "end_position": end_position,
        "annotation_position": start_position,
        "annotation": f"Run {run_number}: Pasteurisation incomplete.",
        "passed": False,
        "status": RUN_STATUS_INCOMPLETE,
        "highlight_positions": (),
        "criterion": None,
        }


def _find_hot_runs(data_frame: pd.DataFrame, app_config: AppConfig) -> List[Tuple[int, int]]:
    """Find continuous one-minute runs at or above the lowest threshold."""
    return _find_threshold_runs(data_frame, _lowest_temperature(app_config.pasteurisation_criteria), app_config)


def _find_threshold_runs(
    data_frame: pd.DataFrame,
    lowest_temperature: float,
    app_config: AppConfig,
    ) -> List[Tuple[int, int]]:
    """Find hot runs without gaps longer than the expected reading interval."""
    hot_runs: List[Tuple[int, int]] = []
    run_start: Optional[int] = None

    for position, row in data_frame.iterrows():
        temperature = _assessment_temperature(row[TEMPERATURE_COLUMN], app_config)
        is_hot = temperature >= lowest_temperature

        if not is_hot:
            if run_start is not None:
                hot_runs.append((run_start, position - 1))
                run_start = None
            continue

        if run_start is None:
            run_start = position
            continue

        time_gap = row[TIME_COLUMN] - data_frame.at[position - 1, TIME_COLUMN]
        if not _is_continuous_reading_gap(time_gap):
            hot_runs.append((run_start, position - 1))
            run_start = position

    if run_start is not None:
        hot_runs.append((run_start, len(data_frame) - 1))

    return hot_runs


def _is_continuous_reading_gap(time_gap: pd.Timedelta) -> bool:
    """Return whether adjacent hot readings should stay in one run."""
    return pd.Timedelta(0) < time_gap <= ONE_MINUTE


def _select_passing_streak(
    data_frame: pd.DataFrame,
    start_position: int,
    end_position: int,
    criteria: Sequence[Dict[str, object]],
    buffer_minutes: int,
    app_config: AppConfig,
    ) -> Optional[Tuple[Dict[str, object], int, int]]:
    """Select the highest threshold with the required buffered reading count.

    A buffer of one accepts one or more extra readings (including two extra).
    A caller may request a stricter two-reading buffer explicitly. Among
    equally hot qualifying streaks, prefer the earliest completed streak.
    """
    candidates: List[Tuple[float, int, int, Dict[str, object], int, int]] = []

    for criterion in criteria:
        criterion_temperature = criterion["temperature_celsius"]
        required_readings = criterion["hold_minutes"] + buffer_minutes
        for streak_start, streak_end in _iter_threshold_streaks(
            data_frame,
            start_position,
            end_position,
            criterion_temperature,
            app_config,
            ):
            if streak_end - streak_start + 1 >= required_readings:
                completion_position = streak_start + required_readings - 1
                candidates.append((
                    -criterion_temperature,
                    completion_position,
                    streak_start,
                    criterion,
                    streak_start,
                    streak_end,
                    ))

    if not candidates:
        return None

    _, _, _, criterion, streak_start, streak_end = min(candidates)
    return criterion, streak_start, streak_end


def _lowest_temperature(criteria: Sequence[Dict[str, object]]) -> float:
    """Return the lowest threshold in a criteria sequence."""
    return min(criterion["temperature_celsius"] for criterion in criteria)


def _iter_threshold_streaks(
    data_frame: pd.DataFrame,
    start_position: int,
    end_position: int,
    temperature_threshold: float,
    app_config: AppConfig,
    ) -> List[Tuple[int, int]]:
    """List all consecutive streaks at or above a temperature threshold."""
    streaks: List[Tuple[int, int]] = []
    streak_start: Optional[int] = None

    for position in range(start_position, end_position + 1):
        temperature = _assessment_temperature(data_frame.at[position, TEMPERATURE_COLUMN], app_config)
        qualifies = temperature >= temperature_threshold

        if not qualifies:
            if streak_start is not None:
                streaks.append((streak_start, position - 1))
                streak_start = None
            continue

        if streak_start is None:
            streak_start = position

    if streak_start is not None:
        streaks.append((streak_start, end_position))

    return streaks


def _assessment_temperature(value: object, app_config: AppConfig) -> float:
    """Return the temperature value at the workbook display precision."""
    quantizer = Decimal("1").scaleb(-app_config.temperature_assessment_decimals)
    return float(Decimal(str(float(value))).quantize(quantizer, rounding=ROUND_HALF_UP))


def _app_config_or_default(app_config: Optional[AppConfig]) -> AppConfig:
    """Return the provided config or the current config file values."""
    return app_config or load_app_config()


def _effective_buffer_minutes(buffer_minutes: Optional[int], app_config: AppConfig) -> int:
    """Require at least one extra reading, including with legacy user settings.

    Older installations may retain buffer_minutes=0 in their user-specific
    config.ini. Never let that setting silently bypass the safety buffer.
    """
    selected = app_config.buffer_minutes if buffer_minutes is None else buffer_minutes
    if selected < 0:
        raise ValueError("buffer_minutes must be zero or greater.")
    return max(1, selected)
