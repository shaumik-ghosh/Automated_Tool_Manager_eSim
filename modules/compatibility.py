"""
modules/compatibility.py
========================
Compatibility Checker for Automated Tool Manager for eSim.

Checks whether installed versions of eSim dependencies meet the minimum
requirements defined in config/tool_compatibility.json.

Design principles
-----------------
* All rules are loaded from an external JSON file — no hard-coded
  version requirements inside the module code.
* No command is executed; detection is delegated to tool_detector.py.
* When a minimum version is unknown (null in JSON) the status is UNKNOWN
  rather than COMPATIBLE — we never claim compatibility without evidence.
* All activity is logged via the ``modules.compatibility`` logger.
* The module is fully testable via dependency injection (config_path,
  detection_results, os_family parameters on every public function).
"""

import json
import logging
import platform
import re
from pathlib import Path
from typing import Optional

from modules.tool_detector import detect_all_tools
from modules.installer import OSFamily, detect_os

# ---------------------------------------------------------------------------
# Logger
# ---------------------------------------------------------------------------
logger = logging.getLogger(__name__)
logger.addHandler(logging.NullHandler())

# ---------------------------------------------------------------------------
# Default config path  (project_root/config/tool_compatibility.json)
# ---------------------------------------------------------------------------
_MODULE_DIR   = Path(__file__).resolve().parent
_PROJECT_ROOT = _MODULE_DIR.parent
DEFAULT_CONFIG_PATH = str(_PROJECT_ROOT / "config" / "tool_compatibility.json")


# ===========================================================================
# Compatibility status vocabulary
# ===========================================================================

class CompatStatus:
    """String constants for compatibility check outcomes."""
    COMPATIBLE          = "COMPATIBLE"
    INCOMPATIBLE        = "INCOMPATIBLE"
    UPDATE_RECOMMENDED  = "UPDATE_RECOMMENDED"
    NOT_INSTALLED       = "NOT_INSTALLED"
    UNKNOWN             = "UNKNOWN"


# ===========================================================================
# Version helpers
# ===========================================================================

def _parse_version(version_str: Optional[str]) -> tuple:
    """
    Convert a version string to a comparable tuple of ints.

    ``"3.11.6"`` → ``(3, 11, 6)``
    ``"4.3"``    → ``(4, 3)``
    ``None``     → ``()``

    Non-numeric leading segments (e.g. ``"12ubuntu1"`` → ``12``) are trimmed.
    """
    if not version_str:
        return ()
    parts = []
    for segment in re.split(r"[.\-_]", str(version_str)):
        m = re.match(r"(\d+)", segment)
        if m:
            parts.append(int(m.group(1)))
    return tuple(parts)


def _version_gte(installed: Optional[str], minimum: Optional[str]) -> Optional[bool]:
    """
    Return True if *installed* >= *minimum*, False if below, None if unknown.

    None is returned whenever either argument cannot be parsed to a usable tuple.
    """
    if not installed or not minimum:
        return None
    inst_t = _parse_version(installed)
    min_t  = _parse_version(minimum)
    if not inst_t or not min_t:
        return None
    return inst_t >= min_t


def _version_lt(installed: Optional[str], threshold: Optional[str]) -> Optional[bool]:
    """Return True if *installed* < *threshold*, False otherwise, None if unknown."""
    result = _version_gte(installed, threshold)
    if result is None:
        return None
    return not result


# ===========================================================================
# Config loading
# ===========================================================================

def load_compatibility_config(config_path: Optional[str] = None) -> dict:
    """
    Load and return the compatibility configuration dictionary.

    Parameters
    ----------
    config_path : str, optional
        Path to the JSON file.  Defaults to
        ``config/tool_compatibility.json`` relative to the project root.

    Returns
    -------
    dict
        Parsed JSON.  An empty dict is returned on any loading error so
        callers can degrade gracefully.

    Raises
    ------
    Does NOT raise.  Errors are logged and an empty dict is returned.
    """
    path = config_path or DEFAULT_CONFIG_PATH

    if not Path(path).is_file():
        logger.error("load_compatibility_config: config file not found: %s", path)
        return {}

    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        logger.info("load_compatibility_config: loaded from %s", path)
        return data
    except json.JSONDecodeError as exc:
        logger.error("load_compatibility_config: invalid JSON in %s: %s", path, exc)
        return {}
    except OSError as exc:
        logger.error("load_compatibility_config: cannot read %s: %s", path, exc)
        return {}


