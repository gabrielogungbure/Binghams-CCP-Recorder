"""Convert timestamped temperature data into an Excel workbook.

The input data is expected to contain two columns:
1. A timestamp such as ``Wed May 13 2026 06:47:26.7800``.
2. A temperature value in degrees Celsius to 1 dp.
"""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Dict, Mapping, Optional, Sequence, Set, Tuple, Union

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import range_boundaries
from openpyxl.worksheet.worksheet import Worksheet

from app_config import AppConfig, load_app_config
from pasteurisation_assessment import (
    RUN_STATUS_COMPLETE,
    RUN_STATUS_INCOMPLETE,
    assess_runs,
    format_temperature_label,
    run_status,
    )
from temperature_data import prepare_temperature_data
from temperature_schema import PASTEURISATION_COLUMN, TEMPERATURE_COLUMN, TIME_COLUMN


PathLike = Union[str, Path]

__all__ = [
    "TIME_COLUMN",
    "TEMPERATURE_COLUMN",
    "PASTEURISATION_COLUMN",
    "RUN_STATUS_COMPLETE",
    "RUN_STATUS_INCOMPLETE",
    "save_workbook",
    ]

TIME_COLUMN_INDEX = 1
TEMPERATURE_COLUMN_INDEX = 2
ANNOTATION_COLUMN_INDEX = 3
WORKBOOK_COLUMN_COUNT = 3
DATA_START_ROW = 6
HEADER_ROW = 5
REQUIREMENTS_ROW = 3
SUMMARY_INCOMPLETE_ROW_OFFSET = 1
SUMMARY_SIGN_OFF_ROW_OFFSET = 2
SUMMARY_SPACER_ROW_OFFSET = 3
SUMMARY_POSITION_OFFSETS = (0, SUMMARY_INCOMPLETE_ROW_OFFSET, SUMMARY_SIGN_OFF_ROW_OFFSET, SUMMARY_SPACER_ROW_OFFSET)
TITLE_RANGE = "A1:C1"
REQUIREMENTS_RANGE = "A3:C3"
TITLE_CELL = "A1"
REQUIREMENTS_CELL = "A3"
TIME_HEADER_CELL = "A5"
TEMPERATURE_HEADER_CELL = "B5"
ANNOTATION_HEADER_CELL = "C5"
REQUIREMENTS_ROW_HEIGHT_PADDING = 6.0
REQUIREMENTS_ROW_LINE_HEIGHT_MULTIPLIER = 1.25
REQUIREMENTS_ROW_CHARACTER_PADDING = 2


def save_workbook(
    data_frame: pd.DataFrame,
    output_path: PathLike,
    *,
    sheet_name: Optional[str] = None,
    buffer_minutes: Optional[int] = None,
    hide_non_highlight_rows: Optional[bool] = None,
    app_config: Optional[AppConfig] = None,
    ) -> None:
    """Save a formatted workbook from a temperature DataFrame.

    Args:
        data_frame: DataFrame containing time and temperature readings.
        output_path: Destination path for the Excel file.
        sheet_name: Name of the worksheet in the Excel workbook.
        buffer_minutes: Optional extra one-minute readings required beyond the
            listed pasteurisation hold time.
        hide_non_highlight_rows: Hide rows that are not headers, red text, or
            context rows around highlighted runs.

    Raises:
        ValueError: If the DataFrame is missing a required column.
    """
    config = _app_config_or_default(app_config)
    hide_rows = (
        config.hide_non_highlight_rows_by_default
        if hide_non_highlight_rows is None
        else hide_non_highlight_rows
        )
    prepared_data = prepare_temperature_data(data_frame, app_config=config)
    runs = assess_runs(prepared_data, buffer_minutes=buffer_minutes, app_config=config)

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = sheet_name or config.sheet_name

    _write_temperature_sheet(
        worksheet,
        prepared_data,
        runs,
        config,
        title=config.workbook_title,
        requirements=config.workbook_requirements,
        hide_non_highlight_rows=hide_rows,
        )

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(output_path)


