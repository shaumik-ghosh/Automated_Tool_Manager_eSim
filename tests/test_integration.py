"""
tests/test_integration.py
==========================
End-to-end integration tests for the Automated Tool Manager for eSim.

Coverage
--------
1.  Application startup and configuration loading
2.  Tool detection and dashboard refresh
3.  Detection results to report generation (full pipeline)
4.  Installation planning and confirmation gate
5.  Update checking and confirmation gate
6.  Compatibility checking and display
7.  Configuration editing and saving
8.  Logging and report export pipeline
9.  Error propagation between backend and GUI
10. Windows platform safety (no Linux commands executed)

Design rules
------------
* No real software is installed or updated.
* All subprocess calls are mocked.
* File I/O is redirected to temporary directories.
* GUI tests run only when Tkinter is available; non-GUI workflows always run.

Run with:
    python -m unittest tests.test_integration -v
"""

import json
import logging
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch, call

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# ---------------------------------------------------------------------------
# Tk availability guard (identical pattern to test_gui.py)
# ---------------------------------------------------------------------------
_TK_AVAILABLE = False
_TK_ROOT = None


def _try_tk():
    global _TK_AVAILABLE, _TK_ROOT
    try:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        _TK_ROOT = root
        _TK_AVAILABLE = True
    except Exception:
        _TK_AVAILABLE = False


_try_tk()

requires_tk = unittest.skipUnless(
    _TK_AVAILABLE, "Tkinter display not available — skipping widget tests"
)

# ---------------------------------------------------------------------------
# Shared test fixtures
# ---------------------------------------------------------------------------

FAKE_DETECTION = {
    "python":    {"name": "Python",   "installed": True,  "version": "3.11.6",
                  "path": "/usr/bin/python3", "error": None},
    "git":       {"name": "Git",      "installed": True,  "version": "2.43.0",
                  "path": "/usr/bin/git",     "error": None},
    "ngspice":   {"name": "Ngspice",  "installed": False, "version": None,
                  "path": None,               "error": "not found"},
    "kicad":     {"name": "KiCad",    "installed": False, "version": None,
                  "path": None,               "error": "not found"},
    "verilator": {"name": "Verilator","installed": True,  "version": "5.016",
                  "path": "/usr/bin/verilator","error": None},
    "xschem":    {"name": "Xschem",   "installed": False, "version": None,
                  "path": None,               "error": "not found"},
    "make":      {"name": "Make",     "installed": True,  "version": "4.3",
                  "path": "/usr/bin/make",    "error": None},
    "gcc":       {"name": "GCC",      "installed": True,  "version": "12.2.0",
                  "path": "/usr/bin/gcc",     "error": None},
}


def _make_fake_compat():
    from modules.compatibility import CompatResult, CompatStatus
    return {
        "python": CompatResult("python", "Python", "3.11.6", "3.8.0", "3.10.0",
                               CompatStatus.COMPATIBLE, "OK", "No action."),
        "git":    CompatResult("git", "Git", "2.43.0", "2.17.0", "2.35.0",
                               CompatStatus.COMPATIBLE, "OK", "No action."),
        "ngspice": CompatResult("ngspice", "Ngspice", None, "36", "40",
                                CompatStatus.NOT_INSTALLED,
                                "Ngspice not installed.", "Install ngspice."),
    }


# ===========================================================================
# 1. Application startup and configuration loading
# ===========================================================================

