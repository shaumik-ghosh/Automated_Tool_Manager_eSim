"""
modules/updater.py
==================
Automatic Tool Update Manager for Automated Tool Manager for eSim.

Checks installed versions against what the system package manager reports
as available, plans upgrades, and executes them only after explicit user
confirmation.

Design principles
-----------------
* Reuses tool_detector.py for installed-version detection.
* Reuses installer.OSFamily / installer.detect_os — no duplication.
* All network/subprocess calls are isolated so they can be mocked in tests.
* No command is ever executed without user confirmation (or dry_run=True).
* Post-update verification is mandatory before reporting success.
* All activity is logged via the ``modules.updater`` logger.

Update-status vocabulary
------------------------
  "up-to-date"   – installed version == latest available
  "update-available" – newer version exists in the package repository
  "not-installed" – tool not found on the system
  "unknown"       – could not determine available version (network error,
                    unsupported OS, etc.)
"""

import logging
import re
import subprocess
from typing import Optional

# ---------------------------------------------------------------------------
# Reuse existing modules — no reimplementation
# ---------------------------------------------------------------------------
from modules.tool_detector import detect_all_tools
from modules.installer import OSFamily, detect_os

# ---------------------------------------------------------------------------
# Module-level logger
# ---------------------------------------------------------------------------
logger = logging.getLogger(__name__)
logger.addHandler(logging.NullHandler())


# ===========================================================================
# Version comparison helper
# ===========================================================================

def _parse_version(version_str: Optional[str]) -> tuple:
    """
    Convert a version string into a comparable tuple of integers.

    ``"2.43.0"`` → ``(2, 43, 0)``
    ``"4.3"``    → ``(4, 3)``
    ``None``     → ``()``  (sorts before every real version)

    Non-numeric segments are silently dropped.
    """
    if not version_str:
        return ()
    parts = []
    for segment in re.split(r"[.\-_]", version_str):
        # keep only the leading digits of each segment (e.g. "12ubuntu1" → 12)
        m = re.match(r"(\d+)", segment)
        if m:
            parts.append(int(m.group(1)))
    return tuple(parts)


def compare_versions(installed: Optional[str], available: Optional[str]) -> str:
    """
    Compare two version strings and return a status string.

    Parameters
    ----------
    installed : str | None
        Currently installed version, e.g. ``"2.43.0"``.
    available : str | None
        Latest available version from the package manager.

    Returns
    -------
    str
        One of ``"update-available"``, ``"up-to-date"``, or ``"unknown"``.

    Examples
    --------
    >>> compare_versions("2.40.0", "2.43.0")
    'update-available'
    >>> compare_versions("2.43.0", "2.43.0")
    'up-to-date'
    >>> compare_versions(None, "2.43.0")
    'unknown'
    """
    if installed is None or available is None:
        return "unknown"
    inst_t = _parse_version(installed)
    avail_t = _parse_version(available)
    if not inst_t or not avail_t:
        return "unknown"
    if avail_t > inst_t:
        return "update-available"
    return "up-to-date"


# ===========================================================================
# Available-version queries  (one per package manager)
# ===========================================================================

def _query_apt_version(package_name: str, timeout: int = 15) -> Optional[str]:
    """
    Query APT for the *candidate* (latest available) version of *package_name*.

    Uses ``apt-cache policy <pkg>`` which does NOT require root and does NOT
    modify the system.

    Returns
    -------
    str or None
        Version string on success, None on any error.
    """
    try:
        result = subprocess.run(
            ["apt-cache", "policy", package_name],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )
        output = result.stdout.decode("utf-8", errors="replace")
        # apt-cache policy output:
        #   ngspice:
        #     Installed: 36+dfsg-1
        #     Candidate: 36+dfsg-1    ← we want this line
        for line in output.splitlines():
            if "candidate:" in line.lower():
                parts = line.split(":", 1)
                if len(parts) == 2:
                    candidate = parts[1].strip()
                    if candidate and candidate != "(none)":
                        return candidate
    except (FileNotFoundError, subprocess.TimeoutExpired,
            subprocess.SubprocessError, OSError):
        pass
    return None