def _write_temperature_sheet(
    worksheet: Worksheet,
    data_frame: pd.DataFrame,
    runs: Sequence[Dict[str, object]],
    app_config: AppConfig,
    *,
    title: str,
    requirements: str,
    hide_non_highlight_rows: bool,
    ) -> None:
    """Populate and format the worksheet to match the example workbook."""
    worksheet.merge_cells(TITLE_RANGE)
    worksheet.merge_cells(REQUIREMENTS_RANGE)

    worksheet[TITLE_CELL] = title
    worksheet[REQUIREMENTS_CELL] = requirements
    worksheet.cell(row=HEADER_ROW, column=TIME_COLUMN_INDEX, value=TIME_COLUMN)
    worksheet.cell(row=HEADER_ROW, column=TEMPERATURE_COLUMN_INDEX, value=TEMPERATURE_COLUMN)

    annotations = _run_annotations_by_position(runs)
    highlighted_positions = _collect_highlighted_positions(runs)

    for position, row in data_frame.iterrows():
        worksheet_row = DATA_START_ROW + position
        worksheet.cell(
            row=worksheet_row,
            column=TIME_COLUMN_INDEX,
            value=_format_timestamp_for_excel(row[TIME_COLUMN], app_config),
            )
        worksheet.cell(row=worksheet_row, column=TEMPERATURE_COLUMN_INDEX, value=float(row[TEMPERATURE_COLUMN]))

        annotation = annotations.get(position)
        if annotation:
            worksheet.cell(row=worksheet_row, column=ANNOTATION_COLUMN_INDEX, value=annotation)

    _write_summary(worksheet, runs)
    _apply_example_formatting(worksheet, len(data_frame), annotations, highlighted_positions, app_config)
    if hide_non_highlight_rows:
        _apply_hidden_row_mode(worksheet, len(data_frame), runs, annotations, highlighted_positions, app_config)


def _write_summary(worksheet: Worksheet, runs: Sequence[Dict[str, object]]) -> None:
    """Write the completion summary where the example workbook places it."""
    summary_values = {
        DATA_START_ROW: f"Complete: {sum(run_status(run) == RUN_STATUS_COMPLETE for run in runs)}",
        DATA_START_ROW + SUMMARY_INCOMPLETE_ROW_OFFSET: (
            f"Incomplete: {sum(run_status(run) == RUN_STATUS_INCOMPLETE for run in runs)}"
            ),
        DATA_START_ROW + SUMMARY_SIGN_OFF_ROW_OFFSET: "Sign-off: ",
        }

    for worksheet_row, value in summary_values.items():
        worksheet.cell(row=worksheet_row, column=ANNOTATION_COLUMN_INDEX, value=value)


def _apply_example_formatting(
    worksheet: Worksheet,
    data_row_count: int,
    annotations: Dict[int, str],
    highlighted_positions: Set[int],
    app_config: AppConfig,
    ) -> None:
    """Apply the workbook styles visible in the example spreadsheet."""
    max_row = _workbook_max_row(data_row_count, annotations)
    base_font, title_font, requirements_font, red_font = _build_fonts(app_config)
    medium_side = Side(style="medium", color=app_config.border_colour)
    thin_side = Side(style="thin", color=app_config.border_colour)

    _apply_sheet_dimensions(worksheet, app_config)
    _apply_base_font(worksheet, base_font, max_row)
    _format_temperature_cells(worksheet, data_row_count, app_config)
    _format_title_and_requirements(worksheet, title_font, requirements_font, medium_side, thin_side)
    _format_headers(worksheet)
    _format_run_highlights(worksheet, annotations, highlighted_positions, red_font)
    _format_summary_flags(worksheet, red_font)


def _workbook_max_row(data_row_count: int, annotations: Dict[int, str]) -> int:
    """Return the last worksheet row populated by data, annotations, or summary."""
    return max(
        DATA_START_ROW + data_row_count - 1,
        DATA_START_ROW + SUMMARY_SPACER_ROW_OFFSET,
        DATA_START_ROW + max(annotations, default=0),
        )


def _apply_hidden_row_mode(
    worksheet: Worksheet,
    data_row_count: int,
    runs: Sequence[Dict[str, object]],
    annotations: Dict[int, str],
    highlighted_positions: Set[int],
    app_config: AppConfig,
    ) -> None:
    """Hide non-essential rows while preserving headers and red text rows."""
    max_row = _workbook_max_row(data_row_count, annotations)
    visible_rows = _hidden_mode_visible_rows(
        max_row,
        data_row_count,
        runs,
        annotations,
        highlighted_positions,
        app_config,
        )
    for worksheet_row in range(1, max_row + 1):
        worksheet.row_dimensions[worksheet_row].hidden = worksheet_row not in visible_rows


def _hidden_mode_visible_rows(
    max_row: int,
    data_row_count: int,
    runs: Sequence[Dict[str, object]],
    annotations: Dict[int, str],
    highlighted_positions: Set[int],
    app_config: AppConfig,
    ) -> Set[int]:
    """Return rows that must remain visible in hidden-row workbooks."""
    top_visible_rows = max(0, app_config.hidden_rows_top_visible_rows)
    visible_rows = set(range(1, min(max_row, top_visible_rows) + 1))
    visible_rows.update(_red_text_rows(annotations, highlighted_positions))
    visible_rows.update(_context_rows_for_runs(data_row_count, runs, app_config))
    return {
        worksheet_row for worksheet_row in visible_rows
        if 1 <= worksheet_row <= max_row
        }


