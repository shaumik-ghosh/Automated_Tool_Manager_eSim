"""
modules/installer.py
====================
Automatic Tool Installation Manager for Automated Tool Manager for eSim.

This module helps users PLAN and EXECUTE installations of missing eSim
dependencies.  It integrates with tool_detector.py for pre- and
post-installation verification.

Safety contract
---------------
* No command is ever executed without explicit user confirmation
  (unless dry_run=True, in which case nothing runs at all).
* No destructive or system-modifying commands are issued automatically.
* Every command is printed before the user is asked to confirm.
* Installation output (stdout + stderr) is captured and returned.
* All activity is written to the Python logging subsystem; callers may
  attach a file handler to persist the log to logs/.
"""

import logging
import platform
import subprocess
import sys
import os
from typing import Optional

# Reuse the detection module — no code duplication.
from modules.tool_detector import detect_all_tools

# ---------------------------------------------------------------------------
# Module-level logger
# ---------------------------------------------------------------------------
logger = logging.getLogger(__name__)
logger.addHandler(logging.NullHandler())   # library-safe default


# ===========================================================================
# OS detection
# ===========================================================================

class OSFamily:
    """String constants for the supported OS families."""
    WINDOWS = "windows"
    UBUNTU  = "ubuntu"
    DEBIAN  = "debian"
    FEDORA  = "fedora"
    UNKNOWN = "unknown"


def detect_os() -> str:
    """
    Return a normalised OS-family string from :class:`OSFamily`.

    Uses ``platform.system()`` and reads ``/etc/os-release`` on Linux to
    distinguish Ubuntu/Debian/Fedora.

    Returns
    -------
    str
        One of the :class:`OSFamily` constants.
    """
    system = platform.system().lower()

    if system == "windows":
        return OSFamily.WINDOWS

    if system == "linux":
        # Try to read /etc/os-release for a more precise identification
        try:
            with open("/etc/os-release", encoding="utf-8") as fh:
                content = fh.read().lower()
            if "fedora" in content:
                return OSFamily.FEDORA
            if "ubuntu" in content:
                return OSFamily.UBUNTU
            if "debian" in content:
                return OSFamily.DEBIAN
        except (OSError, IOError):
            pass
        return OSFamily.UNKNOWN

    # macOS, BSD, etc.
    return OSFamily.UNKNOWN


# ===========================================================================
# Installation command database
# ===========================================================================

# Structure:
#   _INSTALL_DB[tool_key][os_family] = list of shell tokens (a single command)
#
# "tool_key" matches the keys returned by detect_all_tools()
# (lowercase, e.g. "git", "ngspice", …).
#
# Windows entries intentionally do NOT provide executable commands —
# Windows requires GUI installers or winget/choco, which we cannot safely
# automate without admin context.  Instead we provide guidance strings that
# are presented to the user.

_INSTALL_DB: dict = {
    "git": {
        OSFamily.UBUNTU:  ["sudo", "apt", "install", "-y", "git"],
        OSFamily.DEBIAN:  ["sudo", "apt", "install", "-y", "git"],
        OSFamily.FEDORA:  ["sudo", "dnf", "install", "-y", "git"],
        OSFamily.WINDOWS: None,  # guidance only
    },
    "ngspice": {
        OSFamily.UBUNTU:  ["sudo", "apt", "install", "-y", "ngspice"],
        OSFamily.DEBIAN:  ["sudo", "apt", "install", "-y", "ngspice"],
        OSFamily.FEDORA:  ["sudo", "dnf", "install", "-y", "ngspice"],
        OSFamily.WINDOWS: None,
    },
    "kicad": {
        OSFamily.UBUNTU:  ["sudo", "apt", "install", "-y", "kicad"],
        OSFamily.DEBIAN:  ["sudo", "apt", "install", "-y", "kicad"],
        OSFamily.FEDORA:  ["sudo", "dnf", "install", "-y", "kicad"],
        OSFamily.WINDOWS: None,
    },
    "verilator": {
        OSFamily.UBUNTU:  ["sudo", "apt", "install", "-y", "verilator"],
        OSFamily.DEBIAN:  ["sudo", "apt", "install", "-y", "verilator"],
        OSFamily.FEDORA:  ["sudo", "dnf", "install", "-y", "verilator"],
        OSFamily.WINDOWS: None,
    },
    "xschem": {
        OSFamily.UBUNTU:  ["sudo", "apt", "install", "-y", "xschem"],
        OSFamily.DEBIAN:  ["sudo", "apt", "install", "-y", "xschem"],
        OSFamily.FEDORA:  ["sudo", "dnf", "install", "-y", "xschem"],
        OSFamily.WINDOWS: None,
    },
    "make": {
        OSFamily.UBUNTU:  ["sudo", "apt", "install", "-y", "make"],
        OSFamily.DEBIAN:  ["sudo", "apt", "install", "-y", "make"],
        OSFamily.FEDORA:  ["sudo", "dnf", "install", "-y", "make"],
        OSFamily.WINDOWS: None,
    },
    "gcc": {
        OSFamily.UBUNTU:  ["sudo", "apt", "install", "-y", "gcc"],
        OSFamily.DEBIAN:  ["sudo", "apt", "install", "-y", "gcc"],
        OSFamily.FEDORA:  ["sudo", "dnf", "install", "-y", "gcc"],
        OSFamily.WINDOWS: None,
    },
}