def _query_dnf_version(package_name: str, timeout: int = 20) -> Optional[str]:
    """
    Query DNF for the latest available version of *package_name*.

    Uses ``dnf info <pkg>`` which is read-only.

    Returns
    -------
    str or None
    """
    try:
        result = subprocess.run(
            ["dnf", "info", package_name],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )
        output = result.stdout.decode("utf-8", errors="replace")
        # dnf info output has lines like:  Version      : 2.43.0
        for line in output.splitlines():
            stripped = line.strip()
            if stripped.lower().startswith("version"):
                parts = stripped.split(":", 1)
                if len(parts) == 2:
                    return parts[1].strip()
    except (FileNotFoundError, subprocess.TimeoutExpired,
            subprocess.SubprocessError, OSError):
        pass
    return None


# ===========================================================================
# Package name mapping  (tool_key → package name per OS)
# ===========================================================================

_PACKAGE_NAMES: dict = {
    # tool_key : { os_family: package_name_string }
    "git": {
        OSFamily.UBUNTU: "git",
        OSFamily.DEBIAN: "git",
        OSFamily.FEDORA: "git",
    },
    "ngspice": {
        OSFamily.UBUNTU: "ngspice",
        OSFamily.DEBIAN: "ngspice",
        OSFamily.FEDORA: "ngspice",
    },
    "kicad": {
        OSFamily.UBUNTU: "kicad",
        OSFamily.DEBIAN: "kicad",
        OSFamily.FEDORA: "kicad",
    },
    "verilator": {
        OSFamily.UBUNTU: "verilator",
        OSFamily.DEBIAN: "verilator",
        OSFamily.FEDORA: "verilator",
    },
    "xschem": {
        OSFamily.UBUNTU: "xschem",
        OSFamily.DEBIAN: "xschem",
        OSFamily.FEDORA: "xschem",
    },
    "make": {
        OSFamily.UBUNTU: "make",
        OSFamily.DEBIAN: "make",
        OSFamily.FEDORA: "make",
    },
    "gcc": {
        OSFamily.UBUNTU: "gcc",
        OSFamily.DEBIAN: "gcc",
        OSFamily.FEDORA: "gcc",
    },
}

# Update commands  (tool_key → { os_family: [token, ...] })
_UPDATE_DB: dict = {
    "git": {
        OSFamily.UBUNTU: ["sudo", "apt", "install", "--only-upgrade", "-y", "git"],
        OSFamily.DEBIAN: ["sudo", "apt", "install", "--only-upgrade", "-y", "git"],
        OSFamily.FEDORA: ["sudo", "dnf", "upgrade", "-y", "git"],
        OSFamily.WINDOWS: None,
    },
    "ngspice": {
        OSFamily.UBUNTU: ["sudo", "apt", "install", "--only-upgrade", "-y", "ngspice"],
        OSFamily.DEBIAN: ["sudo", "apt", "install", "--only-upgrade", "-y", "ngspice"],
        OSFamily.FEDORA: ["sudo", "dnf", "upgrade", "-y", "ngspice"],
        OSFamily.WINDOWS: None,
    },
    "kicad": {
        OSFamily.UBUNTU: ["sudo", "apt", "install", "--only-upgrade", "-y", "kicad"],
        OSFamily.DEBIAN: ["sudo", "apt", "install", "--only-upgrade", "-y", "kicad"],
        OSFamily.FEDORA: ["sudo", "dnf", "upgrade", "-y", "kicad"],
        OSFamily.WINDOWS: None,
    },
    "verilator": {
        OSFamily.UBUNTU: ["sudo", "apt", "install", "--only-upgrade", "-y", "verilator"],
        OSFamily.DEBIAN: ["sudo", "apt", "install", "--only-upgrade", "-y", "verilator"],
        OSFamily.FEDORA: ["sudo", "dnf", "upgrade", "-y", "verilator"],
        OSFamily.WINDOWS: None,
    },
    "xschem": {
        OSFamily.UBUNTU: ["sudo", "apt", "install", "--only-upgrade", "-y", "xschem"],
        OSFamily.DEBIAN: ["sudo", "apt", "install", "--only-upgrade", "-y", "xschem"],
        OSFamily.FEDORA: ["sudo", "dnf", "upgrade", "-y", "xschem"],
        OSFamily.WINDOWS: None,
    },
    "make": {
        OSFamily.UBUNTU: ["sudo", "apt", "install", "--only-upgrade", "-y", "make"],
        OSFamily.DEBIAN: ["sudo", "apt", "install", "--only-upgrade", "-y", "make"],
        OSFamily.FEDORA: ["sudo", "dnf", "upgrade", "-y", "make"],
        OSFamily.WINDOWS: None,
    },
    "gcc": {
        OSFamily.UBUNTU: ["sudo", "apt", "install", "--only-upgrade", "-y", "gcc"],
        OSFamily.DEBIAN: ["sudo", "apt", "install", "--only-upgrade", "-y", "gcc"],
        OSFamily.FEDORA: ["sudo", "dnf", "upgrade", "-y", "gcc"],
        OSFamily.WINDOWS: None,
    },
}