def _red_text_rows(annotations: Dict[int, str], highlighted_positions: Set[int]) -> Set[int]:
    """Return rows that receive red font formatting."""
    rows = {
        DATA_START_ROW,
        DATA_START_ROW + SUMMARY_INCOMPLETE_ROW_OFFSET,
        DATA_START_ROW + SUMMARY_SIGN_OFF_ROW_OFFSET,
        }
    rows.update(DATA_START_ROW + position for position in highlighted_positions)
    rows.update(DATA_START_ROW + position for position in annotations)
    return rows


def _context_rows_for_runs(data_row_count: int, runs: Sequence[Dict[str, object]], app_config: AppConfig) -> Set[int]:
    """Return unhighlighted rows kept around runs for readability."""
    context_rows = max(0, app_config.hidden_rows_context_rows)
    visible_rows: Set[int] = set()
    if context_rows == 0:
        return visible_rows

    for run in runs:
        positions = tuple(int(position) for position in run["highlight_positions"])
        if not positions:
            positions = (int(run["annotation_position"]),)

        first_position = min(positions)
        last_position = max(positions)
        for position in range(
            first_position - context_rows,
            first_position,
            ):
            if 0 <= position < data_row_count:
                visible_rows.add(DATA_START_ROW + position)

        for position in range(
            last_position + 1,
            last_position + context_rows + 1,
            ):
            if 0 <= position < data_row_count:
                visible_rows.add(DATA_START_ROW + position)

    return visible_rows


def _build_fonts(app_config: AppConfig) -> Tuple[Font, Font, Font, Font]:
    """Build reusable workbook fonts."""
    base_font = Font(name=app_config.base_font_name, size=app_config.base_font_size)
    title_font = Font(name=app_config.base_font_name, size=app_config.title_font_size, bold=True)
    requirements_font = Font(name=app_config.base_font_name, size=app_config.requirements_font_size)
    red_font = Font(name=app_config.base_font_name, size=app_config.base_font_size, color=app_config.red_text_colour)
    return base_font, title_font, requirements_font, red_font


def _apply_sheet_dimensions(worksheet: Worksheet, app_config: AppConfig) -> None:
    """Apply worksheet dimensions from the example workbook."""
    worksheet.column_dimensions["A"].width = app_config.time_column_width
    worksheet.column_dimensions["B"].width = app_config.temperature_column_width
    worksheet.column_dimensions["C"].width = app_config.annotation_column_width
    worksheet.row_dimensions[REQUIREMENTS_ROW].height = _requirements_row_height(worksheet, app_config)


def _requirements_row_height(worksheet: Worksheet, app_config: AppConfig) -> float:
    """Estimate the row 3 height needed for the wrapped requirements text."""
    requirements_text = str(worksheet[REQUIREMENTS_CELL].value or "")
    available_character_width = max(
        1,
        int(
            app_config.time_column_width
            + app_config.temperature_column_width
            + app_config.annotation_column_width
            - REQUIREMENTS_ROW_CHARACTER_PADDING
            ),
        )
    wrapped_line_count = _wrapped_line_count(requirements_text, available_character_width)
    auto_height = (
        wrapped_line_count
        * app_config.requirements_font_size
        * REQUIREMENTS_ROW_LINE_HEIGHT_MULTIPLIER
        + REQUIREMENTS_ROW_HEIGHT_PADDING
        )
    return max(app_config.requirements_row_height, auto_height)


def _wrapped_line_count(text: str, available_character_width: int) -> int:
    """Return the number of display lines after wrapping text."""
    line_count = 0
    for logical_line in text.splitlines() or [""]:
        if not logical_line:
            line_count += 1
            continue

        wrapped_lines = textwrap.wrap(
            logical_line,
            width=available_character_width,
            break_long_words=True,
            break_on_hyphens=False,
            )
        line_count += max(1, len(wrapped_lines))

    return line_count


def _apply_base_font(worksheet: Worksheet, base_font: Font, max_row: int) -> None:
    """Apply the default font across the populated worksheet area."""
    for row in worksheet.iter_rows(
        min_row=1,
        max_row=max_row,
        max_col=WORKBOOK_COLUMN_COUNT,
        ):
        for cell in row:
            cell.font = base_font


def _format_temperature_cells(worksheet: Worksheet, data_row_count: int, app_config: AppConfig) -> None:
    """Format all temperature readings to one decimal place."""
    for worksheet_row in range(DATA_START_ROW, DATA_START_ROW + data_row_count):
        temperature_cell = worksheet.cell(row=worksheet_row, column=TEMPERATURE_COLUMN_INDEX)
        temperature_cell.number_format = app_config.temperature_number_format