# ===========================================================================
# Data types
# ===========================================================================

class CompatResult:
    """
    Compatibility check result for a single tool.

    Attributes
    ----------
    tool_key            : Lowercase key (e.g. ``"ngspice"``).
    tool_name           : Human-readable name.
    installed_version   : Detected installed version string, or None.
    min_version         : Minimum required version from config, or None.
    recommended_version : Recommended version from config, or None.
    status              : One of :class:`CompatStatus` constants.
    explanation         : Human-readable explanation of the status.
    recommended_action  : What the user should do to resolve the issue.
    os_supported        : Whether the OS supports this tool per config.
    """

    def __init__(self, tool_key: str, tool_name: str,
                 installed_version: Optional[str],
                 min_version: Optional[str],
                 recommended_version: Optional[str],
                 status: str,
                 explanation: str = "",
                 recommended_action: str = "",
                 os_supported: bool = True):
        self.tool_key            = tool_key
        self.tool_name           = tool_name
        self.installed_version   = installed_version
        self.min_version         = min_version
        self.recommended_version = recommended_version
        self.status              = status
        self.explanation         = explanation
        self.recommended_action  = recommended_action
        self.os_supported        = os_supported

    def __repr__(self) -> str:
        return (f"CompatResult(tool={self.tool_key!r}, "
                f"status={self.status!r}, "
                f"installed={self.installed_version!r})")


# ===========================================================================
# Core logic
# ===========================================================================

def check_tool_compatibility(tool_key: str,
                              installed_version: Optional[str],
                              tool_config: dict,
                              os_family: Optional[str] = None) -> CompatResult:
    """
    Evaluate the compatibility of a single tool.

    Parameters
    ----------
    tool_key          : Lowercase tool key (e.g. ``"python"``).
    installed_version : Detected installed version string, or None.
    tool_config       : The tool's entry from ``config["tools"][tool_key]``.
    os_family         : Current OS family.  Defaults to :func:`~modules.installer.detect_os`.

    Returns
    -------
    CompatResult
    """
    if os_family is None:
        os_family = detect_os()

    tool_name           = tool_config.get("display_name", tool_key.capitalize())
    min_version         = tool_config.get("min_version")            # may be None
    recommended_version = tool_config.get("recommended_version")
    incompatible_below  = tool_config.get("incompatible_below")
    update_rec_below    = tool_config.get("update_recommended_below")
    notes               = tool_config.get("notes", "")
    supported_os_list   = tool_config.get("supported_os", [])

    # --- OS support check ---
    os_supported = (os_family in supported_os_list) if supported_os_list else True

    # --- Not installed ---
    if installed_version is None:
        return CompatResult(
            tool_key=tool_key, tool_name=tool_name,
            installed_version=None,
            min_version=min_version,
            recommended_version=recommended_version,
            status=CompatStatus.NOT_INSTALLED,
            explanation=f"{tool_name} is not installed.",
            recommended_action=(
                f"Install {tool_name} using the installer module."
                + (" (Note: not supported on this OS)" if not os_supported else "")
            ),
            os_supported=os_supported,
        )

    # --- No minimum version configured → UNKNOWN ---
    if min_version is None:
        return CompatResult(
            tool_key=tool_key, tool_name=tool_name,
            installed_version=installed_version,
            min_version=None,
            recommended_version=recommended_version,
            status=CompatStatus.UNKNOWN,
            explanation=(
                f"No minimum version requirement is documented for {tool_name}. "
                f"Installed: {installed_version}. {notes}"
            ),
            recommended_action=(
                f"Verify compatibility manually. "
                f"Recommended version is {recommended_version}."
                if recommended_version else
                "Verify compatibility manually."
            ),
            os_supported=os_supported,
        )

    # --- Version parse failure → UNKNOWN ---
    inst_t = _parse_version(installed_version)
    if not inst_t:
        return CompatResult(
            tool_key=tool_key, tool_name=tool_name,
            installed_version=installed_version,
            min_version=min_version,
            recommended_version=recommended_version,
            status=CompatStatus.UNKNOWN,
            explanation=f"Could not parse installed version: '{installed_version}'.",
            recommended_action="Verify the installed version manually.",
            os_supported=os_supported,
        )

    # --- Explicitly incompatible (below hard floor) ---
    if incompatible_below:
        below = _version_lt(installed_version, incompatible_below)
        if below is True:
            return CompatResult(
                tool_key=tool_key, tool_name=tool_name,
                installed_version=installed_version,
                min_version=min_version,
                recommended_version=recommended_version,
                status=CompatStatus.INCOMPATIBLE,
                explanation=(
                    f"{tool_name} {installed_version} is below the incompatible "
                    f"threshold {incompatible_below}. {notes}"
                ),
                recommended_action=(
                    f"Update {tool_name} to at least version {min_version}."
                ),
                os_supported=os_supported,
            )

    # --- Below minimum ---
    meets_min = _version_gte(installed_version, min_version)
    if meets_min is False:
        return CompatResult(
            tool_key=tool_key, tool_name=tool_name,
            installed_version=installed_version,
            min_version=min_version,
            recommended_version=recommended_version,
            status=CompatStatus.INCOMPATIBLE,
            explanation=(
                f"{tool_name} {installed_version} is below the minimum "
                f"required version {min_version}. {notes}"
            ),
            recommended_action=(
                f"Update {tool_name} to version {min_version} or later."
            ),
            os_supported=os_supported,
        )

    # --- Update recommended (meets min but below update threshold) ---
    if update_rec_below:
        below_rec = _version_lt(installed_version, update_rec_below)
        if below_rec is True:
            return CompatResult(
                tool_key=tool_key, tool_name=tool_name,
                installed_version=installed_version,
                min_version=min_version,
                recommended_version=recommended_version,
                status=CompatStatus.UPDATE_RECOMMENDED,
                explanation=(
                    f"{tool_name} {installed_version} meets the minimum ({min_version}) "
                    f"but updating to {recommended_version or update_rec_below}+ is recommended. "
                    f"{notes}"
                ),
                recommended_action=(
                    f"Update {tool_name} to version "
                    f"{recommended_version or update_rec_below} or later."
                ),
                os_supported=os_supported,
            )

    # --- Fully compatible ---
    return CompatResult(
        tool_key=tool_key, tool_name=tool_name,
        installed_version=installed_version,
        min_version=min_version,
        recommended_version=recommended_version,
        status=CompatStatus.COMPATIBLE,
        explanation=(
            f"{tool_name} {installed_version} meets the requirement "
            f"(minimum: {min_version}). {notes}"
        ),
        recommended_action="No action required.",
        os_supported=os_supported,
    )