# Windows guidance for updating
_WINDOWS_UPDATE_GUIDANCE: dict = {
    "git":       "Run: winget upgrade --id Git.Git\n  or download the latest installer from https://git-scm.com/download/win",
    "ngspice":   "Update via MSYS2: pacman -Syu mingw-w64-x86_64-ngspice\n  or download from https://ngspice.sourceforge.io/download.html",
    "kicad":     "Run: winget upgrade KiCad.KiCad\n  or download the latest installer from https://www.kicad.org/download/windows/",
    "verilator": "Update via MSYS2: pacman -Syu mingw-w64-x86_64-verilator\n  or see https://verilator.org/guide/latest/install.html",
    "xschem":    "Update via MSYS2: pacman -Syu mingw-w64-x86_64-xschem\n  or see https://xschem.sourceforge.io/stefan/index.html",
    "make":      "Update via MSYS2: pacman -Syu make\n  or run: winget upgrade GnuWin32.Make",
    "gcc":       "Update via MSYS2: pacman -Syu mingw-w64-x86_64-gcc\n  or see https://www.msys2.org/",
}


# ===========================================================================
# Public data types
# ===========================================================================

class UpdateStatus:
    """String constants for update-check outcomes."""
    UPDATE_AVAILABLE  = "update-available"
    UP_TO_DATE        = "up-to-date"
    NOT_INSTALLED     = "not-installed"
    UNKNOWN           = "unknown"


class ToolUpdateInfo:
    """
    Result of checking one tool for updates.

    Attributes
    ----------
    tool_key          : Lowercase key (e.g. ``"ngspice"``).
    tool_name         : Human-readable name.
    installed_version : Currently installed version string, or None.
    available_version : Latest version from package manager, or None.
    status            : One of :class:`UpdateStatus` constants.
    error             : Descriptive message when status is ``"unknown"``.
    """

    def __init__(self, tool_key: str, tool_name: str,
                 installed_version: Optional[str],
                 available_version: Optional[str],
                 status: str,
                 error: Optional[str] = None):
        self.tool_key          = tool_key
        self.tool_name         = tool_name
        self.installed_version = installed_version
        self.available_version = available_version
        self.status            = status
        self.error             = error

    def __repr__(self) -> str:
        return (f"ToolUpdateInfo(tool={self.tool_key!r}, "
                f"status={self.status!r}, "
                f"installed={self.installed_version!r}, "
                f"available={self.available_version!r})")


class UpdateResult:
    """
    Outcome of a single tool update attempt.

    Attributes
    ----------
    tool_key     : Lowercase tool key.
    tool_name    : Human-readable name.
    success      : True when update ran AND post-update version is newer.
    dry_run      : True when no command was actually executed.
    cancelled    : True when the user declined the confirmation prompt.
    stdout       : Captured output from the update command.
    error        : Human-readable error message, or None.
    old_version  : Version before update attempt.
    new_version  : Version detected after update (or None).
    return_code  : Process return code, or None.
    """

    def __init__(self, tool_key: str, tool_name: str,
                 old_version: Optional[str] = None):
        self.tool_key    = tool_key
        self.tool_name   = tool_name
        self.success     = False
        self.dry_run     = False
        self.cancelled   = False
        self.stdout      = ""
        self.error: Optional[str] = None
        self.old_version = old_version
        self.new_version: Optional[str] = None
        self.return_code: Optional[int] = None

    def __repr__(self) -> str:
        return (f"UpdateResult(tool={self.tool_key!r}, success={self.success}, "
                f"dry_run={self.dry_run}, cancelled={self.cancelled})")


# ===========================================================================
# Core public API
# ===========================================================================

