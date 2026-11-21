
"""
modules/report_generator.py
============================
Report Generation module for Automated Tool Manager for eSim.

Produces five report types:
  A. Tool Detection Report
  B. Installation Report
  C. Update Report
  D. Compatibility Report
  E. Overall System Report

Supported export formats: TXT | JSON | CSV

All reports are saved under reports/ (created automatically).
Filenames are timestamped: <type>_<YYYYMMDD_HHMMSS>.<ext>

No backend operations are performed here — this module only formats
and saves data that has already been collected by the caller.
"""

import csv
import json
import logging
import platform
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------------------
# Project root
# ---------------------------------------------------------------------------

_MODULE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _MODULE_DIR.parent

DEFAULT_REPORTS_DIR = _PROJECT_ROOT / "reports"

logger = logging.getLogger(__name__)
logger.addHandler(logging.NullHandler())

# ---------------------------------------------------------------------------
# Format constants
# ---------------------------------------------------------------------------

FMT_TXT = "txt"
FMT_JSON = "json"
FMT_CSV = "csv"

SUPPORTED_FORMATS = {FMT_TXT, FMT_JSON, FMT_CSV}

# ---------------------------------------------------------------------------
# Report type identifiers
# ---------------------------------------------------------------------------

RPT_DETECTION = "detection"
RPT_INSTALLATION = "installation"
RPT_UPDATE = "update"
RPT_COMPATIBILITY = "compatibility"
RPT_SYSTEM = "system"


# ===========================================================================
# Helpers
# ===========================================================================

def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _readable_timestamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _ensure_reports_dir(
    reports_dir: Optional[Path] = None
) -> Optional[Path]:
    """Create the reports directory if needed."""
    d = reports_dir or DEFAULT_REPORTS_DIR

    try:
        d.mkdir(parents=True, exist_ok=True)
        return d

    except (OSError, PermissionError) as exc:
        logger.error(
            "_ensure_reports_dir: cannot create '%s': %s",
            d, exc
        )
        return None


def _save_file(path: Path, content: str) -> bool:
    """Write text content to a file."""
    try:
        path.write_text(content, encoding="utf-8")
        logger.info("Report saved: %s", path)
        return True

    except PermissionError as exc:
        logger.error(
            "_save_file: permission denied '%s': %s",
            path, exc
        )
        return False

    except OSError as exc:
        logger.error(
            "_save_file: cannot write '%s': %s",
            path, exc
        )
        return False


def _save_json(path: Path, data: Any) -> bool:
    """Serialize data as JSON."""
    try:
        path.write_text(
            json.dumps(data, indent=2, default=str),
            encoding="utf-8"
        )

        logger.info("JSON report saved: %s", path)
        return True

    except (TypeError, ValueError) as exc:
        logger.error("_save_json: serialization error: %s", exc)
        return False

    except (PermissionError, OSError) as exc:
        logger.error(
            "_save_json: cannot write '%s': %s",
            path, exc
        )
        return False


def _save_csv(
    path: Path,
    fieldnames: List[str],
    rows: List[Dict]
) -> bool:
    """Write data as a CSV file."""
    try:
        with path.open(
            "w",
            newline="",
            encoding="utf-8"
        ) as fh:

            writer = csv.DictWriter(
                fh,
                fieldnames=fieldnames,
                extrasaction="ignore"
            )

            writer.writeheader()
            writer.writerows(rows)

        logger.info("CSV report saved: %s", path)
        return True

    except (PermissionError, OSError) as exc:
        logger.error(
            "_save_csv: cannot write '%s': %s",
            path, exc
        )
        return False

    except (TypeError, ValueError) as exc:
        logger.error("_save_csv: data error: %s", exc)
        return False


# ===========================================================================
# A. Tool Detection Report
# ===========================================================================