def check_all_compatibility(detection_results: Optional[dict] = None,
                             config_path: Optional[str] = None,
                             os_family: Optional[str] = None) -> dict:
    """
    Run compatibility checks for all tools defined in the config.

    Parameters
    ----------
    detection_results : dict, optional
        Pre-computed results from :func:`~modules.tool_detector.detect_all_tools`.
    config_path : str, optional
        Override the default config path.
    os_family : str, optional
        Override the detected OS family.

    Returns
    -------
    dict
        Keys are tool keys (e.g. ``"python"``).
        Values are :class:`CompatResult` instances.
    """
    if detection_results is None:
        detection_results = detect_all_tools()
    if os_family is None:
        os_family = detect_os()

    config = load_compatibility_config(config_path)

    tools_config = config.get("tools", {})
    if not tools_config:
        logger.warning("check_all_compatibility: no tools defined in config.")

    results: dict = {}
    for tool_key, tool_cfg in tools_config.items():
        det = detection_results.get(tool_key, {})
        installed  = det.get("version") if det.get("installed") else None
        result = check_tool_compatibility(
            tool_key=tool_key,
            installed_version=installed,
            tool_config=tool_cfg,
            os_family=os_family,
        )
        results[tool_key] = result
        logger.info("check_all_compatibility: '%s' → %s", tool_key, result.status)

    return results


# ===========================================================================
# OS / platform checks
# ===========================================================================

def get_platform_warnings(os_family: Optional[str] = None) -> list:
    """
    Return a list of platform-related warning strings for the current OS.

    Parameters
    ----------
    os_family : str, optional
        Override the detected OS family.

    Returns
    -------
    list[str]
        May be empty if no warnings apply.
    """
    if os_family is None:
        os_family = detect_os()

    warnings = []

    if os_family == OSFamily.WINDOWS:
        warnings.append(
            "WARNING: You are running on Windows. eSim is primarily developed "
            "and tested on Linux (Ubuntu/Debian). Some features may not work "
            "correctly on Windows. WSL2 (Windows Subsystem for Linux) is "
            "recommended for best compatibility."
        )
        warnings.append(
            "NOTICE: Tools like Ngspice, Verilator, and Xschem have limited "
            "native Windows support. Consider using MSYS2 or WSL2."
        )

    elif os_family == OSFamily.UNKNOWN:
        warnings.append(
            "WARNING: Your operating system was not recognised. "
            "eSim officially supports Ubuntu and Debian Linux. "
            "Compatibility on other systems is not guaranteed."
        )

    elif os_family == OSFamily.FEDORA:
        warnings.append(
            "NOTICE: You are running Fedora. eSim is primarily tested on "
            "Ubuntu/Debian. Most tools are available via DNF but some "
            "package names or versions may differ."
        )

    return warnings


