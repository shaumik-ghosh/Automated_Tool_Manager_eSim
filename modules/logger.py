"""
modules/logger.py
=================
Centralised logging system for Automated Tool Manager for eSim.

Features
--------
* Single application-wide root logger under the name ``"esim_tool_manager"``.
* Console handler (stream → stdout).
* Optional rotating file handler (RotatingFileHandler).
* Configurable level, file size cap and backup count — all sourced from
  ``modules.configuration.ConfigManager`` so they stay in sync with the
  user's settings.json.
* Idempotent ``setup_logger()`` — calling it multiple times never adds
  duplicate handlers.
* Helper functions for common operations (read_logs, clear_logs, etc.).

Usage
-----
    from modules.logger import setup_logger, get_logger

    setup_logger()   # call once at application start
    log = get_logger(__name__)
    log.info("eSim Tool Manager started.")
"""

import logging
import logging.handlers
import os
import sys
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Project root (this file lives in modules/)
# ---------------------------------------------------------------------------
_MODULE_DIR   = Path(__file__).resolve().parent
_PROJECT_ROOT = _MODULE_DIR.parent

# Logger name used throughout the entire application
APP_LOGGER_NAME = "esim_tool_manager"

# Valid log levels as strings
VALID_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}

# ---------------------------------------------------------------------------
# Internal state
# ---------------------------------------------------------------------------
_setup_done: bool = False


# ===========================================================================
# Public API
# ===========================================================================

