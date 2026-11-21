"""
modules/tool_detector.py
========================
Automatic Tool Detection module for Automated Tool Manager for eSim.

Detects the availability, version, and executable path of key eSim
dependencies using only the Python standard library (subprocess + shutil).
No software is installed or modified by this module.
"""

import subprocess
import shutil
import platform
import re
import sys
from typing import Optional

from modules.logger import get_logger

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Type alias for a single tool result
# ---------------------------------------------------------------------------
# Each entry in the returned dictionary has this shape:
#   {
#       "name":      str           – human-readable tool name
#       "installed": bool          – True if the executable was found
#       "version":   str | None    – version string, or None on failure
#       "path":      str | None    – absolute path to the executable
#       "error":     str | None    – error message when detection fails
#   }

ToolResult = dict  # kept simple for broad Python 3.6+ compatibility


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _which(cmd: str) -> Optional[str]:
    """Return the absolute path of *cmd* on PATH, or None."""
    return shutil.which(cmd)


def _run(args: list, timeout: int = 10) -> str:
    """
    Run a subprocess and return its combined stdout+stderr as a string.

    Raises
    ------
    FileNotFoundError  – executable not on PATH
    PermissionError    – executable exists but cannot be executed
    subprocess.TimeoutExpired – command hung beyond *timeout* seconds
    subprocess.SubprocessError – any other subprocess failure
    """
    result = subprocess.run(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
    )
    # Many version commands write to stderr (e.g. git, gcc)
    output = (result.stdout or b"") + (result.stderr or b"")
    return output.decode("utf-8", errors="replace").strip()


def _first_line(text: str) -> str:
    """Return the first non-empty line of *text*."""
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line
    return text.strip()


def _extract_version(text: str) -> Optional[str]:
    """
    Heuristically pull the first version-like token (X.Y[.Z…]) from *text*.
    Returns None when no match is found.
    """
    match = re.search(r"\d+\.\d+[\.\d]*", text)
    return match.group(0) if match else None


def _make_result(
    name: str,
    installed: bool,
    version: Optional[str] = None,
    path: Optional[str] = None,
    error: Optional[str] = None,
) -> ToolResult:
    """Construct a normalised tool-result dictionary."""
    return {
        "name": name,
        "installed": installed,
        "version": version,
        "path": path,
        "error": error,
    }


# ---------------------------------------------------------------------------
# Per-tool detectors
# ---------------------------------------------------------------------------

def _detect_python() -> ToolResult:
    """Detect the Python interpreter that is currently running this script."""
    name = "Python"
    path = sys.executable or _which("python3") or _which("python")
    version = platform.python_version()
    return _make_result(name, installed=True, version=version, path=path)


def _detect_generic(name: str, cmds: list, version_args: list) -> ToolResult:
    """
    Generic detector: try each candidate command in *cmds* until one works.

    Parameters
    ----------
    name         : Human-readable tool name.
    cmds         : Ordered list of executable names to try  (e.g. ["git"]).
    version_args : Arguments appended to the executable to get version info
                   (e.g. ["--version"]).
    """
    for cmd in cmds:
        path = _which(cmd)
        if path is None:
            continue  # not on PATH, try next candidate
        try:
            output = _run([cmd] + version_args)
            version = _extract_version(_first_line(output))
            return _make_result(name, installed=True, version=version, path=path)
        except PermissionError as exc:
            return _make_result(name, installed=False, error=f"Permission denied: {exc}")
        except subprocess.TimeoutExpired:
            return _make_result(name, installed=True, path=path,
                                error="Version query timed out.")
        except subprocess.SubprocessError as exc:
            return _make_result(name, installed=True, path=path,
                                error=f"Subprocess error: {exc}")
        except Exception as exc:  # noqa: BLE001
            return _make_result(name, installed=True, path=path,
                                error=f"Unexpected error: {exc}")

    # None of the candidate commands were found
    return _make_result(
        name,
        installed=False,
        error=f"'{cmds[0]}' not found on PATH. Is {name} installed?",
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

# Registry: (human name, candidate executables, version-query args)
_TOOL_REGISTRY = [
    # Python is handled separately because it uses sys.executable
    ("Git",        ["git"],                        ["--version"]),
    ("Ngspice",    ["ngspice"],                    ["--version"]),
    ("KiCad",      ["kicad", "kicad-cli"],         ["--version"]),
    ("Verilator",  ["verilator"],                  ["--version"]),
    ("Xschem",     ["xschem"],                     ["--version"]),
    ("Make",       ["make", "gmake"],              ["--version"]),
    ("GCC",        ["gcc", "gcc-12", "gcc-11"],    ["--version"]),
]


def detect_all_tools() -> dict:
    """
    Detect all registered eSim-related tools and log detection results.
    """
    logger.info("Starting tool detection.")

    results: dict = {}

    # Python is always present (we're running in it)
    py = _detect_python()
    results["python"] = py

    logger.info(
        "Python detection completed: %s",
        "Installed" if py["installed"] else "Not installed"
    )

    # Detect all other registered tools
    for tool_name, cmds, ver_args in _TOOL_REGISTRY:
        key = tool_name.lower()

        result = _detect_generic(tool_name, cmds, ver_args)
        results[key] = result

        logger.info(
            "%s detection completed: %s",
            tool_name,
            "Installed" if result["installed"] else "Not installed"
        )

    installed_count = sum(
        1 for result in results.values() if result["installed"]
    )
    missing_count = len(results) - installed_count

    logger.info(
        "Tool detection finished. Installed: %d, Missing: %d",
        installed_count,
        missing_count
    )

    return results


def generate_tool_report(results: Optional[dict] = None) -> str:
    """
    Generate a human-readable plain-text report of all detected tools.

    Parameters
    ----------
    results : dict, optional
        Pre-computed results from :func:`detect_all_tools`.
        When omitted the function calls :func:`detect_all_tools` internally.

    Returns
    -------
    str
        A formatted report string ready for printing or logging.

    Example
    -------
    >>> print(generate_tool_report())
    ============================================================
     Automated Tool Manager for eSim — Tool Detection Report
    ============================================================
    ...
    """
    if results is None:
        results = detect_all_tools()

    os_info = f"{platform.system()} {platform.release()} ({platform.machine()})"
    py_info = platform.python_version()

    lines = [
        "=" * 60,
        " Automated Tool Manager for eSim — Tool Detection Report",
        "=" * 60,
        f"  OS      : {os_info}",
        f"  Python  : {py_info}",
        "-" * 60,
    ]

    for key, tool in results.items():
        status = "[OK] Installed" if tool["installed"] else "[--] Not Installed"
        version = tool["version"] or "N/A"
        path    = tool["path"]    or "N/A"
        error   = tool["error"]

        lines.append(f"\n  Tool    : {tool['name']}")
        lines.append(f"  Status  : {status}")
        lines.append(f"  Version : {version}")
        lines.append(f"  Path    : {path}")
        if error:
            lines.append(f"  Note    : {error}")

    lines += [
        "\n" + "=" * 60,
        " End of Report",
        "=" * 60,
    ]

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI entry-point (python -m modules.tool_detector  OR  python tool_detector.py)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    report = generate_tool_report()
    print(report)