# Human-readable Windows installation guidance for each tool.
_WINDOWS_GUIDANCE: dict = {
    "git": (
        "Git for Windows\n"
        "  Option 1 (winget)  : winget install --id Git.Git -e --source winget\n"
        "  Option 2 (installer): https://git-scm.com/download/win\n"
        "  After installing, restart your terminal so PATH is updated."
    ),
    "ngspice": (
        "Ngspice on Windows\n"
        "  Recommended  : Install via MSYS2\n"
        "    1. Install MSYS2 from https://www.msys2.org/\n"
        "    2. Open MSYS2 shell and run:\n"
        "         pacman -S mingw-w64-x86_64-ngspice\n"
        "  Alternative  : Download the official binary from\n"
        "                 https://ngspice.sourceforge.io/download.html"
    ),
    "kicad": (
        "KiCad on Windows\n"
        "  Option 1 (winget)  : winget install KiCad.KiCad\n"
        "  Option 2 (installer): https://www.kicad.org/download/windows/\n"
        "  After installing, restart your terminal so PATH is updated."
    ),
    "verilator": (
        "Verilator on Windows\n"
        "  Recommended  : Install via MSYS2\n"
        "    1. Install MSYS2 from https://www.msys2.org/\n"
        "    2. Open MSYS2 shell and run:\n"
        "         pacman -S mingw-w64-x86_64-verilator\n"
        "  Alternative  : Build from source — https://verilator.org/guide/latest/install.html"
    ),
    "xschem": (
        "Xschem on Windows\n"
        "  Recommended  : Install via MSYS2\n"
        "    1. Install MSYS2 from https://www.msys2.org/\n"
        "    2. Open MSYS2 shell and run:\n"
        "         pacman -S mingw-w64-x86_64-xschem\n"
        "  Alternative  : Build from source — https://xschem.sourceforge.io/stefan/index.html"
    ),
    "make": (
        "GNU Make on Windows\n"
        "  Option 1 (winget)  : winget install GnuWin32.Make\n"
        "  Option 2 (MSYS2)   :\n"
        "    1. Install MSYS2 from https://www.msys2.org/\n"
        "    2. Run: pacman -S make\n"
        "  Option 3 (Git Bash): Git for Windows includes make in its shell."
    ),
    "gcc": (
        "GCC on Windows\n"
        "  Option 1 (MSYS2, recommended):\n"
        "    1. Install MSYS2 from https://www.msys2.org/\n"
        "    2. Run: pacman -S mingw-w64-x86_64-gcc\n"
        "  Option 2 (winget)  : winget install MSYS2.MSYS2\n"
        "  Option 3 (MinGW-w64 standalone): https://www.mingw-w64.org/"
    ),
}


# ===========================================================================
# Public data types
# ===========================================================================