def generate_detection_report(
    detection_results: dict,
    fmt: str = FMT_TXT,
    reports_dir: Optional[Path] = None
) -> Optional[Path]:

    """Generate a tool detection report."""

    if fmt not in SUPPORTED_FORMATS:
        logger.error(
            "generate_detection_report: unsupported format '%s'",
            fmt
        )
        return None

    if not isinstance(detection_results, dict):
        logger.error(
            "generate_detection_report: detection_results must be a dict"
        )
        return None

    d = _ensure_reports_dir(reports_dir)

    if d is None:
        return None

    ts = _timestamp()
    filename = f"{RPT_DETECTION}_{ts}.{fmt}"
    path = d / filename

    if fmt == FMT_JSON:
        payload = {
            "report_type": "Tool Detection Report",
            "generated_at": _readable_timestamp(),
            "tools": {
                key: {
                    "name": t.get("name", key),
                    "installed": t.get("installed", False),
                    "version": t.get("version"),
                    "path": t.get("path"),
                    "error": t.get("error"),
                }
                for key, t in detection_results.items()
            },
        }

        return path if _save_json(path, payload) else None

    if fmt == FMT_CSV:
        fields = [
            "tool_key",
            "name",
            "installed",
            "version",
            "path",
            "error"
        ]

        rows = [
            {
                "tool_key": key,
                "name": t.get("name", key),
                "installed": t.get("installed", False),
                "version": t.get("version", ""),
                "path": t.get("path", ""),
                "error": t.get("error", ""),
            }
            for key, t in detection_results.items()
        ]

        return path if _save_csv(path, fields, rows) else None

    # TXT
    lines = [
        "=" * 60,
        " Automated Tool Manager for eSim -- Tool Detection Report",
        "=" * 60,
        f"  Generated : {_readable_timestamp()}",
        f"  OS        : {platform.system()} {platform.release()}",
        "-" * 60,
    ]

    for key, t in detection_results.items():

        status = "[OK]" if t.get("installed") else "[--]"

        lines.append(f"\n  Tool    : {t.get('name', key)}")
        lines.append(f"  Status  : {status}")
        lines.append(f"  Version : {t.get('version') or 'N/A'}")
        lines.append(f"  Path    : {t.get('path') or 'N/A'}")

        if t.get("error"):
            lines.append(f"  Note    : {t['error']}")

    lines += [
        "\n" + "=" * 60,
        " End of Report",
        "=" * 60
    ]

    return path if _save_file(path, "\n".join(lines)) else None


# ===========================================================================
# B. Installation Report
# ===========================================================================

def generate_installation_report(
    install_results: list,
    fmt: str = FMT_TXT,
    reports_dir: Optional[Path] = None
) -> Optional[Path]:

    """Generate an installation report."""

    if fmt not in SUPPORTED_FORMATS:
        logger.error(
            "generate_installation_report: unsupported format '%s'",
            fmt
        )
        return None

    if not isinstance(install_results, list):
        logger.error(
            "generate_installation_report: install_results must be a list"
        )
        return None

    d = _ensure_reports_dir(reports_dir)

    if d is None:
        return None

    ts = _timestamp()
    filename = f"{RPT_INSTALLATION}_{ts}.{fmt}"
    path = d / filename

    def _to_dict(r) -> dict:

        if isinstance(r, dict):
            return r

        return {
            "tool_key": getattr(r, "tool_key", ""),
            "tool_name": getattr(r, "tool_name", ""),
            "success": getattr(r, "success", False),
            "dry_run": getattr(r, "dry_run", False),
            "cancelled": getattr(r, "cancelled", False),
            "stdout": getattr(r, "stdout", ""),
            "error": getattr(r, "error", None),
            "return_code": getattr(r, "return_code", None),
        }

    rows_dicts = [_to_dict(r) for r in install_results]
    generated = _readable_timestamp()

    if fmt == FMT_JSON:

        payload = {
            "report_type": "Installation Report",
            "generated_at": generated,
            "results": rows_dicts,
        }

        return path if _save_json(path, payload) else None

    if fmt == FMT_CSV:

        fields = [
            "tool_key",
            "tool_name",
            "success",
            "dry_run",
            "cancelled",
            "return_code",
            "error"
        ]

        return path if _save_csv(path, fields, rows_dicts) else None

    # TXT
    lines = [
        "=" * 60,
        " Automated Tool Manager for eSim -- Installation Report",
        "=" * 60,
        f"  Generated : {generated}",
        f"  Items     : {len(rows_dicts)}",
        "-" * 60,
    ]

    for r in rows_dicts:

        status = (
            "[OK] Success" if r.get("success") else
            "[DRY] Dry-run" if r.get("dry_run") else
            "[CAN] Cancelled" if r.get("cancelled") else
            "[FAIL]"
        )

        lines.append(
            f"\n  Tool       : "
            f"{r.get('tool_name', r.get('tool_key', '?'))}"
        )

        lines.append(f"  Status     : {status}")
        lines.append(f"  Return code: {r.get('return_code', 'N/A')}")

        if r.get("error"):
            lines.append(f"  Error      : {r['error']}")

    lines += [
        "\n" + "=" * 60,
        " End of Report",
        "=" * 60
    ]

    return path if _save_file(path, "\n".join(lines)) else None


