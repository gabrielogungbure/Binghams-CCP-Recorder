"""Application configuration loading and editing helpers."""

from __future__ import annotations

import os
import sys
from configparser import ConfigParser
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional, Tuple


def _application_directory() -> Path:
    """Return the source directory, or the installed executable directory."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent

    return Path(__file__).resolve().parent


APP_NAME = "Binghams CCP Recorder"
PROJECT_DIRECTORY = _application_directory()
LEGACY_CONFIG_PATH = PROJECT_DIRECTORY / "config.ini"

CSV_SEPARATOR_VALUES = {
    "Tab": "\t",
    "Comma": ",",
    "Semicolon": ";",
    }

COMMON_TIMESTAMP_INPUT_FALLBACK_FORMATS = ("%m-%d-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S")

CONFIG_DEFAULTS = {
    "Paths": {
        "raw_dat_directory": "data/raw_usb",
        "output_directory": "spreadsheets",
        },
    "Output": {
        "output_filename_template": "Pasteurisation - {date:%Y-%m-%d}.xlsx",
        "skip_existing_workbooks": "true",
        "open_output_directory_after_conversion": "true",
        "hide_non_highlight_rows_by_default": "true",
        },
    "DAT": {
        "channel_file": "P000001.dat",
        },
    "Time": {
        "manual_offset_hours": "0",
        "manual_offset_enabled_by_default": "false",
        },
    "CSV": {
        "default_separator": "Tab",
        },
    "GUI": {
        "window_title": "Binghams CCP Recorder",
        "window_size": "820x680",
        "window_min_width": "720",
        "window_min_height": "640",
        "csv_text_height": "4",
        "results_text_height": "8",
        },
    "Pasteurisation": {
        "temperature_hold_times": "86:28, 87:22, 88:17, 89:13, 90:10",
        },
    "Workbook": {
        "sheet_name": "Pasteurisation Record",
        "workbook_title": "Pasteurising Oven Temperature Record  CCP  2 ",
        "requirements_intro": (
            "Requirements: the core temperature of the critical control pack "
            "must satisfy at least one of the configured time/temperature "
            "criteria for each run:"
            ),
        "timestamp_input_format": "%a %b %d %Y %H:%M:%S.%f",
        "timestamp_input_fallback_formats": ", ".join(COMMON_TIMESTAMP_INPUT_FALLBACK_FORMATS),
        "timestamp_display_format": "%a %b %d %Y %H:%M:%S",
        "include_milliseconds": "true",
        "temperature_number_format": "0.0",
        "temperature_assessment_decimals": "1",
        "buffer_minutes": "1",
        "time_column_width": "29.0",
        "temperature_column_width": "16.6640625",
        "annotation_column_width": "20.83203125",
        "requirements_row_height": "60.0",
        "hidden_rows_top_visible_rows": "8",
        "hidden_rows_context_rows": "1",
        "base_font_name": "Aptos Narrow",
        "base_font_size": "11",
        "title_font_size": "14",
        "requirements_font_size": "14",
        "red_text_colour": "FFFF0000",
        "border_colour": "FF000000",
        },
    }


LEGACY_WORKBOOK_CONFIG_OPTIONS = {
    "red_text_color": "red_text_colour",
    "border_color": "border_colour",
    }


GUI_TEXT_WINDOW_PREVIOUS_DEFAULTS = (
    {
        "window_size": "820x620",
        "window_min_height": "560",
        "csv_text_height": "8",
        "results_text_height": "14",
        },
    {
        "window_size": "820x860",
        "window_min_height": "760",
        "csv_text_height": "8",
        "results_text_height": "28",
        },
    {
        "window_size": "820x560",
        "window_min_height": "520",
        "csv_text_height": "4",
        "results_text_height": "8",
        },
    )


def _preferred_config_path() -> Path:
    """Return the platform-appropriate user config path."""
    config_directory = os.environ.get("PASTEURISATION_CONFIG_DIR")
    if config_directory:
        return Path(config_directory).expanduser() / "config.ini"

    if sys.platform.startswith("win"):
        base_directory = os.environ.get("APPDATA")
        if base_directory:
            return Path(base_directory) / APP_NAME / "config.ini"
        return Path.home() / "AppData" / "Roaming" / APP_NAME / "config.ini"

    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME / "config.ini"

    base_directory = os.environ.get("XDG_CONFIG_HOME")
    if base_directory:
        return Path(base_directory) / APP_NAME / "config.ini"

    return Path.home() / ".config" / APP_NAME / "config.ini"


def _select_config_path() -> Path:
    """Return a writable config path, falling back to the project copy."""
    preferred_path = _preferred_config_path()
    try:
        preferred_path.parent.mkdir(parents=True, exist_ok=True)
        _check_config_path_is_writable(preferred_path)
    except OSError:
        return LEGACY_CONFIG_PATH

    return preferred_path


def _check_config_path_is_writable(config_path: Path) -> None:
    """Raise OSError if a config path cannot be written."""
    if config_path.exists():
        with config_path.open("a", encoding="utf-8"):
            return

    test_path = config_path.with_name(f".{config_path.name}.write-test")
    try:
        with test_path.open("w", encoding="utf-8"):
            pass
    finally:
        test_path.unlink(missing_ok=True)


CONFIG_PATH = _select_config_path()


@dataclass(frozen=True)
class ConfigField:
    """One editable config field for the defaults editor."""

    section: str
    option: str
    label: str
    kind: str = "entry"
    choices: Tuple[str, ...] = ()
    browse: Optional[str] = None
    height: int = 1


@dataclass(frozen=True)
class AppConfig:
    """Parsed application configuration."""

    raw_dat_directory: Path
    output_directory: Path
    output_filename_template: str
    dat_channel_file: Optional[str]
    manual_time_offset_hours: float
    manual_time_offset_enabled_by_default: bool
    skip_existing_workbooks: bool
    csv_separator_label: str
    csv_separator: str
    open_output_directory_after_conversion: bool
    hide_non_highlight_rows_by_default: bool
    window_title: str
    window_size: str
    window_min_width: int
    window_min_height: int
    csv_text_height: int
    results_text_height: int
    sheet_name: str
    workbook_title: str
    workbook_requirements: str
    timestamp_input_format: str
    timestamp_input_fallback_formats: Tuple[str, ...]
    timestamp_display_format: str
    include_milliseconds: bool
    temperature_number_format: str
    temperature_assessment_decimals: int
    pasteurisation_criteria: Tuple[Dict[str, object], ...]
    buffer_minutes: int
    time_column_width: float
    temperature_column_width: float
    annotation_column_width: float
    requirements_row_height: float
    hidden_rows_top_visible_rows: int
    hidden_rows_context_rows: int
    base_font_name: str
    base_font_size: int
    title_font_size: int
    requirements_font_size: int
    red_text_colour: str
    border_colour: str


CONFIG_FIELDS: Tuple[ConfigField, ...] = (
    ConfigField("Paths", "raw_dat_directory", "Default DAT directory", browse="directory"),
    ConfigField("Paths", "output_directory", "Default spreadsheet save folder", browse="directory"),
    ConfigField(
        "Output",
        "hide_non_highlight_rows_by_default",
        "Hide non-highlighted rows by default",
        kind="bool",
        choices=("true", "false"),
        ),
    ConfigField(
        "Output",
        "open_output_directory_after_conversion",
        "Open save folder after conversion",
        kind="bool",
        choices=("true", "false"),
        ),
    ConfigField("Time", "manual_offset_hours", "Recorder clock correction (hours, e.g. -1)"),
    ConfigField(
        "Time",
        "manual_offset_enabled_by_default",
        "Apply recorder clock correction by default",
        kind="bool",
        choices=("true", "false"),
        ),
    )


def load_app_config() -> AppConfig:
    """Load the application configuration, creating defaults if needed."""
    parser = read_config_parser()
    return _app_config_from_parser(parser)


def read_config_parser() -> ConfigParser:
    """Read config.ini over the built-in defaults."""
    ensure_config_file()
    parser = _default_config_parser()
    parser.read(CONFIG_PATH, encoding="utf-8")
    return parser


def editable_config_values() -> Dict[Tuple[str, str], str]:
    """Return current editable config values keyed by section and option."""
    parser = read_config_parser()
    values: Dict[Tuple[str, str], str] = {}
    for field in CONFIG_FIELDS:
        values[(field.section, field.option)] = parser.get(field.section, field.option)
    return values


def save_config_values(values: Dict[Tuple[str, str], str]) -> AppConfig:
    """Validate and save edited config values."""
    parser = read_config_parser()
    for section, option in values:
        if not parser.has_section(section):
            parser.add_section(section)
        parser.set(section, option, values[(section, option)])

    app_config = _app_config_from_parser(parser)
    _write_config_parser(parser)

    return app_config


def ensure_config_file() -> None:
    """Create config.ini with defaults when it does not exist."""
    if (
        CONFIG_PATH.exists()
        and _config_file_has_required_options(CONFIG_PATH)
        and not _config_file_needs_default_upgrade(CONFIG_PATH)
        ):
        return

    parser = _config_parser_from_existing()
    _write_config_parser(parser)


def output_file_name(template: str, run_date: date) -> str:
    """Format the output workbook filename for a run date."""
    if "{date" not in template:
        raise ValueError("Output filename template must include {date}.")

    file_name = template.format(date=run_date)
    if not file_name.strip():
        raise ValueError("Output filename template produced an empty name.")

    return file_name


def resolve_config_path(value: str) -> Path:
    """Resolve user config paths relative to the project directory."""
    path = Path(value).expanduser()
    if path.is_absolute():
        return path

    return PROJECT_DIRECTORY / path


def _app_config_from_parser(parser: ConfigParser) -> AppConfig:
    """Build a typed AppConfig from a parser."""
    pasteurisation_criteria = _parse_criteria(parser.get("Pasteurisation", "temperature_hold_times"))
    output_filename_template = parser.get("Output", "output_filename_template")
    _validate_output_filename_template(output_filename_template)

    skip_existing_workbooks = parser.getboolean("Output", "skip_existing_workbooks")
    if not skip_existing_workbooks:
        raise ValueError(
            "Output skip_existing_workbooks must remain true to prevent "
            "signed-off documents being overwritten."
            )

    csv_separator_label = _normalise_csv_separator_label(parser.get("CSV", "default_separator"))

    return AppConfig(
        raw_dat_directory=resolve_config_path(parser.get("Paths", "raw_dat_directory")),
        output_directory=resolve_config_path(parser.get("Paths", "output_directory")),
        output_filename_template=output_filename_template,
        dat_channel_file=_optional_text(parser.get("DAT", "channel_file")),
        manual_time_offset_hours=parser.getfloat("Time", "manual_offset_hours"),
        manual_time_offset_enabled_by_default=parser.getboolean("Time", "manual_offset_enabled_by_default"),
        skip_existing_workbooks=skip_existing_workbooks,
        csv_separator_label=csv_separator_label,
        csv_separator=CSV_SEPARATOR_VALUES[csv_separator_label],
        open_output_directory_after_conversion=parser.getboolean("Output", "open_output_directory_after_conversion"),
        hide_non_highlight_rows_by_default=parser.getboolean("Output", "hide_non_highlight_rows_by_default"),
        window_title=parser.get("GUI", "window_title"),
        window_size=parser.get("GUI", "window_size"),
        window_min_width=parser.getint("GUI", "window_min_width"),
        window_min_height=parser.getint("GUI", "window_min_height"),
        csv_text_height=parser.getint("GUI", "csv_text_height"),
        results_text_height=parser.getint("GUI", "results_text_height"),
        sheet_name=parser.get("Workbook", "sheet_name"),
        workbook_title=parser.get("Workbook", "workbook_title"),
        workbook_requirements=_build_workbook_requirements(
            parser.get("Workbook", "requirements_intro"),
            pasteurisation_criteria,
            ),
        timestamp_input_format=parser.get("Workbook", "timestamp_input_format"),
        timestamp_input_fallback_formats=_timestamp_fallback_formats(
            parser.get("Workbook", "timestamp_input_fallback_formats"),
            ),
        timestamp_display_format=parser.get("Workbook", "timestamp_display_format"),
        include_milliseconds=parser.getboolean("Workbook", "include_milliseconds"),
        temperature_number_format=parser.get("Workbook", "temperature_number_format"),
        temperature_assessment_decimals=parser.getint("Workbook", "temperature_assessment_decimals"),
        pasteurisation_criteria=pasteurisation_criteria,
        buffer_minutes=max(1, parser.getint("Workbook", "buffer_minutes")),
        time_column_width=parser.getfloat("Workbook", "time_column_width"),
        temperature_column_width=parser.getfloat("Workbook", "temperature_column_width"),
        annotation_column_width=parser.getfloat("Workbook", "annotation_column_width"),
        requirements_row_height=parser.getfloat("Workbook", "requirements_row_height"),
        hidden_rows_top_visible_rows=parser.getint("Workbook", "hidden_rows_top_visible_rows"),
        hidden_rows_context_rows=parser.getint("Workbook", "hidden_rows_context_rows"),
        base_font_name=parser.get("Workbook", "base_font_name"),
        base_font_size=parser.getint("Workbook", "base_font_size"),
        title_font_size=parser.getint("Workbook", "title_font_size"),
        requirements_font_size=parser.getint("Workbook", "requirements_font_size"),
        red_text_colour=parser.get("Workbook", "red_text_colour"),
        border_colour=parser.get("Workbook", "border_colour"),
        )


def _normalise_csv_separator_label(value: str) -> str:
    """Return a configured separator label using the canonical case."""
    cleaned_value = value.strip()
    for label in CSV_SEPARATOR_VALUES:
        if cleaned_value.lower() == label.lower():
            return label

    raise ValueError("CSV default_separator must be Tab, Comma, or Semicolon.")


def _optional_text(value: str) -> Optional[str]:
    """Return non-empty text or None."""
    cleaned_value = value.strip()
    if not cleaned_value:
        return None

    return cleaned_value


def _parse_criteria(criteria_text: str) -> Tuple[Dict[str, object], ...]:
    """Parse configured temperature hold times such as '86:28, 87:22'."""
    criteria: List[Dict[str, object]] = []
    for item in criteria_text.replace("\n", ",").split(","):
        cleaned_item = item.strip()
        if not cleaned_item:
            continue

        temperature_text, separator, minutes_text = cleaned_item.partition(":")
        if separator != ":":
            raise ValueError("Pasteurisation temperature_hold_times must use temperature:minutes pairs.")
        criteria.append(
            {
                "temperature_celsius": float(temperature_text.strip()),
                "hold_minutes": int(minutes_text.strip()),
                }
            )

    if not criteria:
        raise ValueError("At least one pasteurisation criterion is required.")

    return tuple(sorted(criteria, key=lambda criterion: criterion["temperature_celsius"]))


def _build_workbook_requirements(intro: str, criteria: Tuple[Dict[str, object], ...]) -> str:
    """Build workbook requirements text from configured criteria."""
    lines = [intro.strip()]
    labels = [_criterion_requirement_label(criterion) for criterion in criteria]
    for index in range(0, len(labels), 2):
        lines.append("           ".join(labels[index:index + 2]))

    return "\n".join(lines)


def _criterion_requirement_label(criterion: Dict[str, object]) -> str:
    """Return one criterion label for the workbook requirement header."""
    temperature = float(criterion["temperature_celsius"])
    if temperature.is_integer():
        temperature_text = str(int(temperature))
    else:
        temperature_text = str(temperature)

    return f"{temperature_text}°C for {criterion['hold_minutes']} mins"


def _parse_list(value: str) -> Tuple[str, ...]:
    """Parse a comma or newline separated config value."""
    return tuple(item.strip() for item in value.replace("\n", ",").split(",") if item.strip())


def _timestamp_fallback_formats(value: str) -> Tuple[str, ...]:
    """Return configured timestamp fallbacks plus built-in common formats."""
    formats = list(_parse_list(value))
    for timestamp_format in COMMON_TIMESTAMP_INPUT_FALLBACK_FORMATS:
        if timestamp_format not in formats:
            formats.append(timestamp_format)

    return tuple(formats)


def _default_config_parser() -> ConfigParser:
    """Build a parser populated with application defaults."""
    parser = ConfigParser(interpolation=None)
    parser.read_dict(CONFIG_DEFAULTS)
    return parser


def _config_parser_from_existing() -> ConfigParser:
    """Build a complete config parser, migrating known existing values."""
    parser = _default_config_parser()

    source_path = CONFIG_PATH if CONFIG_PATH.exists() else LEGACY_CONFIG_PATH
    if not source_path.exists():
        return parser

    existing_parser = ConfigParser(interpolation=None)
    existing_parser.read(source_path, encoding="utf-8")
    for section, options in CONFIG_DEFAULTS.items():
        for option in options:
            if existing_parser.has_option(section, option):
                parser.set(section, option, existing_parser.get(section, option))

    if (
        not existing_parser.has_option("Pasteurisation", "temperature_hold_times")
        and existing_parser.has_option("Workbook", "pasteurisation_criteria")
        ):
        parser.set(
            "Pasteurisation",
            "temperature_hold_times",
            existing_parser.get("Workbook", "pasteurisation_criteria"),
            )

    _migrate_legacy_workbook_options(parser, existing_parser)
    _upgrade_previous_gui_text_window_defaults(parser, existing_parser)

    return parser


def _migrate_legacy_workbook_options(parser: ConfigParser, existing_parser: ConfigParser) -> None:
    """Migrate old workbook option names into the current British spellings."""
    for legacy_option, current_option in LEGACY_WORKBOOK_CONFIG_OPTIONS.items():
        if existing_parser.has_option("Workbook", current_option):
            continue
        if existing_parser.has_option("Workbook", legacy_option):
            parser.set("Workbook", current_option, existing_parser.get("Workbook", legacy_option))


def _upgrade_previous_gui_text_window_defaults(parser: ConfigParser, existing_parser: ConfigParser) -> None:
    """Apply new GUI sizing when the config still has old built-in values."""
    previous_defaults = _matched_previous_gui_text_window_defaults(existing_parser)
    if previous_defaults is None:
        return

    for option in previous_defaults:
        parser.set("GUI", option, CONFIG_DEFAULTS["GUI"][option])


def _matched_previous_gui_text_window_defaults(parser: ConfigParser) -> Dict[str, str] | None:
    """Return the previous GUI defaults matched by the config, if any."""
    for previous_defaults in GUI_TEXT_WINDOW_PREVIOUS_DEFAULTS:
        if _uses_gui_text_window_defaults(parser, previous_defaults):
            return previous_defaults

    return None


def _uses_gui_text_window_defaults(parser: ConfigParser, defaults: Dict[str, str]) -> bool:
    """Return whether the GUI text area values match a default set."""
    for option, value in defaults.items():
        if not parser.has_option("GUI", option):
            return False
        if parser.get("GUI", option).strip() != value:
            return False

    return True


def _write_config_parser(parser: ConfigParser) -> None:
    """Write the complete config file to the selected location."""
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CONFIG_PATH.open("w", encoding="utf-8") as config_file:
        parser.write(config_file)


def _config_file_has_required_options(config_path: Path) -> bool:
    """Return whether a config file contains every supported option."""
    parser = ConfigParser(interpolation=None)
    parser.read(config_path, encoding="utf-8")

    if set(parser.sections()) != set(CONFIG_DEFAULTS):
        return False

    for section, options in CONFIG_DEFAULTS.items():
        if set(parser.options(section)) != set(options):
            return False

    return True


def _config_file_needs_default_upgrade(config_path: Path) -> bool:
    """Return whether a config file should receive non-editable defaults."""
    parser = ConfigParser(interpolation=None)
    parser.read(config_path, encoding="utf-8")
    return _matched_previous_gui_text_window_defaults(parser) is not None


def _validate_output_filename_template(template: str) -> None:
    """Validate the built-in output filename template is date-distinct."""
    first_name = output_file_name(template, date(2026, 1, 1))
    second_name = output_file_name(template, date(2026, 1, 2))
    if first_name == second_name:
        raise ValueError("Output filename template must produce one file per date.")
