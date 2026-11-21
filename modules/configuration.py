"""
modules/configuration.py
========================
Configuration Manager for Automated Tool Manager for eSim.

Provides centralised load / save / validate / backup / restore operations
for the application settings stored in ``config/settings.json``.

Design principles
-----------------
* The JSON file is the single source of truth; in-memory state always
  mirrors it after a successful load or save.
* All file I/O goes through ``pathlib.Path`` for portability.
* No write operation touches the live config without calling
  ``validate_config()`` first.
* Backups are timestamped copies in ``config/backups/``; a configurable
  maximum count is enforced with the oldest deleted first.
* The module is GUI-agnostic: it exposes a plain Python API so the
  dashboard (future) can call it without coupling.
* All activity is logged via the ``modules.configuration`` logger.

Relationship to other modules
------------------------------
* ``installer.py``, ``updater.py``, ``compatibility.py`` can call
  ``get_setting()`` for timeouts, dry-run defaults, etc.
* The compatibility config (``tool_compatibility.json``) is entirely
  separate and is **never** read or written here.
"""

import json
import logging
import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

# ---------------------------------------------------------------------------
# Logger
# ---------------------------------------------------------------------------
logger = logging.getLogger(__name__)
logger.addHandler(logging.NullHandler())

# ---------------------------------------------------------------------------
# Project-root relative paths
# ---------------------------------------------------------------------------
_MODULE_DIR   = Path(__file__).resolve().parent
_PROJECT_ROOT = _MODULE_DIR.parent

DEFAULT_CONFIG_PATH  = _PROJECT_ROOT / "config" / "settings.json"
DEFAULT_BACKUP_DIR   = _PROJECT_ROOT / "config" / "backups"

# ---------------------------------------------------------------------------
# Valid option sets used during validation
# ---------------------------------------------------------------------------
_VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
_VALID_OS_VALUES  = {"auto", "ubuntu", "debian", "fedora", "windows", "unknown"}
_VALID_PKG_MGRS   = {"auto", "apt", "dnf"}

# ---------------------------------------------------------------------------
# Default configuration  (also used by reset_config)
# ---------------------------------------------------------------------------
DEFAULT_CONFIG: dict = {
    "application": {
        "name":        "Automated Tool Manager for eSim",
        "version":     "1.0.0",
        "description": "Automated dependency management tool for eSim (FOSSEE, IIT Bombay)",
    },
    "environment": {
        "default_os":               "auto",
        "preferred_package_manager": "auto",
    },
    "timeouts": {
        "installation_timeout": 300,
        "update_timeout":       300,
        "detection_timeout":    10,
        "query_timeout":        15,
    },
    "logging": {
        "level":           "INFO",
        "log_to_file":     True,
        "log_directory":   "logs",
        "log_filename":    "tool_manager.log",
        "max_log_size_mb": 5,
        "backup_count":    3,
    },
    "behaviour": {
        "auto_check_updates":     False,
        "confirm_before_install": True,
        "confirm_before_update":  True,
        "dry_run_default":        False,
        "show_detailed_errors":   True,
    },
    "tool_paths": {
        "python":    "",
        "git":       "",
        "ngspice":   "",
        "kicad":     "",
        "verilator": "",
        "xschem":    "",
        "make":      "",
        "gcc":       "",
    },
    "backup": {
        "backup_directory": "config/backups",
        "max_backups":      5,
    },
}

# ---------------------------------------------------------------------------
# Validation rules
# ---------------------------------------------------------------------------
# Maps dot-notation key path → (expected_type_or_types, extra_check_fn_or_None)
# The extra check receives the value and returns (True, "") or (False, reason).

def _check_log_level(v: Any):
    if str(v).upper() not in _VALID_LOG_LEVELS:
        return False, f"logging.level must be one of {sorted(_VALID_LOG_LEVELS)}, got '{v}'"
    return True, ""

def _check_positive_int(v: Any):
    if not isinstance(v, int) or v <= 0:
        return False, f"Value must be a positive integer, got {v!r}"
    return True, ""