class InstallPlanEntry:
    """
    Represents one tool's entry in an installation plan.

    Attributes
    ----------
    tool_key   : Lowercase key used by detect_all_tools() (e.g. ``"ngspice"``).
    tool_name  : Human-readable name (e.g. ``"Ngspice"``).
    installed  : Whether the tool is currently installed.
    command    : Shell-token list to run, or ``None`` for Windows/unsupported.
    guidance   : Human-readable guidance string (populated for Windows).
    os_family  : Detected OS family string.
    supported  : ``True`` when an install command or guidance is available.
    """

    def __init__(self, tool_key: str, tool_name: str, installed: bool,
                 command: Optional[list], guidance: Optional[str],
                 os_family: str):
        self.tool_key  = tool_key
        self.tool_name = tool_name
        self.installed = installed
        self.command   = command
        self.guidance  = guidance
        self.os_family = os_family
        self.supported = (command is not None) or (guidance is not None)

    def command_string(self) -> str:
        """Return the install command as a single printable string."""
        if self.command:
            return " ".join(self.command)
        return ""

    def __repr__(self) -> str:
        return (f"InstallPlanEntry(tool={self.tool_key!r}, "
                f"installed={self.installed}, supported={self.supported})")


class InstallResult:
    """
    Outcome of a single tool installation attempt.

    Attributes
    ----------
    tool_key    : Lowercase tool key.
    tool_name   : Human-readable name.
    success     : ``True`` when the install command exited with code 0 AND
                  the post-install verification also passed.
    dry_run     : ``True`` when no command was actually executed.
    cancelled   : ``True`` when the user declined the confirmation prompt.
    stdout      : Combined stdout + stderr captured from the install command.
    error       : Human-readable error message, or ``None``.
    verified    : ``True`` if post-install tool_detector confirmed presence.
    return_code : Process return code, or ``None`` when not executed.
    """

    def __init__(self, tool_key: str, tool_name: str):
        self.tool_key    = tool_key
        self.tool_name   = tool_name
        self.success     = False
        self.dry_run     = False
        self.cancelled   = False
        self.stdout      = ""
        self.error: Optional[str] = None
        self.verified    = False
        self.return_code: Optional[int] = None

    def __repr__(self) -> str:
        return (f"InstallResult(tool={self.tool_key!r}, success={self.success}, "
                f"dry_run={self.dry_run}, cancelled={self.cancelled})")


# ===========================================================================
# Core functions
# ===========================================================================

def get_install_command(tool_name: str,
                        os_family: Optional[str] = None) -> Optional[list]:
    """
    Return the installation command token list for *tool_name* on the current
    (or specified) OS, or ``None`` if no executable command is available.

    Parameters
    ----------
    tool_name : str
        Case-insensitive tool key (e.g. ``"Git"``, ``"ngspice"``).
    os_family : str, optional
        Override the detected OS family.  Useful for testing.

    Returns
    -------
    list or None
        Shell token list (e.g. ``["sudo", "apt", "install", "-y", "git"]``)
        or ``None`` for Windows / unsupported OS / unknown tool.

    Examples
    --------
    >>> get_install_command("git", os_family="ubuntu")
    ['sudo', 'apt', 'install', '-y', 'git']
    >>> get_install_command("git", os_family="windows")
    None
    """
    key = tool_name.lower()
    if os_family is None:
        os_family = detect_os()

    tool_entry = _INSTALL_DB.get(key)
    if tool_entry is None:
        logger.warning("get_install_command: unknown tool '%s'", key)
        return None

    return tool_entry.get(os_family)   # may be None for Windows/unknown


def get_install_plan(detection_results: Optional[dict] = None,
                     os_family: Optional[str] = None) -> list:
    """
    Build an installation plan for all *missing* eSim tools.

    Parameters
    ----------
    detection_results : dict, optional
        Pre-computed results from :func:`~modules.tool_detector.detect_all_tools`.
        When omitted, the function calls ``detect_all_tools()`` internally.
    os_family : str, optional
        Override the detected OS family.  Useful for testing.

    Returns
    -------
    list[InstallPlanEntry]
        One entry per missing tool that the installer knows about.
        Tools that are already installed are excluded.

    Example
    -------
    >>> plan = get_install_plan()
    >>> for entry in plan:
    ...     print(entry.tool_name, entry.command_string())
    """
    if detection_results is None:
        detection_results = detect_all_tools()
    if os_family is None:
        os_family = detect_os()

    plan: list = []

    # Python is always present and cannot be installed via this module.
    # Iterate only over tools that have entries in _INSTALL_DB.
    for tool_key in _INSTALL_DB:
        result = detection_results.get(tool_key)
        if result is None:
            # Tool not in detection results — treat as unknown
            continue

        if result["installed"]:
            logger.debug("get_install_plan: '%s' is already installed, skipping.", tool_key)
            continue

        command  = get_install_command(tool_key, os_family=os_family)
        guidance = _WINDOWS_GUIDANCE.get(tool_key) if os_family == OSFamily.WINDOWS else None

        entry = InstallPlanEntry(
            tool_key  = tool_key,
            tool_name = result["name"],
            installed = False,
            command   = command,
            guidance  = guidance,
            os_family = os_family,
        )
        plan.append(entry)
        logger.info("get_install_plan: '%s' queued for installation.", tool_key)

    return plan