# ===========================================================================
# C. Update Report
# ===========================================================================

def generate_update_report(
    update_results: dict,
    fmt: str = FMT_TXT,
    reports_dir: Optional[Path] = None
) -> Optional[Path]:

    """Generate an update report."""

    if fmt not in SUPPORTED_FORMATS:
        logger.error(
            "generate_update_report: unsupported format '%s'",
            fmt
        )
        return None

    if not isinstance(update_results, dict):
        logger.error(
            "generate_update_report: update_results must be a dict"
        )
        return None

    d = _ensure_reports_dir(reports_dir)

    if d is None:
        return None

    ts = _timestamp()
    filename = f"{RPT_UPDATE}_{ts}.{fmt}"
    path = d / filename

    def _to_dict(key, r) -> dict:

        if isinstance(r, dict):
            return {"tool_key": key, **r}

        return {
            "tool_key": key,
            "tool_name": getattr(r, "tool_name", key),
            "installed_version": getattr(r, "installed_version", None),
            "available_version": getattr(r, "available_version", None),
            "status": getattr(r, "status", ""),
            "error": getattr(r, "error", None),
        }

    rows_dicts = [
        _to_dict(k, v)
        for k, v in update_results.items()
    ]

    generated = _readable_timestamp()

    if fmt == FMT_JSON:

        payload = {
            "report_type": "Update Report",
            "generated_at": generated,
            "results": rows_dicts,
        }

        return path if _save_json(path, payload) else None

    if fmt == FMT_CSV:

        fields = [
            "tool_key",
            "tool_name",
            "installed_version",
            "available_version",
            "status",
            "error"
        ]

        return path if _save_csv(path, fields, rows_dicts) else None

    # TXT
    lines = [
        "=" * 60,
        " Automated Tool Manager for eSim -- Update Report",
        "=" * 60,
        f"  Generated : {generated}",
        "-" * 60,
    ]

    for r in rows_dicts:

        lines.append(
            f"\n  Tool      : "
            f"{r.get('tool_name', r.get('tool_key', '?'))}"
        )

        lines.append(
            f"  Installed : {r.get('installed_version') or 'N/A'}"
        )

        lines.append(
            f"  Available : {r.get('available_version') or 'N/A'}"
        )

        lines.append(f"  Status    : {r.get('status', 'N/A')}")

        if r.get("error"):
            lines.append(f"  Note      : {r['error']}")

    lines += [
        "\n" + "=" * 60,
        " End of Report",
        "=" * 60
    ]

    return path if _save_file(path, "\n".join(lines)) else None


# ===========================================================================
# D. Compatibility Report
# ===========================================================================