def _check_bool(v: Any):
    if not isinstance(v, bool):
        return False, f"Value must be a boolean (true/false), got {v!r}"
    return True, ""

def _check_default_os(v: Any):
    if str(v).lower() not in _VALID_OS_VALUES:
        return False, f"environment.default_os must be one of {sorted(_VALID_OS_VALUES)}, got '{v}'"
    return True, ""

def _check_pkg_mgr(v: Any):
    if str(v).lower() not in _VALID_PKG_MGRS:
        return False, f"environment.preferred_package_manager must be one of {sorted(_VALID_PKG_MGRS)}, got '{v}'"
    return True, ""

def _check_non_negative_int(v: Any):
    if not isinstance(v, int) or v < 0:
        return False, f"Value must be a non-negative integer, got {v!r}"
    return True, ""

_VALIDATION_RULES: list = [
    # (dot-path, expected_types, extra_check)
    ("application.name",                    str,   None),
    ("application.version",                 str,   None),
    ("environment.default_os",              str,   _check_default_os),
    ("environment.preferred_package_manager", str, _check_pkg_mgr),
    ("timeouts.installation_timeout",       int,   _check_positive_int),
    ("timeouts.update_timeout",             int,   _check_positive_int),
    ("timeouts.detection_timeout",          int,   _check_positive_int),
    ("timeouts.query_timeout",              int,   _check_positive_int),
    ("logging.level",                       str,   _check_log_level),
    ("logging.log_to_file",                 bool,  _check_bool),
    ("logging.log_directory",               str,   None),
    ("logging.log_filename",                str,   None),
    ("logging.max_log_size_mb",             int,   _check_positive_int),
    ("logging.backup_count",                int,   _check_non_negative_int),
    ("behaviour.auto_check_updates",        bool,  _check_bool),
    ("behaviour.confirm_before_install",    bool,  _check_bool),
    ("behaviour.confirm_before_update",     bool,  _check_bool),
    ("behaviour.dry_run_default",           bool,  _check_bool),
    ("behaviour.show_detailed_errors",      bool,  _check_bool),
    ("backup.backup_directory",             str,   None),
    ("backup.max_backups",                  int,   _check_positive_int),
]


# ===========================================================================
# Internal helpers
# ===========================================================================

def _deep_get(d: dict, dot_path: str) -> Any:
    """Retrieve a value by dot-notation path, e.g. ``"logging.level"``."""
    keys = dot_path.split(".")
    cur = d
    for k in keys:
        if not isinstance(cur, dict) or k not in cur:
            raise KeyError(f"Key path '{dot_path}' not found in config.")
        cur = cur[k]
    return cur


def _deep_set(d: dict, dot_path: str, value: Any) -> None:
    """Set a value by dot-notation path, creating intermediate dicts as needed."""
    keys = dot_path.split(".")
    cur = d
    for k in keys[:-1]:
        cur = cur.setdefault(k, {})
    cur[keys[-1]] = value


def _deep_merge(base: dict, override: dict) -> dict:
    """
    Recursively merge *override* into a deep copy of *base*.
    Keys present in *base* but absent in *override* are preserved.
    """
    import copy
    result = copy.deepcopy(base)
    for k, v in override.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


def _make_timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


# ===========================================================================
# ConfigManager class
# ===========================================================================

