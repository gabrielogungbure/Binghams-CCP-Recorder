# Binghams CCP Recorder — original feature preservation + threshold fix

This folder is based on the **13 original source files supplied on October 24**.
The original GUI, recorder DAT handling, clock offset setting, date selector, pasted CSV input and workbook exporter are retained. **Only the pasteurisation assessment and necessary buffer configuration have been updated.**

## Preserved functionality

- Manual recorder clock correction, in the main GUI as **Adjust recorder clock (+/-Nh)**.
- Configurable recorder offset hours and enable-by-default switch in **Edit Defaults**.
- Automatic UTC-based DAT timestamp decoding from the original `dat_file_reader.py` (no conversion PC timezone shift).
- Re-bucketing of shifted readings by calendar date, including around midnight.
- All-date / selected-date conversion and date picker refresh when toggling clock correction.
- DAT folder browse, CSV paste tab, separator selection, output folder browse.
- Existing output protection (never overwrite saved/sign-off workbooks).
- Hide unhighlighted rows, automatically open output folder, completion/incompletion reporting, existing Excel format, app branding support if `assets/` is supplied.

## Changed behaviour

- For every hot run, select the **highest temperature criterion** with sufficient consecutive qualifying readings.
- Require **at least one extra qualifying reading** beyond the nominal reading count (two or more are valid); optional explicit two-reading buffer still supported.
- When a higher threshold lacks its buffer, try the next lower qualifying threshold.
- Prevent legacy `%APPDATA%/Binghams CCP Recorder/config.ini` with `buffer_minutes=0` from disabling the extra-reading safeguard.
- Default bundled `buffer_minutes` is now `1`.

**Original clock setting preserved:** The uploaded `config.ini` specifies `manual_offset_hours = -1` and `manual_offset_enabled_by_default = false`. Users must tick the clock correction option when needed. The application does not silently shift recordings by default.

## Verify

From this folder, with the existing Binghams Python environment active:

```cmd
python -m unittest discover -s tests -v
python gui.py
```

Select **Edit Defaults** and check that both clock correction fields appear. Confirm the **Adjust recorder clock (-1h)** checkbox appears in the main window. On DAT files, test with the correction both OFF and ON, and confirm the date picker and output filenames change appropriately where timestamps cross midnight.

The Run 3 fixtures derived from Gabriel's recordings (October 5 and October 9, 2026) should select **88°C / 17 min** with 18 qualifying readings on each date.

### Build the Windows executable

First activate the already installed Binghams environment, for example:

```cmd
"C:\Users\CerpassRX\Desktop\Aunty Wunmi\Binghams_Food-main\venv\Scripts\activate.bat"
```

Then run `build_windows.cmd` or the existing PyInstaller command. The build script automatically includes the original app icon and logo **if you copy your original `assets` folder beside `gui.py`**. Original image assets were not included in the supplied source files and cannot be recreated by the merge.

A rebuilt executable is necessary; the existing EXE does not update automatically. Use a **new output directory** during verification, because existing workbooks are intentionally skipped. This package contains source code, not a Windows executable, so compile/test the EXE on Windows before deployment.

## Safety note

This is software validation of reading-count-based decisions, **not independent food-safety certification**. Regulatory acceptance should be assessed against the actual recorder sampling interval, elapsed holding time requirements, and approved operational SOP.

## Test results

On October 24, 2026: **24 tests passed** under Python 3.13.5 / pandas 2.2.3 / openpyxl 3.1.5, including an automated Tk GUI smoke test using a virtual display and two real-recorder-derived Excel export tests. A Windows-built PyInstaller EXE still requires verification on Windows.