def verify_installation(tool_name: str) -> bool:
    """
    Re-run tool detection for a single tool to confirm it is now installed.

    Parameters
    ----------
    tool_name : str
        Case-insensitive tool key.

    Returns
    -------
    bool
        ``True`` if the tool is detected as installed.
    """
    key = tool_name.lower()
    results = detect_all_tools()
    tool = results.get(key)
    if tool is None:
        logger.warning("verify_installation: '%s' not in detection registry.", key)
        return False
    installed = bool(tool["installed"])
    logger.info("verify_installation: '%s' installed=%s", key, installed)
    return installed


def install_tool(tool_name: str,
                 dry_run: bool = False,
                 confirm_callback=None,
                 os_family: Optional[str] = None) -> InstallResult:
    """
    Attempt to install a single tool, with safety guards.

    Safety rules
    ------------
    * The exact command is always shown before execution.
    * Execution is gated behind *confirm_callback* (defaults to a
      ``input()`` prompt when running interactively).
    * ``dry_run=True`` prints the command but never runs it.
    * On Windows, no command is executed — guidance is printed instead.
    * Post-install verification is performed automatically.
    * All activity is logged via the ``modules.installer`` logger.

    Parameters
    ----------
    tool_name : str
        Case-insensitive tool key (e.g. ``"ngspice"``).
    dry_run : bool
        When ``True``, the command is displayed but NOT executed.
    confirm_callback : callable(prompt: str) -> str, optional
        Called with a yes/no prompt string; must return ``"y"`` or ``"n"``
        (or any string starting with ``"y"``/``"n"``).
        Defaults to the built-in ``input()`` for interactive use.
        In tests, pass a callable that returns ``"y"`` or ``"n"``.
    os_family : str, optional
        Override the detected OS family.  Useful for testing.

    Returns
    -------
    InstallResult
        Detailed outcome object.  Check ``.success``, ``.dry_run``,
        ``.cancelled``, ``.error``, and ``.stdout``.
    """
    key       = tool_name.lower()
    os_family = os_family or detect_os()

    # Resolve human-readable name from the detection DB
    detection = detect_all_tools()
    tool_info = detection.get(key)
    display_name = tool_info["name"] if tool_info else key.capitalize()

    result = InstallResult(tool_key=key, tool_name=display_name)

    # --- 1. Already installed? ---
    if tool_info and tool_info["installed"]:
        result.success  = True
        result.verified = True
        result.error    = f"{display_name} is already installed ({tool_info.get('version', 'unknown version')})."
        logger.info("install_tool: '%s' already installed — nothing to do.", key)
        return result

    # --- 2. Unknown tool? ---
    if key not in _INSTALL_DB:
        result.error = f"'{key}' is not a recognised tool in the installer database."
        logger.warning("install_tool: unknown tool '%s'.", key)
        return result

        # --- 3. Windows: provide guidance only ---
    if os_family == OSFamily.WINDOWS:
        guidance = _WINDOWS_GUIDANCE.get(
            key,
            "No Windows guidance available for this tool."
        )

        if dry_run:
            result.dry_run = True
            result.stdout = (
                f"[DRY-RUN] Installation preview for {display_name}\n\n"
                "Automatic installation is not supported on Windows.\n\n"
                f"{guidance}"
            )
            logger.info(
                "install_tool (dry_run): Windows guidance shown for '%s'.",
                key
            )
        else:
            result.error = (
                f"Automatic installation is not supported on Windows "
                f"for {display_name}.\n\n{guidance}"
            )
            logger.info(
                "install_tool: Windows guidance shown for '%s'.",
                key
            )

        return result

    # --- 4. No command for this OS? ---
    command = get_install_command(key, os_family=os_family)
    if not command:
        result.error = (
            f"No installation command is available for {display_name} "
            f"on '{os_family}'."
        )
        logger.warning("install_tool: no command for '%s' on '%s'.", key, os_family)
        return result

    cmd_str = " ".join(command)

    # --- 5. Dry run ---
    if dry_run:
        result.dry_run = True
        result.stdout  = f"[DRY RUN] Would execute: {cmd_str}"
        logger.info("install_tool (dry_run): '%s' -> %s", key, cmd_str)
        return result

    # --- 6. User confirmation ---
    prompt = (
        f"\nAbout to install: {display_name}\n"
        f"Command         : {cmd_str}\n"
        f"Confirm? [y/N]  : "
    )

    if confirm_callback is None:
        confirm_callback = input   # interactive fallback

    try:
        answer = confirm_callback(prompt)
    except (EOFError, KeyboardInterrupt):
        answer = "n"

    if not str(answer).strip().lower().startswith("y"):
        result.cancelled = True
        result.error     = f"Installation of {display_name} was cancelled by the user."
        logger.info("install_tool: installation of '%s' cancelled.", key)
        return result

    # --- 7. Execute ---
    logger.info("install_tool: executing: %s", cmd_str)
    try:
        proc = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=300,          # 5-minute cap per tool
        )
        result.return_code = proc.returncode
        result.stdout      = proc.stdout.decode("utf-8", errors="replace")

        if proc.returncode != 0:
            result.error = (
                f"Installation command exited with code {proc.returncode}.\n"
                f"Output:\n{result.stdout}"
            )
            logger.error("install_tool: '%s' failed (rc=%d).", key, proc.returncode)
            return result

    except FileNotFoundError:
        result.error = f"Package manager not found. Cannot run: {cmd_str}"
        logger.error("install_tool: package manager not found for '%s'.", key)
        return result
    except PermissionError as exc:
        result.error = f"Permission denied running: {cmd_str}\nDetails: {exc}"
        logger.error("install_tool: permission error for '%s': %s", key, exc)
        return result
    except subprocess.TimeoutExpired:
        result.error = f"Installation timed out after 300 seconds: {cmd_str}"
        logger.error("install_tool: timeout for '%s'.", key)
        return result
    except subprocess.SubprocessError as exc:
        result.error = f"Subprocess error: {exc}"
        logger.error("install_tool: subprocess error for '%s': %s", key, exc)
        return result

    # --- 8. Post-install verification ---
    result.verified = verify_installation(key)
    if not result.verified:
        result.error = (
            f"{display_name} installation command succeeded (exit 0) but the "
            f"executable was not found on PATH afterwards. "
            f"You may need to restart your terminal or update PATH."
        )
        logger.warning("install_tool: '%s' installed but not found on PATH.", key)
        return result

    result.success = True
    logger.info("install_tool: '%s' installed and verified successfully.", key)
    return result