class ConfigManager:
    """
    Centralised configuration manager for Automated Tool Manager for eSim.

    Usage
    -----
    ::

        from modules.configuration import ConfigManager
        cfg = ConfigManager()
        cfg.load_config()

        timeout = cfg.get_setting("timeouts.installation_timeout")
        cfg.update_setting("behaviour.dry_run_default", True)
        cfg.save_config()

        cfg.backup_config()
        cfg.restore_config("config/backups/settings_20260101_120000.json")

    Parameters
    ----------
    config_path : Path or str, optional
        Path to the JSON settings file.  Defaults to
        ``config/settings.json`` relative to the project root.
    backup_dir : Path or str, optional
        Directory where backups are stored.  Defaults to
        ``config/backups/`` relative to the project root.
    """

    def __init__(self,
                 config_path: Optional[Any] = None,
                 backup_dir:  Optional[Any] = None):
        self._config_path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
        self._backup_dir  = Path(backup_dir)  if backup_dir  else DEFAULT_BACKUP_DIR
        self._config: dict = {}
        self._loaded: bool = False

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def config_path(self) -> Path:
        return self._config_path

    @property
    def backup_dir(self) -> Path:
        return self._backup_dir

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    # ------------------------------------------------------------------
    # load_config
    # ------------------------------------------------------------------

    def load_config(self) -> dict:
        """
        Load settings from the JSON file.

        If the file does not exist, the default config is returned (and
        the loaded flag is set to True).  The file is NOT created
        automatically — call :meth:`save_config` for that.

        Returns
        -------
        dict
            The loaded (and merged-with-defaults) configuration dict.

        Raises
        ------
        Does NOT raise.  Errors are logged and the default config is
        returned so the application can always start.
        """
        if not self._config_path.is_file():
            logger.warning(
                "load_config: '%s' not found — using defaults.", self._config_path)
            self._config = _deep_merge({}, DEFAULT_CONFIG)
            self._loaded = True
            return self._config

        try:
            with self._config_path.open(encoding="utf-8") as fh:
                raw = json.load(fh)
        except json.JSONDecodeError as exc:
            logger.error("load_config: invalid JSON in '%s': %s",
                         self._config_path, exc)
            self._config = _deep_merge({}, DEFAULT_CONFIG)
            self._loaded = True
            return self._config
        except PermissionError as exc:
            logger.error("load_config: permission denied reading '%s': %s",
                         self._config_path, exc)
            self._config = _deep_merge({}, DEFAULT_CONFIG)
            self._loaded = True
            return self._config
        except OSError as exc:
            logger.error("load_config: cannot read '%s': %s",
                         self._config_path, exc)
            self._config = _deep_merge({}, DEFAULT_CONFIG)
            self._loaded = True
            return self._config

        # Strip comment key if present, then merge over defaults so any
        # newly added default keys appear even in older config files.
        raw.pop("_comment", None)
        self._config = _deep_merge(DEFAULT_CONFIG, raw)
        self._loaded = True
        logger.info("load_config: loaded from '%s'.", self._config_path)
        return self._config

    # ------------------------------------------------------------------
    # save_config
    # ------------------------------------------------------------------

    def save_config(self, config: Optional[dict] = None) -> bool:
        """
        Validate and write the current (or supplied) config to the JSON file.

        Parameters
        ----------
        config : dict, optional
            Config dict to save.  When omitted the in-memory ``_config``
            is saved.

        Returns
        -------
        bool
            ``True`` on success, ``False`` on any error.
        """
        to_save = config if config is not None else self._config

        # Validate before writing
        errors = self._run_validation(to_save)
        if errors:
            logger.error("save_config: validation failed — not saving.\n  %s",
                         "\n  ".join(errors))
            return False

        try:
            self._config_path.parent.mkdir(parents=True, exist_ok=True)
            with self._config_path.open("w", encoding="utf-8") as fh:
                json.dump(to_save, fh, indent=2)
            if config is not None:
                self._config = to_save
            logger.info("save_config: saved to '%s'.", self._config_path)
            return True
        except PermissionError as exc:
            logger.error("save_config: permission denied writing '%s': %s",
                         self._config_path, exc)
            return False
        except OSError as exc:
            logger.error("save_config: cannot write '%s': %s",
                         self._config_path, exc)
            return False

    # ------------------------------------------------------------------
    # get_setting / update_setting
    # ------------------------------------------------------------------

    def get_setting(self, key_path: str, default: Any = None) -> Any:
        """
        Return the value at *key_path* (dot-notation).

        Parameters
        ----------
        key_path : str
            Dot-separated path, e.g. ``"timeouts.installation_timeout"``.
        default : Any
            Returned when the key is absent.  Defaults to ``None``.

        Returns
        -------
        Any
        """
        if not self._loaded:
            self.load_config()
        try:
            return _deep_get(self._config, key_path)
        except KeyError:
            logger.debug("get_setting: key '%s' not found — returning default.", key_path)
            return default

    def update_setting(self, key_path: str, value: Any) -> bool:
        """
        Update a single setting in memory AND validate the full config.

        The change is **not** persisted until :meth:`save_config` is called.

        Parameters
        ----------
        key_path : str
            Dot-separated path, e.g. ``"behaviour.dry_run_default"``.
        value : Any
            New value.

        Returns
        -------
        bool
            ``True`` if the in-memory config was updated and validation passed,
            ``False`` otherwise.
        """
        if not self._loaded:
            self.load_config()

        import copy
        tentative = copy.deepcopy(self._config)
        _deep_set(tentative, key_path, value)

        errors = self._run_validation(tentative)
        if errors:
            logger.warning("update_setting: validation failed for '%s'=%r:\n  %s",
                           key_path, value, "\n  ".join(errors))
            return False

        self._config = tentative
        logger.info("update_setting: '%s' → %r", key_path, value)
        return True

    # ------------------------------------------------------------------
    # reset_config
    # ------------------------------------------------------------------

    def reset_config(self, confirm_callback=None) -> bool:
        """
        Reset the in-memory config to built-in defaults.

        Parameters
        ----------
        confirm_callback : callable(prompt) -> str, optional
            Called with a confirmation prompt; must return a string
            starting with ``"y"`` to proceed.  When ``None`` the reset
            happens automatically (suitable for testing).

        Returns
        -------
        bool
            ``True`` if the config was reset, ``False`` if cancelled.
        """
        if confirm_callback is not None:
            try:
                answer = confirm_callback(
                    "\nReset all settings to defaults? This cannot be undone."
                    "\nConfirm? [y/N]: "
                )
            except (EOFError, KeyboardInterrupt):
                answer = "n"
            if not str(answer).strip().lower().startswith("y"):
                logger.info("reset_config: cancelled by user.")
                return False

        import copy
        self._config = copy.deepcopy(DEFAULT_CONFIG)
        self._loaded = True
        logger.info("reset_config: reset to defaults.")
        return True

    # ------------------------------------------------------------------
    # validate_config
    # ------------------------------------------------------------------

    def validate_config(self, config: Optional[dict] = None) -> list:
        """
        Validate the supplied (or current) config against all rules.

        Parameters
        ----------
        config : dict, optional
            Config to validate.  Defaults to the in-memory ``_config``.

        Returns
        -------
        list[str]
            List of error message strings.  Empty list means valid.
        """
        cfg = config if config is not None else self._config
        return self._run_validation(cfg)

    def _run_validation(self, cfg: dict) -> list:
        """Internal: run all validation rules, return list of error strings."""
        errors = []
        for dot_path, expected_type, extra_check in _VALIDATION_RULES:
            try:
                value = _deep_get(cfg, dot_path)
            except KeyError:
                errors.append(f"Missing required key: '{dot_path}'")
                continue

            if not isinstance(value, expected_type):
                errors.append(
                    f"'{dot_path}': expected {expected_type.__name__}, "
                    f"got {type(value).__name__} ({value!r})"
                )
                continue

            if extra_check is not None:
                ok, reason = extra_check(value)
                if not ok:
                    errors.append(f"'{dot_path}': {reason}")

        return errors

    # ------------------------------------------------------------------
    # backup_config / restore_config
    # ------------------------------------------------------------------

    def backup_config(self) -> Optional[Path]:
        """
        Create a timestamped backup of the current config file.

        The backup is written to ``<backup_dir>/settings_<timestamp>.json``.
        Old backups beyond ``backup.max_backups`` are removed automatically.

        Returns
        -------
        Path or None
            Path to the created backup file, or None on failure.
        """
        if not self._config_path.is_file():
            logger.warning("backup_config: source file '%s' does not exist.",
                           self._config_path)
            return None

        try:
            self._backup_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.error("backup_config: cannot create backup dir '%s': %s",
                         self._backup_dir, exc)
            return None

        timestamp   = _make_timestamp()
        backup_name = f"settings_{timestamp}.json"
        backup_path = self._backup_dir / backup_name

        try:
            shutil.copy2(str(self._config_path), str(backup_path))
            logger.info("backup_config: saved to '%s'.", backup_path)
        except (OSError, shutil.Error) as exc:
            logger.error("backup_config: copy failed: %s", exc)
            return None

        # Enforce max backups
        max_backups = self.get_setting("backup.max_backups", 5)
        self._prune_backups(max_backups)

        return backup_path

    def restore_config(self, backup_path: Any,
                       confirm_callback=None) -> bool:
        """
        Restore the configuration from a backup file.

        Parameters
        ----------
        backup_path : Path or str
            Path to the backup JSON file to restore from.
        confirm_callback : callable(prompt) -> str, optional
            Confirmation gate; behaves the same as in :meth:`reset_config`.
            When ``None`` the restore happens without prompting.

        Returns
        -------
        bool
            ``True`` on success, ``False`` on any failure or cancellation.
        """
        backup_path = Path(backup_path)

        if not backup_path.is_file():
            logger.error("restore_config: backup file '%s' not found.", backup_path)
            return False

        # Validate backup JSON before restoring
        try:
            with backup_path.open(encoding="utf-8") as fh:
                candidate = json.load(fh)
        except json.JSONDecodeError as exc:
            logger.error("restore_config: invalid JSON in backup '%s': %s",
                         backup_path, exc)
            return False
        except OSError as exc:
            logger.error("restore_config: cannot read backup '%s': %s",
                         backup_path, exc)
            return False

        merged   = _deep_merge(DEFAULT_CONFIG, candidate)
        errors   = self._run_validation(merged)
        if errors:
            logger.error(
                "restore_config: backup '%s' failed validation:\n  %s",
                backup_path, "\n  ".join(errors))
            return False

        if confirm_callback is not None:
            try:
                answer = confirm_callback(
                    f"\nRestore configuration from '{backup_path}'?"
                    "\nThis will overwrite current settings."
                    "\nConfirm? [y/N]: "
                )
            except (EOFError, KeyboardInterrupt):
                answer = "n"
            if not str(answer).strip().lower().startswith("y"):
                logger.info("restore_config: cancelled by user.")
                return False

        try:
            shutil.copy2(str(backup_path), str(self._config_path))
        except (OSError, shutil.Error) as exc:
            logger.error("restore_config: failed to copy backup: %s", exc)
            return False

        self._config = merged
        logger.info("restore_config: restored from '%s'.", backup_path)
        return True

    def list_backups(self) -> list:
        """
        Return a sorted list of existing backup file Paths (oldest first).

        Returns
        -------
        list[Path]
        """
        if not self._backup_dir.is_dir():
            return []
        backups = sorted(self._backup_dir.glob("settings_*.json"))
        return backups

    def _prune_backups(self, max_backups: int) -> None:
        """Delete the oldest backups when count exceeds *max_backups*."""
        backups = self.list_backups()
        while len(backups) > max_backups:
            oldest = backups.pop(0)
            try:
                oldest.unlink()
                logger.info("_prune_backups: deleted '%s'.", oldest)
            except OSError as exc:
                logger.warning("_prune_backups: could not delete '%s': %s",
                               oldest, exc)
                break

    # ------------------------------------------------------------------
    # Tool path helpers
    # ------------------------------------------------------------------

    def get_tool_path(self, tool_key: str) -> str:
        """
        Return the configured executable path for *tool_key*.

        Returns an empty string if no custom path is configured.
        """
        key_path = f"tool_paths.{tool_key.lower()}"
        return self.get_setting(key_path, default="")

    def set_tool_path(self, tool_key: str, path_str: str) -> bool:
        """
        Store a custom executable path for *tool_key*.

        Parameters
        ----------
        tool_key : str
            Lowercase tool key (e.g. ``"ngspice"``).
        path_str : str
            Absolute path string to the executable.

        Returns
        -------
        bool
            ``True`` on success (validation passes).
        """
        return self.update_setting(f"tool_paths.{tool_key.lower()}", path_str)

    def validate_tool_paths(self) -> dict:
        """
        Check which configured tool paths actually exist on disk.

        Returns
        -------
        dict
            Keys are tool keys.
            Values are dicts with keys ``"configured_path"``, ``"exists"``.
            Tools with empty paths are skipped (they use auto-detection).
        """
        if not self._loaded:
            self.load_config()

        tool_paths = self._config.get("tool_paths", {})
        results = {}
        for tool_key, path_str in tool_paths.items():
            if not path_str:
                continue   # empty → auto-detect, not a problem
            exists = Path(path_str).is_file()
            results[tool_key] = {
                "configured_path": path_str,
                "exists": exists,
            }
            if not exists:
                logger.warning(
                    "validate_tool_paths: '%s' path '%s' does not exist.",
                    tool_key, path_str)
        return results

    def reset_tool_paths(self) -> None:
        """Clear all custom tool paths (revert to auto-detection)."""
        if not self._loaded:
            self.load_config()
        for key in self._config.get("tool_paths", {}):
            self._config["tool_paths"][key] = ""
        logger.info("reset_tool_paths: all tool paths cleared.")

    # ------------------------------------------------------------------
    # Convenience repr
    # ------------------------------------------------------------------

    def __repr__(self) -> str:
        return (f"ConfigManager(config_path={str(self._config_path)!r}, "
                f"loaded={self._loaded})")


