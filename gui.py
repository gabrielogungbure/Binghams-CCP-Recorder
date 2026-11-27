"""Simple GUI for generating pasteurisation spreadsheets."""

from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
import ctypes
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Dict, Tuple

import pandas as pd

from app_config import (
    CONFIG_FIELDS,
    CSV_SEPARATOR_VALUES,
    ConfigField,
    editable_config_values,
    load_app_config,
    save_config_values,
    )
from conversion_service import (
    ConversionResult,
    convert_daily_data,
    daily_data_from_csv_text,
    daily_data_from_dat_directory,
    )
from dat_date_options import daily_data_for_label, dat_date_labels, load_dat_date_options
from dat_file_reader import apply_manual_time_offset


PADDING = 8
CSV_TAB_INDEX = 1
CSV_SEPARATORS = CSV_SEPARATOR_VALUES
DAT_DATE_ALL = "all"
DAT_DATE_SELECTED = "selected"
PROJECT_DIRECTORY = Path(__file__).resolve().parent
HEADER_LOGO_IMAGE_PATH = Path("assets") / "binghams_wide_logo.png"
APPLICATION_ICON_IMAGE_PATH = Path("assets") / "shu_menu_icon.png"
APPLICATION_ICON_ICO_PATH = Path("assets") / "shu_menu_icon.ico"
WINDOWS_APP_USER_MODEL_ID = "SheffieldHallamUniversity.BinghamsCCPRecorder"
WINDOWS_IMAGE_ICON = 1
WINDOWS_LOAD_FROM_FILE = 0x00000010
WINDOWS_SET_ICON_MESSAGE = 0x0080
WINDOWS_SMALL_ICON = 0
WINDOWS_BIG_ICON = 1
WINDOWS_SYSTEM_SMALL_ICON_WIDTH = 49
WINDOWS_SYSTEM_SMALL_ICON_HEIGHT = 50
WINDOWS_SYSTEM_BIG_ICON_WIDTH = 11
WINDOWS_SYSTEM_BIG_ICON_HEIGHT = 12


def _resource_path(relative_path: Path) -> Path:
    """Return a source or PyInstaller-bundled resource path."""
    bundle_directory = getattr(sys, "_MEIPASS", None)
    if bundle_directory:
        return Path(bundle_directory) / relative_path

    return PROJECT_DIRECTORY / relative_path


def _load_windows_icon(icon_path: Path, width: int, height: int) -> int:
    """Load a Windows icon handle from an ICO file."""
    load_image = ctypes.windll.user32.LoadImageW
    load_image.argtypes = [
        ctypes.c_void_p,
        ctypes.c_wchar_p,
        ctypes.c_uint,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
        ]
    load_image.restype = ctypes.c_void_p
    icon_handle = load_image(None, str(icon_path), WINDOWS_IMAGE_ICON, width, height, WINDOWS_LOAD_FROM_FILE)
    return int(icon_handle or 0)


def _set_windows_app_user_model_id() -> None:
    """Give Windows a stable app identity for taskbar icon grouping."""
    if not sys.platform.startswith("win"):
        return

    try:
        set_app_id = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
        set_app_id.argtypes = [ctypes.c_wchar_p]
        set_app_id.restype = ctypes.c_long
        set_app_id(WINDOWS_APP_USER_MODEL_ID)
    except (AttributeError, OSError):
        return


def _windows_toplevel_handle(root: tk.Tk) -> int:
    """Return the Windows handle that owns the title bar/taskbar icon."""
    window_id = int(root.winfo_id())
    get_parent = ctypes.windll.user32.GetParent
    get_parent.argtypes = [ctypes.c_void_p]
    get_parent.restype = ctypes.c_void_p
    parent_handle = get_parent(ctypes.c_void_p(window_id))
    return int(parent_handle or window_id)


def _set_windows_window_icon(window_id: int, icon_role: int, icon_handle: int) -> None:
    """Set one Windows icon role on a Tk window."""
    send_message = ctypes.windll.user32.SendMessageW
    send_message.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ]
    send_message.restype = ctypes.c_void_p
    send_message(
        ctypes.c_void_p(window_id),
        WINDOWS_SET_ICON_MESSAGE,
        ctypes.c_void_p(icon_role),
        ctypes.c_void_p(icon_handle),
        )