def _format_title_and_requirements(
    worksheet: Worksheet,
    title_font: Font,
    requirements_font: Font,
    medium_side: Side,
    thin_side: Side,
    ) -> None:
    """Format the title and requirements blocks."""
    worksheet[TITLE_CELL].font = title_font
    worksheet[TITLE_CELL].alignment = Alignment(horizontal="center", vertical="center")
    _apply_outer_border(worksheet, TITLE_RANGE, medium_side)

    worksheet[REQUIREMENTS_CELL].font = requirements_font
    worksheet[REQUIREMENTS_CELL].alignment = Alignment(horizontal="center", vertical="top", wrap_text=True)
    _apply_outer_border(worksheet, REQUIREMENTS_RANGE, thin_side)


def _format_headers(worksheet: Worksheet) -> None:
    """Format workbook header cells."""
    worksheet[TIME_HEADER_CELL].alignment = Alignment(horizontal="center", vertical="center")
    worksheet[TEMPERATURE_HEADER_CELL].alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    worksheet[ANNOTATION_HEADER_CELL].alignment = Alignment(wrap_text=True)


def _format_run_highlights(
    worksheet: Worksheet,
    annotations: Dict[int, str],
    highlighted_positions: Set[int],
    red_font: Font,
    ) -> None:
    """Apply red text to qualifying temperatures and run annotations."""
    for position in highlighted_positions:
        worksheet.cell(row=DATA_START_ROW + position, column=TEMPERATURE_COLUMN_INDEX).font = red_font

    for position in annotations:
        worksheet.cell(row=DATA_START_ROW + position, column=ANNOTATION_COLUMN_INDEX).font = red_font


def _format_summary_flags(worksheet: Worksheet, red_font: Font) -> None:
    """Apply red text to the summary flag cells."""
    summary_rows = (
        DATA_START_ROW,
        DATA_START_ROW + SUMMARY_INCOMPLETE_ROW_OFFSET,
        DATA_START_ROW + SUMMARY_SIGN_OFF_ROW_OFFSET,
        )
    for worksheet_row in summary_rows:
        cell = worksheet.cell(row=worksheet_row, column=ANNOTATION_COLUMN_INDEX)
        if cell.value:
            cell.font = red_font


def _apply_outer_border(worksheet: Worksheet, cell_range: str, side: Side) -> None:
    """Apply a border around the outside of a rectangular range."""
    min_col, min_row, max_col, max_row = range_boundaries(cell_range)

    for row in range(min_row, max_row + 1):
        for column in range(min_col, max_col + 1):
            worksheet.cell(row=row, column=column).border = Border(
                left=side if column == min_col else Side(style=None),
                right=side if column == max_col else Side(style=None),
                top=side if row == min_row else Side(style=None),
                bottom=side if row == max_row else Side(style=None),
                )


def _collect_highlighted_positions(runs: Sequence[Dict[str, object]]) -> Set[int]:
    """Return all row positions that should have red temperature values."""
    highlighted_positions: Set[int] = set()
    for run in runs:
        highlighted_positions.update(run["highlight_positions"])
    return highlighted_positions


def _run_annotations_by_position(runs: Sequence[Dict[str, object]]) -> Dict[int, str]:
    """Place run labels without covering summary labels."""
    annotations: Dict[int, str] = {}
    used_positions = set(SUMMARY_POSITION_OFFSETS)

    for run in runs:
        position = int(run["annotation_position"])
        while position in used_positions:
            position += 1

        annotations[position] = _spreadsheet_run_annotation(run)
        used_positions.add(position)

    return annotations


def _spreadsheet_run_annotation(run: Mapping[str, object]) -> str:
    """Return compact run text for the workbook annotation column."""
    run_number = int(run["number"])
    if run_status(run) == RUN_STATUS_COMPLETE:
        criterion = run.get("criterion")
        if isinstance(criterion, Mapping):
            temperature_label = format_temperature_label(float(criterion["temperature_celsius"]))
            return f"Run {run_number}: {temperature_label}\N{DEGREE SIGN}C for {criterion['hold_minutes']} mins"

    return f"Run {run_number}: Incomplete."


def _format_timestamp_for_excel(value: pd.Timestamp, app_config: AppConfig) -> str:
    """Format timestamps for the workbook with milliseconds."""
    timestamp = pd.Timestamp(value)
    formatted_timestamp = timestamp.strftime(app_config.timestamp_display_format)
    if not app_config.include_milliseconds:
        return formatted_timestamp

    milliseconds = timestamp.microsecond // 1000
    return f"{formatted_timestamp}.{milliseconds:03d}"


def _app_config_or_default(app_config: Optional[AppConfig]) -> AppConfig:
    """Return the provided config or the current config file values."""
    return app_config or load_app_config()