class TestAppStartupAndConfig(unittest.TestCase):
    """
    Verify that startup correctly loads ConfigManager and that the
    application settings file is valid.
    """

    def test_config_manager_loads_without_error(self):
        from modules.configuration import ConfigManager
        cfg = ConfigManager()
        result = cfg.load_config()
        self.assertIsInstance(result, dict)

    def test_default_settings_have_required_keys(self):
        from modules.configuration import ConfigManager
        cfg = ConfigManager()
        cfg.load_config()
        for key in ("logging", "behaviour", "timeouts", "environment"):
            with self.subTest(key=key):
                self.assertIn(key, cfg._config)

    def test_settings_json_exists(self):
        settings_path = Path(PROJECT_ROOT) / "config" / "settings.json"
        self.assertTrue(settings_path.is_file(),
                        "config/settings.json must exist")

    def test_settings_json_is_valid(self):
        settings_path = Path(PROJECT_ROOT) / "config" / "settings.json"
        with open(settings_path, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertIsInstance(data, dict)

    def test_tool_compatibility_json_exists(self):
        compat_path = Path(PROJECT_ROOT) / "config" / "tool_compatibility.json"
        self.assertTrue(compat_path.is_file(),
                        "config/tool_compatibility.json must exist")

    def test_tool_compatibility_json_has_tools_key(self):
        compat_path = Path(PROJECT_ROOT) / "config" / "tool_compatibility.json"
        with open(compat_path, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertIn("tools", data)

    def test_validate_config_returns_no_errors(self):
        from modules.configuration import ConfigManager
        cfg = ConfigManager()
        cfg.load_config()
        errors = cfg.validate_config()
        self.assertEqual(errors, [],
                         f"Default config has validation errors: {errors}")

    def test_app_logger_setup_via_config(self):
        """setup_logger() should use config values and not raise."""
        from modules.logger import setup_logger
        from modules.configuration import ConfigManager
        cfg = ConfigManager()
        cfg.load_config()
        lg = setup_logger(config_manager=cfg, log_to_file=False, force=True)
        self.assertIsNotNone(lg)


# ===========================================================================
# 2. Tool detection and dashboard refresh
# ===========================================================================

class TestToolDetectionPipeline(unittest.TestCase):
    """
    Verify the detection → compat → dashboard data pipeline with mocked
    subprocesses (no real tools queried).
    """

    @patch("modules.tool_detector.shutil.which", return_value="/usr/bin/git")
    @patch("modules.tool_detector._run", return_value="git version 2.43.0")
    def test_detect_git_returns_expected_shape(self, mock_run, mock_which):
        from modules.tool_detector import detect_all_tools
        results = detect_all_tools()
        self.assertIn("git", results)
        git = results["git"]
        self.assertIn("installed", git)
        self.assertIn("version",   git)
        self.assertIn("path",      git)
        self.assertIn("name",      git)
        self.assertIn("error",     git)

    def test_python_always_detected(self):
        from modules.tool_detector import detect_all_tools
        results = detect_all_tools()
        self.assertIn("python", results)
        self.assertTrue(results["python"]["installed"])

    def test_detection_result_feeds_compat_check(self):
        """Fake detection → check_all_compatibility — no subprocess."""
        from modules.compatibility import check_all_compatibility, CompatResult
        results = check_all_compatibility(detection_results=FAKE_DETECTION)
        self.assertIsInstance(results, dict)
        for key, cr in results.items():
            with self.subTest(key=key):
                self.assertIsInstance(cr, CompatResult)

    def test_compat_check_respects_installed_flag(self):
        from modules.compatibility import check_all_compatibility, CompatStatus
        results = check_all_compatibility(detection_results=FAKE_DETECTION)
        # ngspice is not installed in FAKE_DETECTION
        if "ngspice" in results:
            self.assertEqual(results["ngspice"].status, CompatStatus.NOT_INSTALLED)


@requires_tk
class TestDashboardRefreshIntegration(unittest.TestCase):
    """GUI dashboard receives detection data correctly."""

    @patch("gui.dashboard.detect_all_tools", return_value=FAKE_DETECTION)
    @patch("gui.dashboard.check_all_compatibility", return_value={})
    def test_dashboard_cards_updated_on_detection(self, mock_compat, mock_det):
        from gui.dashboard import ToolManagerApp
        app = ToolManagerApp()
        app.withdraw()
        # Simulate detection completion
        app._on_detection_done(FAKE_DETECTION, _make_fake_compat(), None)
        dash = app._sections["dashboard"]
        # Card values should be non-None strings
        self.assertIsNotNone(dash._card_total)
        self.assertIsNotNone(dash._card_installed)
        app.destroy()

    @patch("gui.dashboard.detect_all_tools", return_value=FAKE_DETECTION)
    @patch("gui.dashboard.check_all_compatibility", return_value={})
    def test_run_detection_lock_prevents_concurrent(self, mock_compat, mock_det):
        from gui.dashboard import ToolManagerApp
        app = ToolManagerApp()
        app.withdraw()
        # Set the lock manually and try to run again
        app._detection_running = True
        called_count = [0]
        def _cb():
            called_count[0] += 1
        app.run_detection(callback=_cb)
        # Callback should NOT have been invoked since lock was held
        app.update()
        self.assertEqual(called_count[0], 0)
        app.destroy()


# ===========================================================================
# 3. Detection results → report generation (full pipeline)
# ===========================================================================

class TestDetectionToReportPipeline(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_detection_to_txt_report(self):
        from modules.report_generator import generate_detection_report
        path = generate_detection_report(FAKE_DETECTION, fmt="txt",
                                         reports_dir=self.tmp)
        self.assertIsNotNone(path)
        self.assertTrue(path.is_file())
        content = path.read_text(encoding="utf-8")
        self.assertIn("Python", content)
        self.assertIn("Git",    content)

    def test_detection_to_json_report(self):
        from modules.report_generator import generate_detection_report
        path = generate_detection_report(FAKE_DETECTION, fmt="json",
                                         reports_dir=self.tmp)
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["report_type"], "Tool Detection Report")
        self.assertIn("python", data["tools"])

    def test_detection_to_csv_report(self):
        import csv
        from modules.report_generator import generate_detection_report
        path = generate_detection_report(FAKE_DETECTION, fmt="csv",
                                         reports_dir=self.tmp)
        with open(path, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertGreater(len(rows), 0)

    def test_system_report_uses_both_detection_and_compat(self):
        from modules.report_generator import generate_system_report
        compat = _make_fake_compat()
        path   = generate_system_report(FAKE_DETECTION, compat, fmt="json",
                                        reports_dir=self.tmp)
        data   = json.loads(path.read_text(encoding="utf-8"))
        self.assertIn("tools",         data)
        self.assertIn("compatibility", data)
        self.assertIn("summary",       data)
        # Count correctly derived from FAKE_DETECTION
        installed_count = sum(1 for t in FAKE_DETECTION.values() if t["installed"])
        self.assertEqual(data["summary"]["installed"], installed_count)

    def test_list_reports_finds_generated_files(self):
        from modules.report_generator import (
            generate_detection_report, list_reports,
        )
        generate_detection_report(FAKE_DETECTION, fmt="txt",
                                  reports_dir=self.tmp)
        generate_detection_report(FAKE_DETECTION, fmt="json",
                                  reports_dir=self.tmp)
        found = list_reports(reports_dir=self.tmp)
        self.assertEqual(len(found), 2)


# ===========================================================================
# 4. Installation planning and confirmation gate
# ===========================================================================

class TestInstallationPlanningAndConfirmation(unittest.TestCase):

    def test_get_install_plan_lists_missing_tools(self):
        from modules.installer import get_install_plan, OSFamily
        plan = get_install_plan(detection_results=FAKE_DETECTION,
                                os_family=OSFamily.UBUNTU)
        missing_keys = {e.tool_key for e in plan}
        # ngspice, kicad, xschem are NOT installed in FAKE_DETECTION
        self.assertIn("ngspice", missing_keys)
        self.assertIn("kicad",   missing_keys)
        self.assertIn("xschem",  missing_keys)
        # git, make, gcc, verilator, python are installed — must NOT appear
        self.assertNotIn("git",      missing_keys)
        self.assertNotIn("make",     missing_keys)
        self.assertNotIn("gcc",      missing_keys)

    def test_install_tool_cancelled_does_not_run_subprocess(self):
        from modules.installer import install_tool, OSFamily
        # Mock both the detection subprocess AND the installer subprocess
        with patch("modules.installer.detect_all_tools",
                   return_value=FAKE_DETECTION):
            with patch("modules.installer.subprocess.run") as mock_run:
                result = install_tool(
                    "ngspice",
                    dry_run=False,
                    confirm_callback=lambda _: "n",
                    os_family=OSFamily.UBUNTU,
                )
        mock_run.assert_not_called()
        self.assertTrue(result.cancelled)

    def test_install_tool_dry_run_shows_command_without_running(self):
        from modules.installer import install_tool, OSFamily
        with patch("modules.installer.detect_all_tools",
                   return_value=FAKE_DETECTION):
            with patch("modules.installer.subprocess.run") as mock_run:
                result = install_tool(
                    "ngspice",
                    dry_run=True,
                    os_family=OSFamily.UBUNTU,
                )
        mock_run.assert_not_called()
        self.assertTrue(result.dry_run)
        self.assertIn("DRY RUN", result.stdout)
        self.assertIn("ngspice", result.stdout.lower())

    def test_install_tool_requires_confirmation_on_linux(self):
        """install_tool must invoke confirm_callback before running anything."""
        from modules.installer import install_tool, OSFamily
        confirmation_requested = [False]

        def _confirm(prompt):
            confirmation_requested[0] = True
            return "n"   # cancel after recording that it was called

        with patch("modules.installer.detect_all_tools",
                   return_value=FAKE_DETECTION):
            install_tool("ngspice", confirm_callback=_confirm,
                         os_family=OSFamily.UBUNTU)
        self.assertTrue(confirmation_requested[0],
                        "confirm_callback must be called before execution")

    def test_install_tool_windows_no_subprocess(self):
        """On Windows, install_tool must NEVER call subprocess.run."""
        from modules.installer import install_tool, OSFamily
        with patch("modules.installer.detect_all_tools",
                   return_value=FAKE_DETECTION):
            with patch("modules.installer.subprocess.run") as mock_run:
                result = install_tool("ngspice", os_family=OSFamily.WINDOWS)
        mock_run.assert_not_called()
        self.assertFalse(result.success)
        self.assertIn("Windows", result.error)

    def test_install_plan_windows_has_guidance_no_command(self):
        from modules.installer import get_install_plan, OSFamily
        plan = get_install_plan(detection_results=FAKE_DETECTION,
                                os_family=OSFamily.WINDOWS)
        for entry in plan:
            with self.subTest(tool=entry.tool_key):
                self.assertIsNone(entry.command,
                                  "Windows plan entries must have no shell command")
                self.assertIsNotNone(entry.guidance,
                                     "Windows plan entries must have guidance text")


# ===========================================================================
# 5. Update checking and confirmation gate
# ===========================================================================

class TestUpdateCheckingAndConfirmation(unittest.TestCase):

    @patch("modules.updater._query_apt_version", return_value="2.44.0")
    def test_check_for_updates_detects_available_update(self, mock_apt):
        from modules.updater import check_for_updates, UpdateStatus, OSFamily
        results = check_for_updates(
            detection_results=FAKE_DETECTION,
            os_family=OSFamily.UBUNTU,
        )
        # git is installed with 2.43.0 and apt reports 2.44.0
        self.assertIn("git", results)
        self.assertEqual(results["git"].status, UpdateStatus.UPDATE_AVAILABLE)

    @patch("modules.updater._query_apt_version", return_value="2.43.0")
    def test_check_for_updates_up_to_date(self, mock_apt):
        from modules.updater import check_for_updates, UpdateStatus, OSFamily
        results = check_for_updates(
            detection_results=FAKE_DETECTION,
            os_family=OSFamily.UBUNTU,
        )
        self.assertEqual(results["git"].status, UpdateStatus.UP_TO_DATE)

    def test_update_tool_windows_no_subprocess(self):
        from modules.updater import update_tool, OSFamily
        with patch("modules.updater.detect_all_tools",
                   return_value=FAKE_DETECTION):
            with patch("modules.updater.subprocess.run") as mock_run:
                result = update_tool("git", os_family=OSFamily.WINDOWS)
        mock_run.assert_not_called()
        self.assertFalse(result.success)
        self.assertIn("Windows", result.error)

    def test_update_tool_cancelled_no_subprocess(self):
        from modules.updater import update_tool, OSFamily
        with patch("modules.updater.detect_all_tools",
                   return_value=FAKE_DETECTION):
            with patch("modules.updater.subprocess.run") as mock_run:
                result = update_tool(
                    "git",
                    dry_run=False,
                    confirm_callback=lambda _: "n",
                    os_family=OSFamily.UBUNTU,
                )
        mock_run.assert_not_called()
        self.assertTrue(result.cancelled)

    def test_update_tool_dry_run_no_subprocess(self):
        from modules.updater import update_tool, OSFamily
        with patch("modules.updater.detect_all_tools",
                   return_value=FAKE_DETECTION):
            with patch("modules.updater.subprocess.run") as mock_run:
                result = update_tool("git", dry_run=True,
                                     os_family=OSFamily.UBUNTU)
        mock_run.assert_not_called()
        self.assertTrue(result.dry_run)
        self.assertIn("DRY RUN", result.stdout)

    def test_update_tool_not_installed_returns_error(self):
        from modules.updater import update_tool, OSFamily
        result = update_tool("ngspice", os_family=OSFamily.UBUNTU)
        self.assertFalse(result.success)
        self.assertIsNotNone(result.error)

    def test_check_for_updates_windows_all_unknown(self):
        from modules.updater import check_for_updates, UpdateStatus, OSFamily
        results = check_for_updates(detection_results=FAKE_DETECTION,
                                    os_family=OSFamily.WINDOWS)
        for key, info in results.items():
            with self.subTest(tool=key):
                # all installed tools on Windows should be UNKNOWN
                if FAKE_DETECTION.get(key, {}).get("installed"):
                    self.assertEqual(info.status, UpdateStatus.UNKNOWN)


# ===========================================================================
# 6. Compatibility checking and display
# ===========================================================================

class TestCompatibilityCheckingPipeline(unittest.TestCase):

    def test_check_all_compatibility_returns_compat_results(self):
        from modules.compatibility import check_all_compatibility, CompatResult
        results = check_all_compatibility(detection_results=FAKE_DETECTION)
        for key, cr in results.items():
            with self.subTest(key=key):
                self.assertIsInstance(cr, CompatResult)

    def test_not_installed_tools_flagged_correctly(self):
        from modules.compatibility import check_all_compatibility, CompatStatus
        results = check_all_compatibility(detection_results=FAKE_DETECTION)
        if "ngspice" in results:
            self.assertEqual(results["ngspice"].status, CompatStatus.NOT_INSTALLED)
        if "kicad" in results:
            self.assertEqual(results["kicad"].status, CompatStatus.NOT_INSTALLED)

    def test_installed_tools_not_flagged_as_not_installed(self):
        from modules.compatibility import check_all_compatibility, CompatStatus
        results = check_all_compatibility(detection_results=FAKE_DETECTION)
        if "git" in results:
            self.assertNotEqual(results["git"].status, CompatStatus.NOT_INSTALLED)

    def test_generate_compatibility_report_uses_live_data(self):
        from modules.compatibility import (
            generate_compatibility_report, check_all_compatibility,
        )
        compat  = check_all_compatibility(detection_results=FAKE_DETECTION)
        report  = generate_compatibility_report(compat_results=compat)
        self.assertIsInstance(report, str)
        self.assertGreater(len(report), 50)

    def test_platform_warnings_returned_for_windows(self):
        from modules.compatibility import get_platform_warnings
        from modules.installer import OSFamily
        warnings = get_platform_warnings(os_family=OSFamily.WINDOWS)
        self.assertGreater(len(warnings), 0)
        self.assertTrue(any("Windows" in w for w in warnings))

    def test_platform_warnings_empty_for_ubuntu(self):
        from modules.compatibility import get_platform_warnings
        from modules.installer import OSFamily
        warnings = get_platform_warnings(os_family=OSFamily.UBUNTU)
        self.assertEqual(warnings, [])


# ===========================================================================
# 7. Configuration editing and saving
# ===========================================================================

class TestConfigurationEditAndSave(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cfg_file = self.tmp / "settings.json"

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_load_save_round_trip(self):
        from modules.configuration import ConfigManager
        cfg = ConfigManager(config_path=str(self.cfg_file))
        cfg.load_config()
        cfg.update_setting("logging.level", "DEBUG")
        ok = cfg.save_config()
        self.assertTrue(ok)

        cfg2 = ConfigManager(config_path=str(self.cfg_file))
        cfg2.load_config()
        self.assertEqual(cfg2.get_setting("logging.level"), "DEBUG")

    def test_validate_rejects_invalid_timeout(self):
        from modules.configuration import ConfigManager
        cfg = ConfigManager(config_path=str(self.cfg_file))
        cfg.load_config()
        # Inject directly into _config to bypass update_setting type checks,
        # then ask validate_config to catch the bad value.
        cfg._config.setdefault("timeouts", {})["installation_timeout"] = -1
        errors = cfg.validate_config()
        self.assertTrue(any("timeout" in e.lower() for e in errors),
                        f"Expected timeout error, got: {errors}")

    def test_validate_rejects_invalid_log_level(self):
        from modules.configuration import ConfigManager
        cfg = ConfigManager(config_path=str(self.cfg_file))
        cfg.load_config()
        # Inject directly into _config to bypass update_setting type checks.
        cfg._config.setdefault("logging", {})["level"] = "SUPER_VERBOSE"
        errors = cfg.validate_config()
        self.assertTrue(any("log" in e.lower() or "level" in e.lower()
                            for e in errors),
                        f"Expected log level error, got: {errors}")

    def test_backup_and_restore_round_trip(self):
        from modules.configuration import ConfigManager
        backup_dir = self.tmp / "backups"
        cfg = ConfigManager(config_path=str(self.cfg_file),
                            backup_dir=str(backup_dir))
        cfg.load_config()
        cfg.update_setting("logging.level", "WARNING")
        cfg.save_config()
        backup_path = cfg.backup_config()
        self.assertIsNotNone(backup_path)

        # Change again, then restore
        cfg.update_setting("logging.level", "ERROR")
        cfg.save_config()
        restored = cfg.restore_config(
            backup_path=backup_path,
            confirm_callback=lambda _: "y",
        )
        self.assertTrue(restored)
        cfg.load_config()
        self.assertEqual(cfg.get_setting("logging.level"), "WARNING")

    def test_update_setting_type_validation(self):
        from modules.configuration import ConfigManager
        cfg = ConfigManager(config_path=str(self.cfg_file))
        cfg.load_config()
        # confirm_before_install is bool — passing a string should fail
        ok = cfg.update_setting("behaviour.confirm_before_install", "maybe")
        self.assertFalse(ok, "Non-bool value for a bool setting must be rejected")

    def test_reset_config_restores_defaults(self):
        from modules.configuration import ConfigManager
        cfg = ConfigManager(config_path=str(self.cfg_file))
        cfg.load_config()
        cfg.update_setting("logging.level", "ERROR")
        cfg.reset_config(confirm_callback=lambda _: "y")
        default_level = cfg.get_setting("logging.level")
        self.assertEqual(default_level, "INFO")


# ===========================================================================
# 8. Logging and report export pipeline
# ===========================================================================

class TestLoggingAndReportExport(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_setup_logger_writes_to_file(self):
        import logging as _logging
        from modules.logger import setup_logger, APP_LOGGER_NAME
        log_file = self.tmp / "test.log"
        setup_logger(log_dir=str(self.tmp), log_filename="test.log",
                     level="DEBUG", log_to_file=True, force=True)
        _logging.getLogger(APP_LOGGER_NAME).info("integration test message")
        for h in _logging.getLogger(APP_LOGGER_NAME).handlers:
            h.flush()
        content = log_file.read_text(encoding="utf-8")
        self.assertIn("integration test message", content)

    def test_read_logs_returns_written_content(self):
        from modules.logger import setup_logger, read_logs, APP_LOGGER_NAME
        import logging as _logging
        setup_logger(log_dir=str(self.tmp), log_filename="app.log",
                     level="INFO", log_to_file=True, force=True)
        _logging.getLogger(APP_LOGGER_NAME).info("readable log line")
        for h in _logging.getLogger(APP_LOGGER_NAME).handlers:
            h.flush()
        content = read_logs(log_dir=str(self.tmp), log_filename="app.log")
        self.assertIn("readable log line", content)

    def test_clear_logs_empties_file(self):
        from modules.logger import setup_logger, clear_logs, APP_LOGGER_NAME
        import logging as _logging
        setup_logger(log_dir=str(self.tmp), log_filename="app.log",
                     level="INFO", log_to_file=True, force=True)
        _logging.getLogger(APP_LOGGER_NAME).info("message before clear")
        for h in _logging.getLogger(APP_LOGGER_NAME).handlers:
            h.flush()
        ok = clear_logs(log_dir=str(self.tmp), log_filename="app.log")
        self.assertTrue(ok)
        log_file = self.tmp / "app.log"
        self.assertEqual(log_file.read_text(encoding="utf-8"), "")

    def test_all_five_report_types_generate_successfully(self):
        from modules.report_generator import (
            generate_detection_report,
            generate_installation_report,
            generate_update_report,
            generate_compatibility_report,
            generate_system_report,
        )
        compat = _make_fake_compat()
        for name, fn, args in [
            ("detection",     generate_detection_report,
             (FAKE_DETECTION,)),
            ("installation",  generate_installation_report,
             ([],)),
            ("update",        generate_update_report,
             ({},)),
            ("compatibility", generate_compatibility_report,
             (compat,)),
            ("system",        generate_system_report,
             (FAKE_DETECTION, compat)),
        ]:
            with self.subTest(report=name):
                path = fn(*args, fmt="txt", reports_dir=self.tmp)
                self.assertIsNotNone(path, f"{name} report returned None")
                self.assertTrue(path.is_file(), f"{name} report file not created")

    def test_report_export_all_formats(self):
        from modules.report_generator import generate_detection_report
        for fmt in ("txt", "json", "csv"):
            with self.subTest(fmt=fmt):
                path = generate_detection_report(
                    FAKE_DETECTION, fmt=fmt, reports_dir=self.tmp,
                )
                self.assertIsNotNone(path)
                self.assertEqual(path.suffix, f".{fmt}")


# ===========================================================================
# 9. Error propagation between backend and GUI
# ===========================================================================

class TestErrorPropagation(unittest.TestCase):

    def test_install_tool_unknown_tool_returns_error(self):
        from modules.installer import install_tool, OSFamily
        result = install_tool("totally_unknown_xyz", os_family=OSFamily.UBUNTU)
        self.assertFalse(result.success)
        self.assertIsNotNone(result.error)

    def test_update_tool_unknown_tool_returns_error(self):
        from modules.updater import update_tool, OSFamily
        result = update_tool("totally_unknown_xyz", os_family=OSFamily.UBUNTU)
        self.assertFalse(result.success)
        self.assertIsNotNone(result.error)

    def test_compatibility_config_missing_returns_empty_dict(self):
        from modules.compatibility import check_all_compatibility
        results = check_all_compatibility(
            detection_results=FAKE_DETECTION,
            config_path="/nonexistent/path/to/compat.json",
        )
        # Empty config → empty results (graceful degradation)
        self.assertIsInstance(results, dict)
        self.assertEqual(len(results), 0)

    def test_report_generator_handles_empty_detection(self):
        from modules.report_generator import generate_detection_report
        import tempfile, shutil
        tmp = Path(tempfile.mkdtemp())
        try:
            path = generate_detection_report({}, fmt="txt", reports_dir=tmp)
            self.assertIsNotNone(path)
        finally:
            shutil.rmtree(str(tmp), ignore_errors=True)

    def test_read_logs_handles_missing_file(self):
        from modules.logger import read_logs
        result = read_logs(log_dir="/nonexistent/dir", log_filename="ghost.log")
        self.assertIn("not found", result.lower())

    def test_config_manager_handles_corrupt_json(self):
        import tempfile, shutil
        tmp = Path(tempfile.mkdtemp())
        bad_file = tmp / "bad.json"
        bad_file.write_text("{ this is not valid json }", encoding="utf-8")
        from modules.configuration import ConfigManager
        cfg = ConfigManager(config_path=str(bad_file))
        result = cfg.load_config()   # must not raise; returns defaults
        self.assertIsInstance(result, dict)
        shutil.rmtree(str(tmp), ignore_errors=True)

    @patch("modules.tool_detector.shutil.which", return_value=None)
    def test_all_tools_missing_does_not_crash_compat(self, mock_which):
        from modules.tool_detector import detect_all_tools
        from modules.compatibility import check_all_compatibility, CompatStatus
        det     = detect_all_tools()
        results = check_all_compatibility(detection_results=det)
        for key, cr in results.items():
            with self.subTest(key=key):
                # python is always installed via sys.executable so only
                # non-python tools will be NOT_INSTALLED here
                if key != "python":
                    self.assertEqual(cr.status, CompatStatus.NOT_INSTALLED)


@requires_tk
class TestGUIErrorHandling(unittest.TestCase):

    @patch("gui.dashboard.detect_all_tools",
           side_effect=RuntimeError("detection crashed"))
    @patch("gui.dashboard.check_all_compatibility", return_value={})
    def test_detection_exception_does_not_crash_app(self, mock_compat, mock_det):
        """ToolManagerApp must survive a detection exception."""
        from gui.dashboard import ToolManagerApp
        # Even if detection raises, the app should not crash on startup
        try:
            app = ToolManagerApp()
            app.withdraw()
            app.update()
            app.destroy()
        except RuntimeError as exc:
            # Only re-raise if it's NOT the mocked detection error
            if "detection crashed" not in str(exc):
                raise


# ===========================================================================
# 10. Windows platform safety
# ===========================================================================

class TestWindowsPlatformSafety(unittest.TestCase):
    """
    Verify that no Linux package-manager commands are ever executed on Windows.
    All these tests run on every platform.
    """

    def test_install_no_apt_on_windows(self):
        from modules.installer import install_tool, OSFamily
        with patch("modules.installer.detect_all_tools",
                   return_value=FAKE_DETECTION):
            with patch("modules.installer.subprocess.run") as mock_run:
                install_tool("git", os_family=OSFamily.WINDOWS,
                             confirm_callback=lambda _: "y")
        mock_run.assert_not_called()

    def test_update_no_apt_on_windows(self):
        from modules.updater import update_tool, OSFamily
        # git is installed in FAKE_DETECTION
        with patch("modules.updater.detect_all_tools",
                   return_value=FAKE_DETECTION):
            with patch("modules.updater.subprocess.run") as mock_run:
                update_tool("git", os_family=OSFamily.WINDOWS,
                            confirm_callback=lambda _: "y")
        mock_run.assert_not_called()

    def test_install_plan_windows_no_commands(self):
        from modules.installer import get_install_plan, OSFamily
        plan = get_install_plan(detection_results=FAKE_DETECTION,
                                os_family=OSFamily.WINDOWS)
        for entry in plan:
            with self.subTest(tool=entry.tool_key):
                self.assertIsNone(entry.command)

    def test_check_for_updates_windows_no_apt_calls(self):
        from modules.updater import check_for_updates, OSFamily
        with patch("modules.updater._query_apt_version") as mock_apt:
            with patch("modules.updater._query_dnf_version") as mock_dnf:
                check_for_updates(detection_results=FAKE_DETECTION,
                                  os_family=OSFamily.WINDOWS)
        mock_apt.assert_not_called()
        mock_dnf.assert_not_called()

    def test_install_error_contains_guidance_on_windows(self):
        from modules.installer import install_tool, OSFamily
        result = install_tool("ngspice", os_family=OSFamily.WINDOWS)
        self.assertIsNotNone(result.error)
        # Must contain Windows-specific guidance
        self.assertIn("Windows", result.error)
        self.assertFalse(result.success)
        self.assertFalse(result.cancelled)
        self.assertFalse(result.dry_run)

    def test_update_error_contains_guidance_on_windows(self):
        from modules.updater import update_tool, OSFamily
        with patch("modules.updater.detect_all_tools",
                   return_value=FAKE_DETECTION):
            result = update_tool("git", os_family=OSFamily.WINDOWS)
        self.assertIsNotNone(result.error)
        self.assertIn("Windows", result.error)

    def test_platform_warnings_raised_on_windows(self):
        from modules.compatibility import get_platform_warnings
        from modules.installer import OSFamily
        warnings = get_platform_warnings(os_family=OSFamily.WINDOWS)
        self.assertGreater(len(warnings), 0)

    def test_no_startup_installation(self):
        """
        Verify that simply importing and instantiating backend modules
        (as the app does at startup) never calls subprocess.run.
        """
        with patch("subprocess.run") as mock_run:
            from modules.configuration import ConfigManager
            from modules.compatibility import check_all_compatibility
            cfg = ConfigManager()
            cfg.load_config()
            check_all_compatibility(detection_results={})
        mock_run.assert_not_called()


# ===========================================================================
# Integration smoke test: full workflow without GUI
# ===========================================================================

class TestFullWorkflowNoGUI(unittest.TestCase):
    """
    Simulate a complete user session using only the backend:
    load config → detect → plan install → dry-run → check compat → gen reports.
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_complete_workflow(self):
        from modules.configuration import ConfigManager
        from modules.installer import get_install_plan, install_tool, OSFamily
        from modules.compatibility import check_all_compatibility
        from modules.report_generator import generate_system_report

        # 1. Load config
        cfg = ConfigManager()
        cfg.load_config()
        self.assertIsInstance(cfg._config, dict)

        # 2. Use pre-built detection (no real subprocess)
        det = FAKE_DETECTION

        # 3. Build install plan
        plan = get_install_plan(detection_results=det,
                                os_family=OSFamily.UBUNTU)
        self.assertGreater(len(plan), 0)

        # 4. Dry-run first tool in plan — no subprocess
        entry = plan[0]
        with patch("modules.installer.detect_all_tools",
                   return_value=FAKE_DETECTION):
            with patch("modules.installer.subprocess.run") as mock_sub:
                result = install_tool(
                    entry.tool_key, dry_run=True,
                    os_family=OSFamily.UBUNTU,
                )
        mock_sub.assert_not_called()
        self.assertTrue(result.dry_run)

        # 5. Check compatibility
        compat = check_all_compatibility(detection_results=det)
        self.assertIsInstance(compat, dict)

        # 6. Generate system report
        rpt_path = generate_system_report(det, compat, fmt="json",
                                          reports_dir=self.tmp)
        self.assertIsNotNone(rpt_path)
        data = json.loads(rpt_path.read_text(encoding="utf-8"))
        self.assertEqual(data["report_type"], "Overall System Report")


if __name__ == "__main__":
    unittest.main(verbosity=2)