def generate_compatibility_report(
    compat_results: dict,
    fmt: str = FMT_TXT,
    reports_dir: Optional[Path] = None
) -> Optional[Path]:

    """Generate a compatibility report."""

    if fmt not in SUPPORTED_FORMATS:
        logger.error(
            "generate_compatibility_report: unsupported format '%s'",
            fmt
        )
        return None

    if not isinstance(compat_results, dict):
        logger.error(
            "generate_compatibility_report: compat_results must be a dict"
        )
        return None

    d = _ensure_reports_dir(reports_dir)

    if d is None:
        return None

    ts = _timestamp()
    filename = f"{RPT_COMPATIBILITY}_{ts}.{fmt}"
    path = d / filename

    def _to_dict(key, r) -> dict:

        if isinstance(r, dict):
            return {"tool_key": key, **r}

        return {
            "tool_key": key,
            "tool_name": getattr(r, "tool_name", key),
            "installed_version": getattr(r, "installed_version", None),
            "min_version": getattr(r, "min_version", None),
            "recommended_version": getattr(r, "recommended_version", None),
            "status": getattr(r, "status", ""),
            "explanation": getattr(r, "explanation", ""),
            "recommended_action": getattr(r, "recommended_action", ""),
        }

    rows_dicts = [
        _to_dict(k, v)
        for k, v in compat_results.items()
    ]

    generated = _readable_timestamp()

    if fmt == FMT_JSON:

        payload = {
            "report_type": "Compatibility Report",
            "generated_at": generated,
            "results": rows_dicts,
        }

        return path if _save_json(path, payload) else None

    if fmt == FMT_CSV:

        fields = [
            "tool_key",
            "tool_name",
            "installed_version",
            "min_version",
            "recommended_version",
            "status",
            "explanation",
            "recommended_action"
        ]

        return path if _save_csv(path, fields, rows_dicts) else None

    # TXT
    lines = [
        "=" * 60,
        " Automated Tool Manager for eSim -- Compatibility Report",
        "=" * 60,
        f"  Generated : {generated}",
        "-" * 60,
    ]

    for r in rows_dicts:

        lines.append(
            f"\n  Tool        : "
            f"{r.get('tool_name', r.get('tool_key', '?'))}"
        )

        lines.append(f"  Status      : {r.get('status', 'N/A')}")
        lines.append(f"  Installed   : {r.get('installed_version') or 'N/A'}")
        lines.append(f"  Min Required: {r.get('min_version') or 'N/A'}")
        lines.append(
            f"  Recommended : {r.get('recommended_version') or 'N/A'}"
        )

        if r.get("explanation"):
            lines.append(f"  Explanation : {r['explanation']}")

        if r.get("recommended_action"):
            lines.append(f"  Action      : {r['recommended_action']}")

    lines += [
        "\n" + "=" * 60,
        " End of Report",
        "=" * 60
    ]

    return path if _save_file(path, "\n".join(lines)) else None


# ===========================================================================
# E. Overall System Report
# ===========================================================================