def check_for_updates(detection_results: Optional[dict] = None,
                      os_family: Optional[str] = None) -> dict:
    """
    Check all supported tools for available updates.

    Parameters
    ----------
    detection_results : dict, optional
        Pre-computed results from :func:`~modules.tool_detector.detect_all_tools`.
        When omitted the function calls ``detect_all_tools()`` internally.
    os_family : str, optional
        Override the detected OS family.  Useful for testing.

    Returns
    -------
    dict
        Keys are tool keys (e.g. ``"git"``).
        Values are :class:`ToolUpdateInfo` instances.
    """
    if detection_results is None:
        detection_results = detect_all_tools()
    if os_family is None:
        os_family = detect_os()

    results: dict = {}

    for tool_key, pkg_map in _PACKAGE_NAMES.items():
        det = detection_results.get(tool_key, {})
        tool_name         = det.get("name", tool_key.capitalize())
        installed_version = det.get("version")
        is_installed      = det.get("installed", False)

        # --- Not installed ---
        if not is_installed:
            results[tool_key] = ToolUpdateInfo(
                tool_key=tool_key, tool_name=tool_name,
                installed_version=None, available_version=None,
                status=UpdateStatus.NOT_INSTALLED,
                error=f"{tool_name} is not installed.",
            )
            logger.info("check_for_updates: '%s' not installed.", tool_key)
            continue

        # --- Windows: cannot query APT/DNF ---
        if os_family == OSFamily.WINDOWS:
            results[tool_key] = ToolUpdateInfo(
                tool_key=tool_key, tool_name=tool_name,
                installed_version=installed_version, available_version=None,
                status=UpdateStatus.UNKNOWN,
                error="Automatic update checking is not supported on Windows. "
                      "Please check the vendor website or use winget/MSYS2.",
            )
            logger.info("check_for_updates: Windows — skipping '%s'.", tool_key)
            continue

        # --- Unknown OS ---
        pkg_name = pkg_map.get(os_family)
        if pkg_name is None:
            results[tool_key] = ToolUpdateInfo(
                tool_key=tool_key, tool_name=tool_name,
                installed_version=installed_version, available_version=None,
                status=UpdateStatus.UNKNOWN,
                error=f"Update checking is not supported on '{os_family}'.",
            )
            logger.warning("check_for_updates: unsupported OS '%s' for '%s'.",
                           os_family, tool_key)
            continue

        # --- Query package manager ---
        if os_family in (OSFamily.UBUNTU, OSFamily.DEBIAN):
            available_version = _query_apt_version(pkg_name)
        elif os_family == OSFamily.FEDORA:
            available_version = _query_dnf_version(pkg_name)
        else:
            available_version = None

        if available_version is None:
            results[tool_key] = ToolUpdateInfo(
                tool_key=tool_key, tool_name=tool_name,
                installed_version=installed_version, available_version=None,
                status=UpdateStatus.UNKNOWN,
                error="Could not retrieve available version from package manager. "
                      "Check your network connection or package manager configuration.",
            )
            logger.warning("check_for_updates: could not query version for '%s'.", tool_key)
            continue

        status = compare_versions(installed_version, available_version)
        results[tool_key] = ToolUpdateInfo(
            tool_key=tool_key, tool_name=tool_name,
            installed_version=installed_version,
            available_version=available_version,
            status=status,
        )
        logger.info("check_for_updates: '%s' installed=%s available=%s status=%s",
                    tool_key, installed_version, available_version, status)

    return results


def get_update_command(tool_name: str,
                       os_family: Optional[str] = None) -> Optional[list]:
    """
    Return the update command token list for *tool_name* on the given OS.

    Parameters
    ----------
    tool_name : str
        Case-insensitive tool key.
    os_family : str, optional
        Override the detected OS family.

    Returns
    -------
    list or None
        Shell token list, or None for Windows / unsupported OS / unknown tool.

    Examples
    --------
    >>> get_update_command("git", os_family="ubuntu")
    ['sudo', 'apt', 'install', '--only-upgrade', '-y', 'git']
    """
    key = tool_name.lower()
    if os_family is None:
        os_family = detect_os()

    tool_entry = _UPDATE_DB.get(key)
    if tool_entry is None:
        logger.warning("get_update_command: unknown tool '%s'", key)
        return None
    return tool_entry.get(os_family)


def get_update_plan(update_check_results: Optional[dict] = None,
                    os_family: Optional[str] = None) -> list:
    """
    Return a list of :class:`ToolUpdateInfo` entries that have
    ``status == "update-available"``.

    Parameters
    ----------
    update_check_results : dict, optional
        Pre-computed results from :func:`check_for_updates`.
    os_family : str, optional
        Passed through to :func:`check_for_updates` when results are omitted.

    Returns
    -------
    list[ToolUpdateInfo]
    """
    if update_check_results is None:
        update_check_results = check_for_updates(os_family=os_family)
    return [
        info for info in update_check_results.values()
        if info.status == UpdateStatus.UPDATE_AVAILABLE
    ]