# ===========================================================================
# Report generation
# ===========================================================================

def generate_compatibility_report(compat_results: Optional[dict] = None,
                                   config_path: Optional[str] = None,
                                   os_family: Optional[str] = None) -> str:
    """
    Generate a human-readable compatibility report.

    Parameters
    ----------
    compat_results : dict, optional
        Pre-computed results from :func:`check_all_compatibility`.
    config_path : str, optional
        Config override for :func:`check_all_compatibility`.
    os_family : str, optional
        OS family override.

    Returns
    -------
    str
        Formatted report string.
    """
    if os_family is None:
        os_family = detect_os()

    if compat_results is None:
        compat_results = check_all_compatibility(
            config_path=config_path, os_family=os_family)

    # summary counts
    counts = {s: 0 for s in [
        CompatStatus.COMPATIBLE, CompatStatus.INCOMPATIBLE,
        CompatStatus.UPDATE_RECOMMENDED, CompatStatus.NOT_INSTALLED,
        CompatStatus.UNKNOWN,
    ]}
    for r in compat_results.values():
        counts[r.status] = counts.get(r.status, 0) + 1

    os_info = f"{platform.system()} {platform.release()} ({platform.machine()})"

    lines = [
        "=" * 60,
        " Automated Tool Manager for eSim -- Compatibility Report",
        "=" * 60,
        f"  OS family   : {os_family}",
        f"  OS details  : {os_info}",
        f"  Compatible  : {counts[CompatStatus.COMPATIBLE]}",
        f"  Incompatible: {counts[CompatStatus.INCOMPATIBLE]}",
        f"  Upd Recom.  : {counts[CompatStatus.UPDATE_RECOMMENDED]}",
        f"  Not Installed: {counts[CompatStatus.NOT_INSTALLED]}",
        f"  Unknown     : {counts[CompatStatus.UNKNOWN]}",
        "-" * 60,
    ]

    # Platform warnings
    warnings = get_platform_warnings(os_family)
    if warnings:
        lines.append("")
        for w in warnings:
            lines.append(f"  [!] {w}")
        lines.append("")
        lines.append("-" * 60)

    # Per-tool entries
    status_label = {
        CompatStatus.COMPATIBLE:         "[OK]  COMPATIBLE",
        CompatStatus.INCOMPATIBLE:       "[!!]  INCOMPATIBLE",
        CompatStatus.UPDATE_RECOMMENDED: "[>>]  UPDATE RECOMMENDED",
        CompatStatus.NOT_INSTALLED:      "[--]  NOT INSTALLED",
        CompatStatus.UNKNOWN:            "[?]   UNKNOWN",
    }

    for result in compat_results.values():
        label = status_label.get(result.status, f"[?] {result.status}")
        lines.append(f"\n  Tool        : {result.tool_name}")
        lines.append(f"  Status      : {label}")
        lines.append(f"  Installed   : {result.installed_version or 'N/A'}")
        lines.append(f"  Min Required: {result.min_version or 'N/A'}")
        lines.append(f"  Recommended : {result.recommended_version or 'N/A'}")
        lines.append(f"  Explanation : {result.explanation}")
        if result.recommended_action and result.recommended_action != "No action required.":
            lines.append(f"  Action      : {result.recommended_action}")
        if not result.os_supported:
            lines.append(f"  [!] This tool is not officially supported on '{os_family}'.")

    lines += [
        "\n" + "=" * 60,
        " End of Compatibility Report",
        "=" * 60,
    ]
    return "\n".join(lines)


# ===========================================================================
# CLI entry-point
# ===========================================================================

if __name__ == "__main__":
    import logging as _logging
    _logging.basicConfig(level=_logging.INFO,
                         format="%(levelname)s  %(name)s: %(message)s")
    report = generate_compatibility_report()
    print(report)