def generate_system_report(
    detection_results: dict,
    compat_results: dict,
    fmt: str = FMT_TXT,
    reports_dir: Optional[Path] = None
) -> Optional[Path]:

    """Generate a comprehensive overall system report."""

    if fmt not in SUPPORTED_FORMATS:
        logger.error(
            "generate_system_report: unsupported format '%s'",
            fmt
        )
        return None

    if (
        not isinstance(detection_results, dict)
        or not isinstance(compat_results, dict)
    ):
        logger.error(
            "generate_system_report: both arguments must be dicts"
        )
        return None

    d = _ensure_reports_dir(reports_dir)

    if d is None:
        return None

    ts = _timestamp()
    filename = f"{RPT_SYSTEM}_{ts}.{fmt}"
    path = d / filename

    generated = _readable_timestamp()

    # -----------------------------------------------------------------------
    # Compute summary
    # -----------------------------------------------------------------------

    total = len(detection_results)

    installed = sum(
        1
        for t in detection_results.values()
        if t.get("installed")
    )

    missing = total - installed

    compat_sum: Dict[str, int] = {}

    for cr in compat_results.values():

        if isinstance(cr, dict):
            status = cr.get("status", "")
        else:
            status = getattr(cr, "status", "")

        compat_sum[status] = compat_sum.get(status, 0) + 1

    os_info = (
        f"{platform.system()} {platform.release()} "
        f"({platform.machine()})"
    )

    py_info = platform.python_version()

    # -----------------------------------------------------------------------
    # JSON format
    # -----------------------------------------------------------------------

    if fmt == FMT_JSON:

        def _det_row(k, t):

            return {
                "tool_key": k,
                "name": t.get("name", k),
                "installed": t.get("installed"),
                "version": t.get("version"),
                "path": t.get("path"),
            }

        def _compat_row(k, r):

            if isinstance(r, dict):
                return {"tool_key": k, **r}

            return {
                "tool_key": k,
                "tool_name": getattr(r, "tool_name", k),
                "status": getattr(r, "status", ""),
                "installed_version": getattr(
                    r, "installed_version", None
                ),
            }

        payload = {
            "report_type": "Overall System Report",
            "generated_at": generated,
            "os": os_info,
            "python_version": py_info,

            "summary": {
                "total_tools": total,
                "installed": installed,
                "missing": missing,
                "compatibility_counts": compat_sum,
            },

            "tools": [
                _det_row(k, t)
                for k, t in detection_results.items()
            ],

            "compatibility": [
                _compat_row(k, r)
                for k, r in compat_results.items()
            ],
        }

        return path if _save_json(path, payload) else None

    # -----------------------------------------------------------------------
    # CSV format
    # -----------------------------------------------------------------------

    if fmt == FMT_CSV:

        # Combine detection and compatibility results.
        all_keys = set(detection_results) | set(compat_results)

        fields = [
            "tool_key",
            "name",
            "installed",
            "version",
            "path",
            "compat_status",
            "compat_action"
        ]

        def _compat_value(result, attribute):

            if isinstance(result, dict):
                return result.get(attribute, "")

            return getattr(result, attribute, "")

        rows = []

        for k in sorted(all_keys):

            t = detection_results.get(k, {})
            cr = compat_results.get(k)

            rows.append({
                "tool_key": k,
                "name": t.get("name", k),
                "installed": t.get("installed", ""),
                "version": t.get("version", ""),
                "path": t.get("path", ""),

                "compat_status": (
                    _compat_value(cr, "status") if cr else ""
                ),

                "compat_action": (
                    _compat_value(cr, "recommended_action") if cr else ""
                ),
            })

        return path if _save_csv(path, fields, rows) else None

    # -----------------------------------------------------------------------
    # TXT format
    # -----------------------------------------------------------------------

    lines = [
        "=" * 60,
        " Automated Tool Manager for eSim -- System Report",
        "=" * 60,
        f"  Generated     : {generated}",
        f"  OS            : {os_info}",
        f"  Python        : {py_info}",
        f"  Total Tools   : {total}",
        f"  Installed     : {installed}",
        f"  Missing       : {missing}",
        "",
        "  Compatibility Summary:",
    ]

    for status, count in sorted(compat_sum.items()):
        lines.append(
            f"    {status:<24} : {count}"
        )

    lines.append("-" * 60)
    lines.append("\n  Tools:")

    for key, t in detection_results.items():

        status_str = "[OK]" if t.get("installed") else "[--]"

        lines.append(
            f"    {status_str} {t.get('name', key):<18} "
            f"{t.get('version') or 'N/A':<12}"
        )

    lines += [
        "\n" + "=" * 60,
        " End of Report",
        "=" * 60
    ]

    return path if _save_file(path, "\n".join(lines)) else None


# ===========================================================================
# Convenience: list saved reports
# ===========================================================================

def list_reports(
    reports_dir: Optional[Path] = None
) -> List[Path]:

    """Return all saved report files, newest first."""

    d = reports_dir or DEFAULT_REPORTS_DIR

    if not d.is_dir():
        return []

    files = []

    for extension in ("txt", "json", "csv"):
        files.extend(d.glob(f"*.{extension}"))

    return sorted(
        files,
        key=lambda p: p.stat().st_mtime,
        reverse=True
    )