# ===========================================================================
# Report helper
# ===========================================================================

def generate_install_report(plan: Optional[list] = None,
                             os_family: Optional[str] = None) -> str:
    """
    Generate a human-readable installation plan report.

    Parameters
    ----------
    plan : list[InstallPlanEntry], optional
        Pre-built plan from :func:`get_install_plan`.  When omitted the
        function calls ``get_install_plan()`` internally.
    os_family : str, optional
        Passed through to :func:`get_install_plan` when *plan* is omitted.

    Returns
    -------
    str
        Formatted report string.
    """
    if plan is None:
        plan = get_install_plan(os_family=os_family)
    if os_family is None:
        os_family = detect_os()

    lines = [
        "=" * 60,
        " Automated Tool Manager for eSim -- Installation Plan",
        "=" * 60,
        f"  OS family : {os_family}",
        f"  Missing   : {len(plan)} tool(s)",
        "-" * 60,
    ]

    if not plan:
        lines.append("\n  All required tools are already installed.")
    else:
        for entry in plan:
            lines.append(f"\n  Tool      : {entry.tool_name}")
            lines.append(f"  OS        : {entry.os_family}")
            if entry.command:
                lines.append(f"  Command   : {entry.command_string()}")
            elif entry.guidance:
                for i, gline in enumerate(entry.guidance.splitlines()):
                    prefix = "  Guidance  : " if i == 0 else "              "
                    lines.append(f"{prefix}{gline}")
            else:
                lines.append("  Command   : [not available for this OS]")

    lines += [
        "\n" + "=" * 60,
        " End of Installation Plan",
        "=" * 60,
    ]
    return "\n".join(lines)


# ===========================================================================
# CLI entry-point
# ===========================================================================

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
                        format="%(levelname)s  %(name)s: %(message)s")
    report = generate_install_report()
    print(report)