class PasteurisationConverterApp:
    """Tkinter application for converting CSV text or DAT files."""

    def __init__(self, root: tk.Tk) -> None:
        """Initialise the converter window."""
        _set_windows_app_user_model_id()
        self.root = root
        self.app_config = load_app_config()
        self.csv_separator = tk.StringVar(value=self.app_config.csv_separator_label)
        self.dat_directory = tk.StringVar(value=str(self.app_config.raw_dat_directory))
        self.output_directory = tk.StringVar(value=str(self.app_config.output_directory))
        self.hide_non_highlight_rows = tk.BooleanVar(value=self.app_config.hide_non_highlight_rows_by_default)
        self.open_output_directory_after_conversion = tk.BooleanVar(
            value=self.app_config.open_output_directory_after_conversion
            )
        self.apply_manual_time_offset = tk.BooleanVar(
            value=self.app_config.manual_time_offset_enabled_by_default
            )
        self.dat_date_mode = tk.StringVar(value=DAT_DATE_ALL)
        self.selected_dat_date = tk.StringVar()
        self.dat_date_status = tk.StringVar()
        self.status = tk.StringVar(value="Ready")
        self.generated_count = tk.StringVar(value="Generated: 0")
        self.skipped_count = tk.StringVar(value="Skipped: 0")
        self.incomplete_count = tk.StringVar(value="Incomplete: 0")
        self.no_run_count = tk.StringVar(value="No runs: 0")
        self.dat_daily_data: Dict[date, pd.DataFrame] = {}
        self.logo_image: tk.PhotoImage | None = None
        self.application_icon_image: tk.PhotoImage | None = None
        self.windows_icon_handles: list[int] = []

        self.source_tabs: ttk.Notebook
        self.dat_directory_entry: ttk.Entry
        self.csv_text: scrolledtext.ScrolledText
        self.results_text: scrolledtext.ScrolledText
        self.dat_date_frame: ttk.Frame
        self.dat_date_combobox: ttk.Combobox
        self.convert_button: ttk.Button

        self._build_window()

    def _build_window(self) -> None:
        """Build the window layout."""
        self._apply_window_config()
        self._load_brand_assets()

        main_frame = ttk.Frame(self.root, padding=PADDING)
        main_frame.grid(row=0, column=0, sticky="nsew")

        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(1, weight=1)
        main_frame.rowconfigure(3, weight=2)

        self._build_header(main_frame)
        self._build_input_tabs(main_frame)
        self._build_output_selector(main_frame)
        self._build_results_box(main_frame)
        self._build_command_bar(main_frame)
        self._fit_window_to_requested_layout()

    def _load_brand_assets(self) -> None:
        """Load optional GUI branding images."""
        self._load_header_logo()
        self._load_application_icon()
        self._apply_windows_application_icon()
        if sys.platform.startswith("win"):
            self.root.after(250, self._apply_windows_application_icon)

    def _load_header_logo(self) -> None:
        """Load the Binghams logo shown in the GUI header."""
        header_logo_path = _resource_path(HEADER_LOGO_IMAGE_PATH)
        if not header_logo_path.exists():
            return

        try:
            self.logo_image = tk.PhotoImage(file=str(header_logo_path))
        except tk.TclError:
            self.logo_image = None

    def _load_application_icon(self) -> None:
        """Load the SHU image used as the Tk application icon."""
        app_icon_path = _resource_path(APPLICATION_ICON_IMAGE_PATH)
        if not app_icon_path.exists():
            return

        try:
            self.application_icon_image = tk.PhotoImage(file=str(app_icon_path))
            self.root.iconphoto(True, self.application_icon_image)
        except tk.TclError:
            self.application_icon_image = None

    def _apply_windows_application_icon(self) -> None:
        """Use the SHU icon for the Windows application icon."""
        if not sys.platform.startswith("win"):
            return

        icon_path = _resource_path(APPLICATION_ICON_ICO_PATH)
        if not icon_path.exists():
            return

        try:
            self.root.iconbitmap(str(icon_path))
            self.root.iconbitmap(default=str(icon_path))
        except tk.TclError:
            pass

        try:
            self.root.update_idletasks()
            window_handle = _windows_toplevel_handle(self.root)
            small_icon = _load_windows_icon(
                icon_path,
                ctypes.windll.user32.GetSystemMetrics(WINDOWS_SYSTEM_SMALL_ICON_WIDTH),
                ctypes.windll.user32.GetSystemMetrics(WINDOWS_SYSTEM_SMALL_ICON_HEIGHT),
                )
            big_icon = _load_windows_icon(
                icon_path,
                ctypes.windll.user32.GetSystemMetrics(WINDOWS_SYSTEM_BIG_ICON_WIDTH),
                ctypes.windll.user32.GetSystemMetrics(WINDOWS_SYSTEM_BIG_ICON_HEIGHT),
                )
        except OSError:
            return

        if small_icon:
            try:
                _set_windows_window_icon(window_handle, WINDOWS_SMALL_ICON, small_icon)
                self.windows_icon_handles.append(small_icon)
            except OSError:
                pass

        if big_icon:
            try:
                _set_windows_window_icon(window_handle, WINDOWS_BIG_ICON, big_icon)
                self.windows_icon_handles.append(big_icon)
            except OSError:
                pass

    def _build_header(self, parent: ttk.Frame) -> None:
        """Build the compact branded window header."""
        ttk.Style(self.root).configure("AppTitle.TLabel", font=("Segoe UI", 14, "bold"))
        header_frame = ttk.Frame(parent)
        header_frame.grid(row=0, column=0, sticky="ew", pady=(0, PADDING))
        header_frame.columnconfigure(1, weight=1)

        if self.logo_image is not None:
            ttk.Label(header_frame, image=self.logo_image).grid(row=0, column=0, sticky="w", padx=(0, PADDING))

        ttk.Label(
            header_frame,
            text=self.app_config.window_title,
            style="AppTitle.TLabel",
        ).grid(row=0, column=1, sticky="w")

    def _build_input_tabs(self, parent: ttk.Frame) -> None:
        """Build tabbed DAT and CSV source inputs."""
        source_frame = ttk.LabelFrame(parent, text="Data source")
        source_frame.grid(row=1, column=0, sticky="nsew", pady=(0, PADDING))
        source_frame.columnconfigure(0, weight=1)
        source_frame.rowconfigure(0, weight=1)

        self.source_tabs = ttk.Notebook(source_frame)
        self.source_tabs.grid(row=0, column=0, sticky="nsew", padx=PADDING, pady=PADDING)

        dat_tab = ttk.Frame(self.source_tabs, padding=PADDING)
        csv_tab = ttk.Frame(self.source_tabs, padding=PADDING)

        self.source_tabs.add(dat_tab, text="DAT files")
        self.source_tabs.add(csv_tab, text="Pasted CSV")

        self._build_dat_input(dat_tab)
        self.csv_text = self._build_csv_input(csv_tab)

    def _build_csv_input(self, parent: ttk.Frame) -> scrolledtext.ScrolledText:
        """Build the pasted CSV input box."""
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        separator_frame = ttk.Frame(parent)
        separator_frame.grid(row=0, column=0, sticky="w", padx=PADDING, pady=(0, PADDING))

        ttk.Label(separator_frame, text="Separator").grid(row=0, column=0, sticky="w", padx=(0, PADDING))
        ttk.Combobox(
            separator_frame,
            textvariable=self.csv_separator,
            values=tuple(CSV_SEPARATORS),
            state="readonly",
            width=12,
        ).grid(row=0, column=1, sticky="w")

        csv_text = scrolledtext.ScrolledText(parent, height=self.app_config.csv_text_height, wrap=tk.NONE)
        csv_text.grid(row=1, column=0, sticky="nsew", padx=PADDING, pady=(0, PADDING))
        csv_text.update_idletasks()
        parent.rowconfigure(1, minsize=csv_text.winfo_reqheight())
        return csv_text

    def _build_dat_input(self, parent: ttk.Frame) -> None:
        """Build the DAT directory selector."""
        parent.columnconfigure(1, weight=1)

        ttk.Label(parent, text="Source folder").grid(row=0, column=0, sticky="w", padx=PADDING, pady=PADDING)
        self.dat_directory_entry = ttk.Entry(parent, textvariable=self.dat_directory)
        self.dat_directory_entry.grid(row=0, column=1, sticky="ew", padx=(0, PADDING), pady=PADDING)
        self.dat_directory_entry.bind("<FocusOut>", self._dat_directory_updated)
        self.dat_directory_entry.bind("<Return>", self._dat_directory_updated)
        ttk.Button(
            parent,
            text="Browse",
            command=self._select_dat_directory,
        ).grid(row=0, column=2, padx=(0, PADDING), pady=PADDING)

        ttk.Label(parent, text="Dates").grid(row=1, column=0, sticky="w", padx=PADDING, pady=(0, PADDING))
        mode_frame = ttk.Frame(parent)
        mode_frame.grid(row=1, column=1, columnspan=2, sticky="w", padx=(0, PADDING), pady=(0, PADDING))

        ttk.Radiobutton(
            mode_frame,
            text="All spreadsheets",
            variable=self.dat_date_mode,
            value=DAT_DATE_ALL,
            command=self._update_dat_date_mode,
        ).grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(
            mode_frame,
            text="Select date",
            variable=self.dat_date_mode,
            value=DAT_DATE_SELECTED,
            command=self._update_dat_date_mode,
        ).grid(row=0, column=1, sticky="w", padx=(PADDING, 0))

        self.dat_date_frame = ttk.Frame(parent)
        self.dat_date_frame.grid(row=2, column=1, columnspan=2, sticky="ew", padx=(0, PADDING), pady=(0, PADDING))
        self.dat_date_frame.columnconfigure(0, weight=1)
        self.dat_date_combobox = ttk.Combobox(
            self.dat_date_frame,
            textvariable=self.selected_dat_date,
            state="readonly",
            values=(),
            )
        self.dat_date_combobox.grid(row=0, column=0, sticky="ew")
        ttk.Label(
            self.dat_date_frame,
            textvariable=self.dat_date_status,
        ).grid(row=0, column=1, sticky="w", padx=(PADDING, 0))
        self.dat_date_frame.grid_remove()

    def _build_output_selector(self, parent: ttk.Frame) -> None:
        """Build the spreadsheet output directory selector."""
        output_frame = ttk.LabelFrame(parent, text="Spreadsheet output")
        output_frame.grid(row=2, column=0, sticky="ew", pady=(0, PADDING))
        output_frame.columnconfigure(1, weight=1)

        ttk.Label(output_frame, text="Save folder").grid(row=0, column=0, sticky="w", padx=PADDING, pady=PADDING)
        ttk.Entry(output_frame, textvariable=self.output_directory).grid(
            row=0,
            column=1,
            sticky="ew",
            padx=(0, PADDING),
            pady=PADDING,
            )
        ttk.Button(
            output_frame,
            text="Browse",
            command=self._select_output_directory,
        ).grid(row=0, column=2, padx=(0, PADDING), pady=PADDING)

        options_frame = ttk.Frame(output_frame)
        options_frame.grid(row=1, column=1, columnspan=2, sticky="w", padx=(0, PADDING), pady=(0, PADDING))
        ttk.Checkbutton(
            options_frame,
            text="Hide non-highlighted rows",
            variable=self.hide_non_highlight_rows,
        ).grid(row=0, column=0, sticky="w")
        ttk.Checkbutton(
            options_frame,
            text="Open save folder after conversion",
            variable=self.open_output_directory_after_conversion,
        ).grid(row=0, column=1, sticky="w", padx=(PADDING * 2, 0))
        self.time_offset_checkbox = ttk.Checkbutton(
            options_frame,
            text=self._time_offset_checkbox_label(),
            variable=self.apply_manual_time_offset,
            command=self._time_offset_toggled,
        )
        self.time_offset_checkbox.grid(row=1, column=0, columnspan=2, sticky="w", pady=(PADDING, 0))

    def _time_offset_checkbox_label(self) -> str:
        """Return the clock-correction checkbox label for the configured offset."""
        hours = self.app_config.manual_time_offset_hours
        if not hours:
            return "Adjust recorder clock (no offset configured)"
        return f"Adjust recorder clock ({hours:+g}h)"

    def _time_offset_toggled(self) -> None:
        """Refresh the DAT date list so it reflects the corrected dates."""
        if self.dat_date_mode.get() == DAT_DATE_SELECTED:
            self._refresh_dat_date_options()

    def _build_command_bar(self, parent: ttk.Frame) -> None:
        """Build the status and action buttons."""
        command_frame = ttk.Frame(parent)
        command_frame.grid(row=4, column=0, sticky="ew", pady=(PADDING, 0))
        command_frame.columnconfigure(1, weight=1)

        ttk.Button(
            command_frame,
            text="Edit Defaults",
            command=self._open_defaults_editor,
        ).grid(row=0, column=0, sticky="w")
        ttk.Label(command_frame, textvariable=self.status).grid(row=0, column=1, sticky="ew", padx=PADDING)

        self.convert_button = ttk.Button(command_frame, text="Convert", command=self._convert, width=14)
        self.convert_button.grid(row=0, column=2, sticky="e")

    def _build_results_box(self, parent: ttk.Frame) -> None:
        """Build the conversion results box."""
        results_frame = ttk.LabelFrame(parent, text="Conversion results")
        results_frame.grid(row=3, column=0, sticky="nsew")
        results_frame.columnconfigure(0, weight=1)
        results_frame.rowconfigure(1, weight=1)

        summary_frame = ttk.Frame(results_frame)
        summary_frame.grid(row=0, column=0, sticky="ew", padx=PADDING, pady=(PADDING, 0))
        for column in range(4):
            summary_frame.columnconfigure(column, weight=1)

        for column, variable in enumerate(
            (self.generated_count, self.skipped_count, self.incomplete_count, self.no_run_count)
            ):
            ttk.Label(summary_frame, textvariable=variable).grid(row=0, column=column, sticky="w")

        self.results_text = scrolledtext.ScrolledText(
            results_frame,
            height=self.app_config.results_text_height,
            wrap=tk.WORD,
            state=tk.DISABLED,
            )
        self.results_text.grid(row=1, column=0, sticky="nsew", padx=PADDING, pady=PADDING)
        self.results_text.update_idletasks()
        results_frame.rowconfigure(1, minsize=self.results_text.winfo_reqheight())

    def _select_dat_directory(self) -> None:
        """Prompt the user to select a DAT directory."""
        directory = filedialog.askdirectory(initialdir=self.dat_directory.get(), title="Select DAT directory")
        if directory:
            self.dat_directory.set(directory)
            if self.dat_date_mode.get() == DAT_DATE_SELECTED:
                self._refresh_dat_date_options()

    def _select_output_directory(self) -> None:
        """Prompt the user to select a spreadsheet output directory."""
        directory = filedialog.askdirectory(
            initialdir=self.output_directory.get(),
            title="Select spreadsheet save folder",
            )
        if directory:
            self.output_directory.set(directory)

    def _convert(self) -> None:
        """Convert the selected input source into spreadsheet files."""
        self._set_busy(True)
        self.status.set("Reading data source...")
        self._set_summary_counts(None)

        try:
            daily_data = self._load_daily_data()
            output_directory = self._output_directory()
            self.status.set("Saving spreadsheets...")
            self.root.update_idletasks()
            result = convert_daily_data(
                daily_data,
                output_directory,
                hide_non_highlight_rows=self.hide_non_highlight_rows.get(),
                app_config=self.app_config,
                )
        except Exception as error:
            self.status.set("Conversion failed.")
            self._set_summary_counts(None)
            self._set_results(f"Conversion failed:\n{error}")
            self._set_busy(False)
            messagebox.showerror("Conversion failed", str(error))
            return

        self.status.set("Conversion complete.")
        self._set_summary_counts(result)
        self._set_results(result.summary())
        self._set_busy(False)
        if self.open_output_directory_after_conversion.get():
            self._open_directory(output_directory)

    def _load_daily_data(self) -> Dict[date, pd.DataFrame]:
        """Load daily DataFrames from the active input source."""
        if self.source_tabs.index("current") == CSV_TAB_INDEX:
            csv_text = self.csv_text.get("1.0", tk.END)
            separator = CSV_SEPARATORS[self.csv_separator.get()]
            daily_data = daily_data_from_csv_text(csv_text, separator=separator, app_config=self.app_config)
            return self._apply_time_offset(daily_data)

        daily_data = daily_data_from_dat_directory(self._validated_dat_directory(), app_config=self.app_config)
        daily_data = self._apply_time_offset(daily_data)
        return self._filter_dat_data_for_selected_date(daily_data)

    def _apply_time_offset(self, daily_data: Dict[date, pd.DataFrame]) -> Dict[date, pd.DataFrame]:
        """Apply the manual recorder clock correction, if ticked."""
        if not self.apply_manual_time_offset.get():
            return daily_data
        return apply_manual_time_offset(daily_data, self.app_config.manual_time_offset_hours)

    def _dat_directory_updated(self, _event=None) -> None:
        """Refresh date options after the DAT source directory changes."""
        if self.dat_date_mode.get() == DAT_DATE_SELECTED:
            self._refresh_dat_date_options()

    def _update_dat_date_mode(self) -> None:
        """Show or hide the DAT date selector."""
        if self.dat_date_mode.get() != DAT_DATE_SELECTED:
            self.dat_date_frame.grid_remove()
            return

        self.dat_date_frame.grid()
        self._refresh_dat_date_options()

    def _refresh_dat_date_options(self) -> None:
        """Refresh selectable DAT dates from the current source directory."""
        self.dat_daily_data = {}
        self.dat_date_combobox.configure(values=())
        self.selected_dat_date.set("")
        self.dat_date_status.set("")

        try:
            dat_directory = self._validated_dat_directory()
            self.status.set("Loading dates...")
            self.root.update_idletasks()
            self.dat_daily_data = load_dat_date_options(dat_directory, app_config=self.app_config)
            self.dat_daily_data = self._apply_time_offset(self.dat_daily_data)
        except Exception as error:
            self.status.set("Could not load dates.")
            self._set_results(f"Could not load dates:\n{error}")
            return

        option_labels = dat_date_labels(self.dat_daily_data)
        self.dat_date_combobox.configure(values=option_labels)
        if option_labels:
            self.selected_dat_date.set(option_labels[0])
            self.dat_date_status.set("")
            self.status.set(f"Loaded {len(option_labels)} date option(s).")
            return

        self.dat_date_status.set("No dates found")
        self.status.set("No date options found.")

    def _validated_dat_directory(self) -> Path:
        """Return a valid DAT directory path from the GUI."""
        dat_directory_text = self.dat_directory.get().strip()
        if not dat_directory_text:
            raise ValueError("DAT directory is required.")

        dat_directory = Path(dat_directory_text).expanduser()
        if not dat_directory.is_dir():
            raise ValueError(f"DAT directory does not exist: {dat_directory}")

        return dat_directory

    def _filter_dat_data_for_selected_date(self, daily_data: Dict[date, pd.DataFrame]) -> Dict[date, pd.DataFrame]:
        """Return DAT daily data filtered to the selected date when requested."""
        if self.dat_date_mode.get() != DAT_DATE_SELECTED:
            return daily_data

        selected_label = self.selected_dat_date.get()
        try:
            return daily_data_for_label(daily_data, selected_label)
        except ValueError:
            self._refresh_dat_date_options()
            selected_label = self.selected_dat_date.get()
            return daily_data_for_label(daily_data, selected_label)

    def _output_directory(self) -> Path:
        """Return the configured spreadsheet output directory."""
        output_directory_text = self.output_directory.get().strip()
        if not output_directory_text:
            raise ValueError("Spreadsheet save folder is required.")

        return Path(output_directory_text).expanduser()

    def _open_defaults_editor(self) -> None:
        """Open the defaults editor window."""
        DefaultsEditorWindow(self.root, self._reload_config_defaults)

    def _reload_config_defaults(self) -> None:
        """Reload config defaults after they are edited."""
        self.app_config = load_app_config()
        self.csv_separator.set(self.app_config.csv_separator_label)
        self.dat_directory.set(str(self.app_config.raw_dat_directory))
        self.output_directory.set(str(self.app_config.output_directory))
        self.hide_non_highlight_rows.set(self.app_config.hide_non_highlight_rows_by_default)
        self.open_output_directory_after_conversion.set(self.app_config.open_output_directory_after_conversion)
        self.apply_manual_time_offset.set(self.app_config.manual_time_offset_enabled_by_default)
        self.time_offset_checkbox.configure(text=self._time_offset_checkbox_label())
        if self.dat_date_mode.get() == DAT_DATE_SELECTED:
            self._refresh_dat_date_options()
        self._apply_window_config()
        self._fit_window_to_requested_layout()
        self.status.set("Defaults updated.")

    def _apply_window_config(self) -> None:
        """Apply configured window title and sizing."""
        self.root.title(self.app_config.window_title)
        self.root.geometry(self.app_config.window_size)
        self.root.minsize(width=self.app_config.window_min_width, height=self.app_config.window_min_height)

    def _fit_window_to_requested_layout(self) -> None:
        """Ensure configured sizing does not compress text boxes."""
        self.root.update_idletasks()
        configured_width, configured_height = self._configured_window_size()
        requested_width = max(self.app_config.window_min_width, self.root.winfo_reqwidth())
        requested_height = max(self.app_config.window_min_height, self.root.winfo_reqheight())
        window_width = max(configured_width, requested_width)
        window_height = max(configured_height, requested_height)
        self.root.geometry(f"{window_width}x{window_height}")
        self.root.minsize(width=requested_width, height=requested_height)

    def _configured_window_size(self) -> Tuple[int, int]:
        """Return configured window dimensions, falling back to minimums."""
        size_text = self.app_config.window_size.split("+", 1)[0].lower()
        width_text, separator, height_text = size_text.partition("x")
        if separator != "x":
            return (self.app_config.window_min_width, self.app_config.window_min_height)

        try:
            return int(width_text), int(height_text)
        except ValueError:
            return (self.app_config.window_min_width, self.app_config.window_min_height)

    def _set_results(self, message: str) -> None:
        """Display a message in the results box."""
        self.results_text.configure(state=tk.NORMAL)
        self.results_text.delete("1.0", tk.END)
        self.results_text.insert(tk.END, message)
        self.results_text.configure(state=tk.DISABLED)

    def _set_summary_counts(self, result: ConversionResult | None) -> None:
        """Update conversion result count labels."""
        self.generated_count.set(f"Generated: {len(result.saved_paths) if result else 0}")
        self.skipped_count.set(f"Skipped: {len(result.skipped_paths) if result else 0}")
        self.incomplete_count.set(f"Incomplete: {len(result.incomplete_paths) if result else 0}")
        self.no_run_count.set(f"No runs: {len(result.no_run_paths) if result else 0}")

    def _set_busy(self, busy: bool) -> None:
        """Update controls while a conversion is running."""
        cursor = "watch" if busy else ""
        state = tk.DISABLED if busy else tk.NORMAL
        self.root.configure(cursor=cursor)
        self.convert_button.configure(state=state)
        self.root.update_idletasks()

    def _open_directory(self, directory: Path) -> None:
        """Open a directory in the operating system file browser."""
        try:
            if sys.platform == "darwin":
                subprocess.run(["open", str(directory)], check=False)
                return

            if sys.platform.startswith("win"):
                os.startfile(directory)  # type: ignore[attr-defined]
                return

            subprocess.run(["xdg-open", str(directory)], check=False)
        except OSError as error:
            messagebox.showwarning(
                "Could not open folder",
                f"The spreadsheets were created, but the folder could not "
                f"be opened automatically:\n{error}",
                )