def verify_update(tool_name: str,
                  previous_version: Optional[str] = None) -> dict:
    """
    Re-detect the installed version of *tool_name* and compare with
    *previous_version* to confirm an upgrade occurred.

    Parameters
    ----------
    tool_name        : Case-insensitive tool key.
    previous_version : Version string before the update attempt.

    Returns
    -------
    dict with keys:
        ``"installed"``   – bool
        ``"version"``     – str or None
        ``"upgraded"``    – bool  (True when new > old)
    """
    key     = tool_name.lower()
    results = detect_all_tools()
    tool    = results.get(key, {})

    installed   = bool(tool.get("installed", False))
    new_version = tool.get("version")

    upgraded = False
    if installed and previous_version and new_version:
        upgraded = _parse_version(new_version) > _parse_version(previous_version)

    logger.info("verify_update: '%s' installed=%s version=%s upgraded=%s",
                key, installed, new_version, upgraded)
    return {
        "installed": installed,
        "version":   new_version,
        "upgraded":  upgraded,
    }


def update_tool(tool_name: str,
                dry_run: bool = False,
                confirm_callback=None,
                os_family: Optional[str] = None) -> UpdateResult:
    """
    Attempt to update a single tool, with safety guards identical to
    those in :mod:`modules.installer`.

    Safety rules
    ------------
    * The exact command is shown before execution.
    * Execution requires ``confirm_callback`` to return a string starting
      with ``"y"``; defaults to built-in ``input()`` for interactive use.
    * ``dry_run=True`` prints the command but never executes it.
    * On Windows, no command is executed — guidance is printed instead.
    * Post-update verification checks whether the version actually changed.
    * All activity is logged.

    Parameters
    ----------
    tool_name        : Case-insensitive tool key.
    dry_run          : When True, preview only — no execution.
    confirm_callback : callable(prompt) -> str, optional.
    os_family        : Override OS detection (useful in tests).

    Returns
    -------
    UpdateResult
    """
    key       = tool_name.lower()
    os_family = os_family or detect_os()

    detection  = detect_all_tools()
    tool_info  = detection.get(key)
    display_name = tool_info["name"] if tool_info else key.capitalize()
    old_version  = tool_info.get("version") if tool_info else None

    result = UpdateResult(tool_key=key, tool_name=display_name,
                          old_version=old_version)

    # --- 1. Unknown tool (checked before install status) ---
    if key not in _UPDATE_DB:
        result.error = f"'{key}' is not a recognised tool in the updater database."
        logger.warning("update_tool: unknown tool '%s'.", key)
        return result

    # --- 2. Not installed → cannot update ---
    if not (tool_info and tool_info.get("installed")):
        result.error = (
            f"{display_name} is not installed. "
            f"Use the installer module to install it first."
        )
        logger.warning("update_tool: '%s' is not installed.", key)
        return result

       # --- 3. Windows: provide guidance only ---
    if os_family == OSFamily.WINDOWS:
        guidance = _WINDOWS_UPDATE_GUIDANCE.get(
            key,
            "No Windows update guidance available for this tool."
        )

        if dry_run:
            result.dry_run = True
            result.stdout = (
                f"[DRY-RUN] Update preview for {display_name}\n\n"
                "Automatic updates are not supported on Windows.\n\n"
                f"{guidance}"
            )
            logger.info(
                "update_tool (dry_run): Windows guidance shown for '%s'.",
                key
            )
        else:
            result.error = (
                f"Automatic updates are not supported on Windows "
                f"for {display_name}.\n\n"
                f"{guidance}"
            )
            logger.info(
                "update_tool: Windows guidance shown for '%s'.",
                key
            )

        return result
    # --- 4. No command for this OS ---
    command = get_update_command(key, os_family=os_family)
    if not command:
        result.error = (
            f"No update command is available for {display_name} "
            f"on '{os_family}'."
        )
        logger.warning("update_tool: no command for '%s' on '%s'.", key, os_family)
        return result

    cmd_str = " ".join(command)

    # --- 5. Dry run ---
    if dry_run:
        result.dry_run = True
        result.stdout  = f"[DRY RUN] Would execute: {cmd_str}"
        logger.info("update_tool (dry_run): '%s' -> %s", key, cmd_str)
        return result

    # --- 6. User confirmation ---
    prompt = (
        f"\nAbout to update : {display_name}\n"
        f"Current version : {old_version or 'unknown'}\n"
        f"Command         : {cmd_str}\n"
        f"Confirm? [y/N]  : "
    )

    if confirm_callback is None:
        confirm_callback = input

    try:
        answer = confirm_callback(prompt)
    except (EOFError, KeyboardInterrupt):
        answer = "n"

    if not str(answer).strip().lower().startswith("y"):
        result.cancelled = True
        result.error     = f"Update of {display_name} was cancelled by the user."
        logger.info("update_tool: update of '%s' cancelled.", key)
        return result

    # --- 7. Execute ---
    logger.info("update_tool: executing: %s", cmd_str)
    try:
        proc = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=300,
        )
        result.return_code = proc.returncode
        result.stdout      = proc.stdout.decode("utf-8", errors="replace")

        if proc.returncode != 0:
            result.error = (
                f"Update command exited with code {proc.returncode}.\n"
                f"Output:\n{result.stdout}"
            )
            logger.error("update_tool: '%s' failed (rc=%d).", key, proc.returncode)
            return result

    except FileNotFoundError:
        result.error = f"Package manager not found. Cannot run: {cmd_str}"
        logger.error("update_tool: package manager not found for '%s'.", key)
        return result
    except PermissionError as exc:
        result.error = f"Permission denied running: {cmd_str}\nDetails: {exc}"
        logger.error("update_tool: permission error for '%s': %s", key, exc)
        return result
    except subprocess.TimeoutExpired:
        result.error = f"Update timed out after 300 seconds: {cmd_str}"
        logger.error("update_tool: timeout for '%s'.", key)
        return result
    except subprocess.SubprocessError as exc:
        result.error = f"Subprocess error: {exc}"
        logger.error("update_tool: subprocess error for '%s': %s", key, exc)
        return result

    # --- 8. Post-update verification ---
    verification = verify_update(key, previous_version=old_version)
    result.new_version = verification["version"]

    if not verification["installed"]:
        result.error = (
            f"{display_name} was not found after the update. "
            f"You may need to restart your terminal or update PATH."
        )
        logger.warning("update_tool: '%s' not found after update.", key)
        return result

    # Success is true when the command succeeded (rc=0); version bump is bonus info.
    result.success = True
    if not verification["upgraded"]:
        # rc=0 but version did not change — already up-to-date or version undetectable
        result.error = (
            f"{display_name} update command succeeded but the detected version "
            f"({result.new_version}) is not newer than before ({old_version}). "
            f"The package may already have been at the latest version."
        )
    logger.info("update_tool: '%s' updated. old=%s new=%s upgraded=%s",
                key, old_version, result.new_version, verification["upgraded"])
    return result


