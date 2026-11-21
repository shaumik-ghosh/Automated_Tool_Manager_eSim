"""
tests/test_logger.py
====================
Comprehensive tests for modules/logger.py.

All file I/O is redirected to temporary directories.
The global ``_setup_done`` flag is reset before every test so tests
are fully independent.

Run with:
    python -m unittest tests.test_logger -v
"""

import logging
import logging.handlers
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import modules.logger as logger_module
from modules.logger import (
    setup_logger,
    get_logger,
    set_log_level,
    get_log_file_path,
    read_logs,
    clear_logs,
    APP_LOGGER_NAME,
    VALID_LEVELS,
    _resolve_log_path,
)


def _reset():
    """Reset global state and remove all handlers from the app logger."""
    logger_module._setup_done = False
    lg = logging.getLogger(APP_LOGGER_NAME)
    for h in list(lg.handlers):
        try:
            h.close()
        except Exception:
            pass
    lg.handlers.clear()


# ===========================================================================
# _resolve_log_path
# ===========================================================================

class TestResolveLogPath(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_absolute_path(self):
        p = _resolve_log_path(str(self.tmp), "test.log", create_dir=False)
        self.assertEqual(p, self.tmp / "test.log")

    def test_relative_path_resolved_to_project_root(self):
        p = _resolve_log_path("logs", "test.log", create_dir=False)
        self.assertIsNotNone(p)
        self.assertTrue(str(p).endswith("test.log"))

    def test_creates_directory_when_requested(self):
        new_dir = self.tmp / "newlogs"
        self.assertFalse(new_dir.exists())
        p = _resolve_log_path(str(new_dir), "app.log", create_dir=True)
        self.assertIsNotNone(p)
        self.assertTrue(new_dir.is_dir())

    def test_returns_none_on_permission_error(self):
        with patch("pathlib.Path.mkdir", side_effect=PermissionError("denied")):
            p = _resolve_log_path(str(self.tmp / "noaccess"), "app.log", create_dir=True)
        self.assertIsNone(p)


# ===========================================================================
# setup_logger
# ===========================================================================

class TestSetupLogger(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        _reset()

    def tearDown(self):
        _reset()
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_returns_logger(self):
        lg = setup_logger(log_dir=str(self.tmp), level="INFO",
                          log_to_file=False, force=True)
        self.assertIsInstance(lg, logging.Logger)

    def test_logger_name_is_correct(self):
        lg = setup_logger(log_dir=str(self.tmp), level="INFO",
                          log_to_file=False, force=True)
        self.assertEqual(lg.name, APP_LOGGER_NAME)

    def test_idempotent_no_duplicate_handlers(self):
        setup_logger(log_dir=str(self.tmp), level="INFO",
                     log_to_file=False, force=True)
        # Second call without force must NOT add more handlers
        handler_count_before = len(logging.getLogger(APP_LOGGER_NAME).handlers)
        setup_logger(log_dir=str(self.tmp), level="INFO",
                     log_to_file=False)   # force=False
        handler_count_after = len(logging.getLogger(APP_LOGGER_NAME).handlers)
        self.assertEqual(handler_count_before, handler_count_after)

    def test_force_replaces_handlers(self):
        setup_logger(log_dir=str(self.tmp), level="INFO",
                     log_to_file=False, force=True)
        count_first = len(logging.getLogger(APP_LOGGER_NAME).handlers)
        setup_logger(log_dir=str(self.tmp), level="DEBUG",
                     log_to_file=False, force=True)
        count_second = len(logging.getLogger(APP_LOGGER_NAME).handlers)
        # Handler count should stay the same (replaced, not doubled)
        self.assertEqual(count_first, count_second)

    def test_file_handler_created(self):
        log_file = self.tmp / "app.log"
        setup_logger(log_dir=str(self.tmp), log_filename="app.log",
                     level="INFO", log_to_file=True, force=True)
        # Log something to flush the file
        logging.getLogger(APP_LOGGER_NAME).info("test message")
        for h in logging.getLogger(APP_LOGGER_NAME).handlers:
            h.flush()
        self.assertTrue(log_file.is_file())

    def test_no_file_handler_when_disabled(self):
        setup_logger(log_dir=str(self.tmp), level="INFO",
                     log_to_file=False, force=True)
        file_handlers = [
            h for h in logging.getLogger(APP_LOGGER_NAME).handlers
            if isinstance(h, logging.handlers.RotatingFileHandler)
        ]
        self.assertEqual(len(file_handlers), 0)

    def test_level_is_set_correctly(self):
        for level_name in VALID_LEVELS:
            with self.subTest(level=level_name):
                _reset()
                setup_logger(log_dir=str(self.tmp), level=level_name,
                             log_to_file=False, force=True)
                lg = logging.getLogger(APP_LOGGER_NAME)
                self.assertEqual(lg.level,
                                 getattr(logging, level_name))

    def test_invalid_level_falls_back_to_info(self):
        setup_logger(log_dir=str(self.tmp), level="BOGUS",
                     log_to_file=False, force=True)
        lg = logging.getLogger(APP_LOGGER_NAME)
        self.assertEqual(lg.level, logging.INFO)

    def test_propagate_is_false(self):
        setup_logger(log_dir=str(self.tmp), level="INFO",
                     log_to_file=False, force=True)
        lg = logging.getLogger(APP_LOGGER_NAME)
        self.assertFalse(lg.propagate)

    def test_uses_config_manager(self):
        mock_cfg = MagicMock()
        mock_cfg.get_setting.side_effect = lambda key, default=None: {
            "logging.level":           "DEBUG",
            "logging.log_to_file":     False,
            "logging.log_directory":   str(self.tmp),
            "logging.log_filename":    "app.log",
            "logging.max_log_size_mb": 2,
            "logging.backup_count":    1,
        }.get(key, default)
        setup_logger(config_manager=mock_cfg, force=True)
        lg = logging.getLogger(APP_LOGGER_NAME)
        self.assertEqual(lg.level, logging.DEBUG)

    def test_handles_permission_error_on_file(self):
        """setup_logger should not crash when log file cannot be created."""
        with patch("logging.handlers.RotatingFileHandler",
                   side_effect=PermissionError("denied")):
            # Should not raise
            lg = setup_logger(log_dir=str(self.tmp), level="INFO",
                              log_to_file=True, force=True)
        self.assertIsNotNone(lg)

    def test_rotating_file_handler_configured(self):
        setup_logger(log_dir=str(self.tmp), log_filename="rot.log",
                     level="INFO", log_to_file=True,
                     max_bytes=1024, backup_count=2, force=True)
        file_handlers = [
            h for h in logging.getLogger(APP_LOGGER_NAME).handlers
            if isinstance(h, logging.handlers.RotatingFileHandler)
        ]
        self.assertEqual(len(file_handlers), 1)
        self.assertEqual(file_handlers[0].maxBytes, 1024)
        self.assertEqual(file_handlers[0].backupCount, 2)


# ===========================================================================
# get_logger
# ===========================================================================

class TestGetLogger(unittest.TestCase):

    def setUp(self):
        _reset()

    def tearDown(self):
        _reset()

    def test_returns_logger_instance(self):
        lg = get_logger("my.module")
        self.assertIsInstance(lg, logging.Logger)

    def test_child_of_app_logger(self):
        lg = get_logger("my.module")
        self.assertTrue(lg.name.startswith(APP_LOGGER_NAME))

    def test_empty_name_returns_root_app_logger(self):
        lg = get_logger("")
        self.assertEqual(lg.name, APP_LOGGER_NAME)

    def test_app_logger_name_returns_root(self):
        lg = get_logger(APP_LOGGER_NAME)
        self.assertEqual(lg.name, APP_LOGGER_NAME)


# ===========================================================================
# set_log_level
# ===========================================================================

class TestSetLogLevel(unittest.TestCase):

    def setUp(self):
        _reset()

    def tearDown(self):
        _reset()

    def test_valid_level_returns_true(self):
        for lv in VALID_LEVELS:
            with self.subTest(level=lv):
                self.assertTrue(set_log_level(lv))

    def test_invalid_level_returns_false(self):
        self.assertFalse(set_log_level("SUPER_VERBOSE"))
        self.assertFalse(set_log_level(""))
        self.assertFalse(set_log_level("3"))

    def test_level_propagates_to_logger(self):
        set_log_level("WARNING")
        lg = logging.getLogger(APP_LOGGER_NAME)
        self.assertEqual(lg.level, logging.WARNING)

    def test_case_insensitive(self):
        self.assertTrue(set_log_level("debug"))
        lg = logging.getLogger(APP_LOGGER_NAME)
        self.assertEqual(lg.level, logging.DEBUG)


# ===========================================================================
# get_log_file_path
# ===========================================================================

class TestGetLogFilePath(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_returns_path(self):
        p = get_log_file_path(log_dir=str(self.tmp), log_filename="app.log")
        self.assertIsNotNone(p)
        self.assertEqual(p.name, "app.log")

    def test_uses_config_manager(self):
        mock_cfg = MagicMock()
        mock_cfg.get_setting.side_effect = lambda key, default=None: {
            "logging.log_directory": str(self.tmp),
            "logging.log_filename":  "from_cfg.log",
        }.get(key, default)
        p = get_log_file_path(config_manager=mock_cfg)
        self.assertIsNotNone(p)
        self.assertEqual(p.name, "from_cfg.log")

    def test_explicit_args_override_config(self):
        mock_cfg = MagicMock()
        mock_cfg.get_setting.return_value = "config_value"
        p = get_log_file_path(config_manager=mock_cfg,
                              log_dir=str(self.tmp),
                              log_filename="override.log")
        self.assertEqual(p.name, "override.log")


# ===========================================================================
# read_logs
# ===========================================================================

class TestReadLogs(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_reads_existing_file(self):
        log_file = self.tmp / "test.log"
        log_file.write_text("line1\nline2\nline3\n", encoding="utf-8")
        result = read_logs(log_dir=str(self.tmp), log_filename="test.log")
        self.assertIn("line1", result)
        self.assertIn("line3", result)

    def test_missing_file_returns_message(self):
        result = read_logs(log_dir=str(self.tmp), log_filename="missing.log")
        self.assertIn("not found", result.lower())

    def test_tail_limits_lines(self):
        log_file = self.tmp / "big.log"
        log_file.write_text("\n".join(f"line{i}" for i in range(1000)), encoding="utf-8")
        result = read_logs(log_dir=str(self.tmp), log_filename="big.log", tail=10)
        lines = [l for l in result.splitlines() if l]
        self.assertLessEqual(len(lines), 10)

    def test_permission_error_handled(self):
        log_file = self.tmp / "perms.log"
        log_file.write_text("data", encoding="utf-8")
        with patch("pathlib.Path.read_text", side_effect=PermissionError("denied")):
            result = read_logs(log_dir=str(self.tmp), log_filename="perms.log")
        self.assertIn("Permission denied", result)

    def test_uses_config_manager(self):
        log_file = self.tmp / "cfg.log"
        log_file.write_text("hello from cfg", encoding="utf-8")
        mock_cfg = MagicMock()
        mock_cfg.get_setting.side_effect = lambda key, default=None: {
            "logging.log_directory": str(self.tmp),
            "logging.log_filename":  "cfg.log",
        }.get(key, default)
        result = read_logs(config_manager=mock_cfg)
        self.assertIn("hello from cfg", result)


# ===========================================================================
# clear_logs
# ===========================================================================

class TestClearLogs(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_clear_existing_file(self):
        log_file = self.tmp / "app.log"
        log_file.write_text("some content", encoding="utf-8")
        result = clear_logs(log_dir=str(self.tmp), log_filename="app.log")
        self.assertTrue(result)
        self.assertEqual(log_file.read_text(), "")

    def test_clear_missing_file_returns_true(self):
        result = clear_logs(log_dir=str(self.tmp), log_filename="ghost.log")
        self.assertTrue(result)

    def test_permission_error_returns_false(self):
        log_file = self.tmp / "app.log"
        log_file.write_text("content", encoding="utf-8")
        with patch("pathlib.Path.write_text", side_effect=PermissionError("denied")):
            result = clear_logs(log_dir=str(self.tmp), log_filename="app.log")
        self.assertFalse(result)

    def test_clear_returns_false_when_no_path(self):
        with patch("modules.logger.get_log_file_path", return_value=None):
            result = clear_logs()
        self.assertFalse(result)


# ===========================================================================
# VALID_LEVELS constant
# ===========================================================================

class TestValidLevels(unittest.TestCase):

    def test_all_standard_levels_included(self):
        for lv in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
            self.assertIn(lv, VALID_LEVELS)

    def test_is_a_set(self):
        self.assertIsInstance(VALID_LEVELS, (set, frozenset))


if __name__ == "__main__":
    unittest.main(verbosity=2)