class DefaultsEditorWindow:
    """Window for editing config.ini defaults."""

    def __init__(self, parent: tk.Tk, on_save) -> None:
        """Initialise the defaults editor."""
        self.parent = parent
        self.on_save = on_save
        self.values = editable_config_values()
        self.field_variables: Dict[Tuple[str, str], tk.StringVar] = {}
        self.text_widgets: Dict[
            Tuple[str, str],
            scrolledtext.ScrolledText,
        ] = {}

        self.window = tk.Toplevel(parent)
        self.window.title("Edit Defaults")
        self.window.geometry("680x260")
        self.window.minsize(width=620, height=220)
        self.window.transient(parent)
        self.window.grab_set()
        self.window.focus_set()

        self._build_window()

    def _build_window(self) -> None:
        """Build the defaults editor layout."""
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(0, weight=1)

        outer_frame = ttk.Frame(self.window, padding=PADDING)
        outer_frame.grid(row=0, column=0, sticky="nsew")
        outer_frame.columnconfigure(1, weight=1)

        for row, field in enumerate(CONFIG_FIELDS):
            self._build_field(outer_frame, row, field)

        button_frame = ttk.Frame(outer_frame)
        button_frame.grid(row=len(CONFIG_FIELDS), column=0, columnspan=3, sticky="e")

        ttk.Button(
            button_frame,
            text="Cancel",
            command=self.window.destroy,
        ).grid(row=0, column=0, padx=(0, PADDING), pady=(PADDING, 0))
        ttk.Button(button_frame, text="Save", command=self._save).grid(row=0, column=1, pady=(PADDING, 0))

    def _build_field(self, parent: ttk.Frame, row: int, field: ConfigField) -> None:
        """Build one editable config field."""
        key = (field.section, field.option)
        value = self.values[key]

        ttk.Label(parent, text=field.label).grid(row=row, column=0, sticky="w", padx=(0, PADDING), pady=(PADDING, 0))

        if field.kind == "text":
            widget = scrolledtext.ScrolledText(parent, height=field.height, wrap=tk.WORD)
            widget.insert(tk.END, value)
            widget.grid(row=row, column=1, columnspan=2, sticky="ew", pady=(PADDING, 0))
            self.text_widgets[key] = widget
            return

        variable = tk.StringVar(value=value)
        self.field_variables[key] = variable

        if field.kind in {"bool", "choice"}:
            input_widget = ttk.Combobox(parent, textvariable=variable, values=field.choices, state="readonly")
        else:
            input_widget = ttk.Entry(parent, textvariable=variable)

        input_widget.grid(row=row, column=1, sticky="ew", pady=(PADDING, 0))

        if field.browse == "directory":
            ttk.Button(parent, text="Browse", command=lambda: self._browse_directory(field)).grid(
                row=row,
                column=2,
                padx=(PADDING, 0),
                pady=(PADDING, 0),
                )

    def _browse_directory(self, field: ConfigField) -> None:
        """Prompt for a directory value."""
        key = (field.section, field.option)
        variable = self.field_variables[key]
        directory = filedialog.askdirectory(parent=self.window, initialdir=variable.get(), title=field.label)
        if directory:
            variable.set(directory)

    def _save(self) -> None:
        """Save edited defaults to config.ini."""
        edited_values: Dict[Tuple[str, str], str] = {}
        for field in CONFIG_FIELDS:
            key = (field.section, field.option)
            if key in self.text_widgets:
                edited_values[key] = self.text_widgets[key].get("1.0", "end-1c")
                continue

            edited_values[key] = self.field_variables[key].get()

        try:
            save_config_values(edited_values)
        except Exception as error:
            messagebox.showerror("Defaults not saved", str(error), parent=self.window)
            return

        self.on_save()
        messagebox.showinfo("Defaults saved", "Defaults have been saved.", parent=self.window)
        self.window.destroy()


def main() -> None:
    """Launch the pasteurisation converter GUI."""
    _set_windows_app_user_model_id()
    root = tk.Tk()
    PasteurisationConverterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
