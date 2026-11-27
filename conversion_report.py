"""Human-readable reporting helpers for conversion results."""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Sequence


def conversion_summary(
    saved_paths: Sequence[Path],
    skipped_paths: Sequence[Path],
    incomplete_paths: Optional[Sequence[Path]] = None,
    no_run_paths: Optional[Sequence[Path]] = None,
    ) -> str:
    """Build a readable conversion summary."""
    lines = [f"Saved {len(saved_paths)} spreadsheet(s):"]
    lines.extend(str(path) for path in saved_paths)
    lines.append("")
    lines.append(f"Skipped {len(skipped_paths)} existing spreadsheet(s):")
    lines.extend(str(path) for path in skipped_paths)

    if incomplete_paths is not None:
        lines.append("")
        lines.append(f"Generated files containing incomplete runs: {len(incomplete_paths)}")
        lines.extend(_issue_summary_line(path) for path in incomplete_paths)

    if no_run_paths is not None:
        lines.append("")
        lines.append(f"Generated files with no runs found: {len(no_run_paths)}")
        lines.extend(_issue_summary_line(path) for path in no_run_paths)

    return "\n".join(lines)


def _issue_summary_line(path: Path) -> str:
    """Format a workbook path so the file name is immediately visible."""
    return f"{path.name} ({path})"