def setup_logger(config_manager=None,
                 log_dir: Optional[str] = None,
                 log_filename: Optional[str] = None,
                 level: Optional[str] = None,
                 log_to_file: Optional[bool] = None,
                 max_bytes: Optional[int] = None,
                 backup_count: Optional[int] = None,
                 force: bool = False) -> logging.Logger:
    """
    Configure the application-wide logger.

    Parameters
    ----------
    config_manager : ConfigManager, optional
        When supplied, settings are read from it.  Explicit keyword
        arguments override the config values.
    log_dir : str, optional
        Directory for the log file.  Defaults to config ``logging.log_directory``.
    log_filename : str, optional
        Log filename.  Defaults to config ``logging.log_filename``.
    level : str, optional
        Logging level string.  Defaults to config ``logging.level``.
    log_to_file : bool, optional
        Whether to write to a file.  Defaults to config ``logging.log_to_file``.
    max_bytes : int, optional
        Max log file size in bytes.  Defaults to config ``logging.max_log_size_mb * 1024*1024``.
    backup_count : int, optional
        Number of rotated backups.  Defaults to config ``logging.backup_count``.
    force : bool
        When ``True``, remove existing handlers and re-configure even if
        ``setup_logger`` has been called before.  Useful in tests.

    Returns
    -------
    logging.Logger
        The configured application logger.
    """
    global _setup_done

    logger = logging.getLogger(APP_LOGGER_NAME)

    # --- Idempotency guard ---
    if _setup_done and not force:
        return logger

    # --- Remove existing handlers (idempotency / force re-init) ---
    if logger.handlers:
        for h in list(logger.handlers):
            try:
                h.close()
            except Exception:
                pass
        logger.handlers.clear()

    # --- Resolve settings ---
    cfg_level        = "INFO"
    cfg_log_to_file  = True
    cfg_log_dir      = "logs"
    cfg_log_filename = "tool_manager.log"
    cfg_max_mb       = 5
    cfg_backup_count = 3

    if config_manager is not None:
        try:
            cfg_level        = config_manager.get_setting("logging.level", "INFO")
            cfg_log_to_file  = config_manager.get_setting("logging.log_to_file", True)
            cfg_log_dir      = config_manager.get_setting("logging.log_directory", "logs")
            cfg_log_filename = config_manager.get_setting("logging.log_filename", "tool_manager.log")
            cfg_max_mb       = config_manager.get_setting("logging.max_log_size_mb", 5)
            cfg_backup_count = config_manager.get_setting("logging.backup_count", 3)
        except Exception:
            pass   # fall back to defaults

    resolved_level        = (level        or cfg_level).upper()
    resolved_log_to_file  = log_to_file   if log_to_file  is not None else cfg_log_to_file
    resolved_dir          = log_dir       or cfg_log_dir
    resolved_filename     = log_filename  or cfg_log_filename
    resolved_max_bytes    = max_bytes     or (cfg_max_mb * 1024 * 1024)
    resolved_backup_count = backup_count  if backup_count is not None else cfg_backup_count

    if resolved_level not in VALID_LEVELS:
        resolved_level = "INFO"

    numeric_level = getattr(logging, resolved_level, logging.INFO)
    logger.setLevel(numeric_level)

    fmt = logging.Formatter(
        fmt="%(asctime)s  %(levelname)-8s  %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # --- Console handler ---
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(numeric_level)
    console_handler.setFormatter(fmt)
    logger.addHandler(console_handler)

    # --- File handler ---
    if resolved_log_to_file:
        log_path = _resolve_log_path(resolved_dir, resolved_filename)
        if log_path is not None:
            try:
                file_handler = logging.handlers.RotatingFileHandler(
                    filename=str(log_path),
                    maxBytes=resolved_max_bytes,
                    backupCount=resolved_backup_count,
                    encoding="utf-8",
                )
                file_handler.setLevel(numeric_level)
                file_handler.setFormatter(fmt)
                logger.addHandler(file_handler)
            except (OSError, PermissionError) as exc:
                logger.warning("setup_logger: cannot create file handler: %s", exc)

    # Prevent log records from propagating to the root logger
    logger.propagate = False
    _setup_done = True

    logger.info("Logger initialised — level=%s, file=%s",
                resolved_level, resolved_log_to_file)
    return logger


def get_logger(name: str = "") -> logging.Logger:
    """
    Return a child logger of the application logger.

    Parameters
    ----------
    name : str
        Typically ``__name__`` of the calling module.

    Returns
    -------
    logging.Logger
        A child of the ``esim_tool_manager`` logger.
    """
    if not name or name == APP_LOGGER_NAME:
        return logging.getLogger(APP_LOGGER_NAME)
    return logging.getLogger(f"{APP_LOGGER_NAME}.{name}")


def set_log_level(level: str) -> bool:
    """
    Change the logging level at runtime for all existing handlers.

    Parameters
    ----------
    level : str
        One of ``"DEBUG"``, ``"INFO"``, ``"WARNING"``, ``"ERROR"``,
        ``"CRITICAL"``.

    Returns
    -------
    bool
        ``True`` on success, ``False`` if *level* is invalid.
    """
    level_upper = level.upper()
    if level_upper not in VALID_LEVELS:
        return False
    numeric = getattr(logging, level_upper)
    logger  = logging.getLogger(APP_LOGGER_NAME)
    logger.setLevel(numeric)
    for h in logger.handlers:
        h.setLevel(numeric)
    return True


def get_log_file_path(config_manager=None,
                      log_dir: Optional[str] = None,
                      log_filename: Optional[str] = None) -> Optional[Path]:
    """
    Return the absolute path to the current log file, or ``None`` if
    file logging is disabled / path cannot be resolved.

    Parameters
    ----------
    config_manager : ConfigManager, optional
    log_dir : str, optional
    log_filename : str, optional
    """
    resolved_dir      = log_dir
    resolved_filename = log_filename

    if config_manager is not None:
        try:
            if not resolved_dir:
                resolved_dir = config_manager.get_setting(
                    "logging.log_directory", "logs")
            if not resolved_filename:
                resolved_filename = config_manager.get_setting(
                    "logging.log_filename", "tool_manager.log")
        except Exception:
            pass

    return _resolve_log_path(
        resolved_dir or "logs",
        resolved_filename or "tool_manager.log",
        create_dir=False,
    )


def read_logs(config_manager=None,
              log_dir: Optional[str] = None,
              log_filename: Optional[str] = None,
              tail: int = 500) -> str:
    """
    Read the last *tail* lines from the log file.

    Parameters
    ----------
    config_manager : ConfigManager, optional
    log_dir : str, optional
    log_filename : str, optional
    tail : int
        Maximum number of lines to return.

    Returns
    -------
    str
        Log content, or an informational message if unavailable.
    """
    path = get_log_file_path(config_manager, log_dir, log_filename)
    if path is None or not path.is_file():
        return f"Log file not found: {path or '(unknown path)'}"
    try:
        text  = path.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        if tail and len(lines) > tail:
            lines = lines[-tail:]
        return "\n".join(lines)
    except PermissionError:
        return f"Permission denied reading log file: {path}"
    except OSError as exc:
        return f"Cannot read log file: {exc}"


def clear_logs(config_manager=None,
               log_dir: Optional[str] = None,
               log_filename: Optional[str] = None) -> bool:
    """
    Clear (truncate) the log file.

    Returns
    -------
    bool
        ``True`` on success, ``False`` on any error.
    """
    path = get_log_file_path(config_manager, log_dir, log_filename)
    if path is None:
        return False
    if not path.is_file():
        return True  # already empty / doesn't exist
    try:
        path.write_text("", encoding="utf-8")
        return True
    except (PermissionError, OSError):
        return False


# ===========================================================================
# Internal helpers
# ===========================================================================

def _resolve_log_path(log_dir: str,
                      log_filename: str,
                      create_dir: bool = True) -> Optional[Path]:
    """
    Resolve *log_dir* relative to the project root (if not absolute)
    and return the full path.  Optionally creates the directory.
    Returns ``None`` when the directory cannot be created.
    """
    p = Path(log_dir)
    if not p.is_absolute():
        p = _PROJECT_ROOT / p

    if create_dir:
        try:
            p.mkdir(parents=True, exist_ok=True)
        except (OSError, PermissionError):
            return None

    return p / log_filename