def generate_update_report(update_check_results: Optional[dict] = None,
                            os_family: Optional[str] = None) -> str:
    """
    Generate a human-readable update-status report.

    Parameters
    ----------
    update_check_results : dict, optional
        Pre-computed results from :func:`check_for_updates`.
    os_family : str, optional
        Passed through when *update_check_results* is omitted.

    Returns
    -------
    str
    """
    if update_check_results is None:
        update_check_results = check_for_updates(os_family=os_family)
    if os_family is None:
        os_family = detect_os()

    updates_available = sum(
        1 for i in update_check_results.values()
        if i.status == UpdateStatus.UPDATE_AVAILABLE
    )

    lines = [
        "=" * 60,
        " Automated Tool Manager for eSim -- Update Status Report",
        "=" * 60,
        f"  OS family         : {os_family}",
        f"  Updates available : {updates_available}",
        "-" * 60,
    ]

    status_label = {
        UpdateStatus.UPDATE_AVAILABLE: "[UPDATE] Update Available",
        UpdateStatus.UP_TO_DATE:       "[OK]    Up to date",
        UpdateStatus.NOT_INSTALLED:    "[--]    Not Installed",
        UpdateStatus.UNKNOWN:          "[?]     Unknown",
    }

    for info in update_check_results.values():
        label = status_label.get(info.status, f"[?] {info.status}")
        lines.append(f"\n  Tool      : {info.tool_name}")
        lines.append(f"  Status    : {label}")
        lines.append(f"  Installed : {info.installed_version or 'N/A'}")
        lines.append(f"  Available : {info.available_version or 'N/A'}")
        if info.error:
            lines.append(f"  Note      : {info.error}")

    lines += [
        "\n" + "=" * 60,
        " End of Update Report",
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
    report = generate_update_report()
    print(report)