# ===========================================================================
# Module-level convenience functions
# (thin wrappers that use a default singleton, suitable for direct import)
# ===========================================================================

_default_manager: Optional[ConfigManager] = None


def _get_default_manager() -> ConfigManager:
    global _default_manager
    if _default_manager is None:
        _default_manager = ConfigManager()
    return _default_manager


def load_config(config_path: Optional[Any] = None) -> dict:
    """Module-level wrapper for :meth:`ConfigManager.load_config`."""
    mgr = ConfigManager(config_path=config_path) if config_path else _get_default_manager()
    return mgr.load_config()


def save_config(config: Optional[dict] = None,
                config_path: Optional[Any] = None) -> bool:
    """Module-level wrapper for :meth:`ConfigManager.save_config`."""
    mgr = ConfigManager(config_path=config_path) if config_path else _get_default_manager()
    if not mgr.is_loaded:
        mgr.load_config()
    return mgr.save_config(config)


def get_setting(key_path: str, default: Any = None) -> Any:
    """Module-level wrapper for :meth:`ConfigManager.get_setting`."""
    return _get_default_manager().get_setting(key_path, default)


def update_setting(key_path: str, value: Any) -> bool:
    """Module-level wrapper for :meth:`ConfigManager.update_setting`."""
    return _get_default_manager().update_setting(key_path, value)


def reset_config(confirm_callback=None) -> bool:
    """Module-level wrapper for :meth:`ConfigManager.reset_config`."""
    return _get_default_manager().reset_config(confirm_callback)


def validate_config(config: Optional[dict] = None) -> list:
    """Module-level wrapper for :meth:`ConfigManager.validate_config`."""
    return _get_default_manager().validate_config(config)


def backup_config() -> Optional[Path]:
    """Module-level wrapper for :meth:`ConfigManager.backup_config`."""
    return _get_default_manager().backup_config()


def restore_config(backup_path: Any, confirm_callback=None) -> bool:
    """Module-level wrapper for :meth:`ConfigManager.restore_config`."""
    return _get_default_manager().restore_config(backup_path, confirm_callback)


# ===========================================================================
# CLI entry-point
# ===========================================================================

if __name__ == "__main__":
    import logging as _logging
    _logging.basicConfig(level=_logging.INFO,
                         format="%(levelname)s  %(name)s: %(message)s")

    mgr = ConfigManager()
    cfg = mgr.load_config()

    errors = mgr.validate_config()
    if errors:
        print("Validation errors:")
        for e in errors:
            print(f"  - {e}")
    else:
        print("Configuration is valid.")
        print(f"App name   : {mgr.get_setting('application.name')}")
        print(f"Log level  : {mgr.get_setting('logging.level')}")
        print(f"Dry-run    : {mgr.get_setting('behaviour.dry_run_default')}")
        print(f"Install TO : {mgr.get_setting('timeouts.installation_timeout')}s")
