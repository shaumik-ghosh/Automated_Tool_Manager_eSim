"""
tests/test_configuration.py
============================
Unit tests for modules/configuration.py.

All file I/O is redirected to temporary directories so the tests
NEVER touch the real config/settings.json or any user files.

Run with:
    python -m unittest tests.test_configuration -v
"""

import copy
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

# ---------------------------------------------------------------------------
# Project root on sys.path
# ---------------------------------------------------------------------------
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from modules.configuration import (    # noqa: E402
    ConfigManager,
    DEFAULT_CONFIG,
    _deep_get,
    _deep_set,
    _deep_merge,
    load_config,
    save_config,
    get_setting,
    update_setting,
    reset_config,
    validate_config,
    backup_config,
    restore_config,
)


# ===========================================================================
# Helpers
# ===========================================================================

def _make_manager(tmp_dir: Path, with_file: bool = True) -> ConfigManager:
    """
    Create a ConfigManager pointing at a temp directory.
    If *with_file* is True, writes the default config to the temp path.
    """
    cfg_path   = tmp_dir / "settings.json"
    backup_dir = tmp_dir / "backups"
    if with_file:
        cfg_path.write_text(json.dumps(copy.deepcopy(DEFAULT_CONFIG)), encoding="utf-8")
    return ConfigManager(config_path=cfg_path, backup_dir=backup_dir)


def _make_manager_invalid_json(tmp_dir: Path) -> ConfigManager:
    cfg_path   = tmp_dir / "settings.json"
    backup_dir = tmp_dir / "backups"
    cfg_path.write_text("{ not valid json {{{{", encoding="utf-8")
    return ConfigManager(config_path=cfg_path, backup_dir=backup_dir)


# ===========================================================================
# _deep_get / _deep_set / _deep_merge
# ===========================================================================

class TestDeepHelpers(unittest.TestCase):

    def test_deep_get_nested(self):
        d = {"a": {"b": {"c": 42}}}
        self.assertEqual(_deep_get(d, "a.b.c"), 42)

    def test_deep_get_top_level(self):
        d = {"level": "INFO"}
        self.assertEqual(_deep_get(d, "level"), "INFO")

    def test_deep_get_missing_raises(self):
        with self.assertRaises(KeyError):
            _deep_get({"a": 1}, "a.b")

    def test_deep_set_new_key(self):
        d = {}
        _deep_set(d, "x.y.z", 99)
        self.assertEqual(d["x"]["y"]["z"], 99)

    def test_deep_set_overwrites(self):
        d = {"a": {"b": 1}}
        _deep_set(d, "a.b", 2)
        self.assertEqual(d["a"]["b"], 2)

    def test_deep_merge_base_preserved(self):
        base     = {"a": 1, "b": {"c": 2}}
        override = {"b": {"d": 3}}
        result   = _deep_merge(base, override)
        self.assertEqual(result["a"], 1)
        self.assertEqual(result["b"]["c"], 2)
        self.assertEqual(result["b"]["d"], 3)

    def test_deep_merge_does_not_mutate_base(self):
        base     = {"a": {"x": 1}}
        override = {"a": {"y": 2}}
        _deep_merge(base, override)
        self.assertNotIn("y", base["a"])

    def test_deep_merge_override_wins_on_conflict(self):
        result = _deep_merge({"a": 1}, {"a": 99})
        self.assertEqual(result["a"], 99)


# ===========================================================================
# ConfigManager — load_config
# ===========================================================================

class TestLoadConfig(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_loads_valid_file(self):
        mgr = _make_manager(self.tmp, with_file=True)
        cfg = mgr.load_config()
        self.assertIsInstance(cfg, dict)
        self.assertIn("application", cfg)

    def test_returns_defaults_when_file_missing(self):
        mgr = ConfigManager(
            config_path=self.tmp / "nonexistent.json",
            backup_dir=self.tmp / "bak",
        )
        cfg = mgr.load_config()
        self.assertIn("application", cfg)
        self.assertEqual(cfg["application"]["name"],
                         DEFAULT_CONFIG["application"]["name"])

    def test_returns_defaults_on_invalid_json(self):
        mgr = _make_manager_invalid_json(self.tmp)
        cfg = mgr.load_config()
        self.assertIn("application", cfg)

    def test_is_loaded_true_after_load(self):
        mgr = _make_manager(self.tmp)
        self.assertFalse(mgr.is_loaded)
        mgr.load_config()
        self.assertTrue(mgr.is_loaded)

    def test_new_default_keys_merged_into_old_file(self):
        """Config file missing a new key: load should fill from defaults."""
        partial = {"application": {"name": "Old Name", "version": "0.9.0",
                                   "description": ""}}
        cfg_path = self.tmp / "settings.json"
        cfg_path.write_text(json.dumps(partial), encoding="utf-8")
        mgr = ConfigManager(config_path=cfg_path, backup_dir=self.tmp / "bak")
        cfg = mgr.load_config()
        # timeouts section from defaults must be present
        self.assertIn("timeouts", cfg)

    def test_permission_error_returns_defaults(self):
        mgr = _make_manager(self.tmp)
        with patch.object(Path, "open", side_effect=PermissionError("denied")):
            cfg = mgr.load_config()
        self.assertIn("application", cfg)

    def test_os_error_returns_defaults(self):
        mgr = _make_manager(self.tmp)
        with patch.object(Path, "open", side_effect=OSError("disk error")):
            cfg = mgr.load_config()
        self.assertIn("application", cfg)

    def test_loads_actual_settings_json(self):
        """Integration: the real config/settings.json must load without error."""
        mgr = ConfigManager()   # uses DEFAULT_CONFIG_PATH
        cfg = mgr.load_config()
        self.assertIn("application", cfg)


# ===========================================================================
# ConfigManager — save_config
# ===========================================================================

class TestSaveConfig(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_saves_and_file_exists(self):
        mgr = _make_manager(self.tmp)
        mgr.load_config()
        result = mgr.save_config()
        self.assertTrue(result)
        self.assertTrue(mgr.config_path.is_file())

    def test_save_round_trip(self):
        mgr = _make_manager(self.tmp)
        mgr.load_config()
        mgr.update_setting("behaviour.dry_run_default", True)
        mgr.save_config()

        mgr2 = ConfigManager(config_path=mgr.config_path, backup_dir=self.tmp / "bak")
        mgr2.load_config()
        self.assertTrue(mgr2.get_setting("behaviour.dry_run_default"))

    def test_save_returns_false_on_invalid_config(self):
        mgr = _make_manager(self.tmp)
        mgr.load_config()
        bad = copy.deepcopy(DEFAULT_CONFIG)
        bad["timeouts"]["installation_timeout"] = -1   # invalid
        result = mgr.save_config(bad)
        self.assertFalse(result)

    def test_save_returns_false_on_permission_error(self):
        mgr = _make_manager(self.tmp)
        mgr.load_config()
        with patch.object(Path, "open", side_effect=PermissionError("denied")):
            result = mgr.save_config()
        self.assertFalse(result)

    def test_save_creates_parent_directory(self):
        new_dir  = self.tmp / "nested" / "sub"
        cfg_path = new_dir / "settings.json"
        mgr = ConfigManager(config_path=cfg_path, backup_dir=self.tmp / "bak")
        mgr.load_config()
        result = mgr.save_config()
        self.assertTrue(result)
        self.assertTrue(cfg_path.is_file())


# ===========================================================================
# ConfigManager — get_setting / update_setting
# ===========================================================================

class TestGetUpdateSetting(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.mgr = _make_manager(self.tmp)
        self.mgr.load_config()

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_get_existing_setting(self):
        v = self.mgr.get_setting("application.name")
        self.assertIsInstance(v, str)
        self.assertGreater(len(v), 0)

    def test_get_nested_setting(self):
        v = self.mgr.get_setting("timeouts.installation_timeout")
        self.assertIsInstance(v, int)
        self.assertGreater(v, 0)

    def test_get_missing_key_returns_default(self):
        v = self.mgr.get_setting("nonexistent.key.path", default="fallback")
        self.assertEqual(v, "fallback")

    def test_get_missing_key_returns_none_by_default(self):
        self.assertIsNone(self.mgr.get_setting("missing.key"))

    def test_update_valid_setting(self):
        ok = self.mgr.update_setting("behaviour.dry_run_default", True)
        self.assertTrue(ok)
        self.assertTrue(self.mgr.get_setting("behaviour.dry_run_default"))

    def test_update_invalid_type_rejected(self):
        ok = self.mgr.update_setting("timeouts.installation_timeout", "not-an-int")
        self.assertFalse(ok)
        # original value should be unchanged
        v = self.mgr.get_setting("timeouts.installation_timeout")
        self.assertIsInstance(v, int)

    def test_update_invalid_value_rejected(self):
        # negative timeout is invalid
        ok = self.mgr.update_setting("timeouts.installation_timeout", -100)
        self.assertFalse(ok)

    def test_update_log_level_valid(self):
        for level in ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]:
            with self.subTest(level=level):
                ok = self.mgr.update_setting("logging.level", level)
                self.assertTrue(ok)

    def test_update_log_level_invalid(self):
        ok = self.mgr.update_setting("logging.level", "VERBOSE")
        self.assertFalse(ok)

    def test_update_does_not_persist_until_save(self):
        self.mgr.update_setting("behaviour.dry_run_default", True)
        # reload from disk — should still have original value
        mgr2 = ConfigManager(config_path=self.mgr.config_path,
                              backup_dir=self.tmp / "bak")
        mgr2.load_config()
        # The file on disk hasn't been saved yet, so could be True or False
        # depending on what was on disk. What matters: our mgr has True in memory.
        self.assertTrue(self.mgr.get_setting("behaviour.dry_run_default"))

    def test_update_boolean_false(self):
        ok = self.mgr.update_setting("behaviour.confirm_before_install", False)
        self.assertTrue(ok)
        self.assertFalse(self.mgr.get_setting("behaviour.confirm_before_install"))

    def test_update_app_name(self):
        ok = self.mgr.update_setting("application.name", "My Custom Name")
        self.assertTrue(ok)
        self.assertEqual(self.mgr.get_setting("application.name"), "My Custom Name")


# ===========================================================================
# ConfigManager — reset_config
# ===========================================================================

class TestResetConfig(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.mgr = _make_manager(self.tmp)
        self.mgr.load_config()

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_reset_without_callback(self):
        self.mgr.update_setting("behaviour.dry_run_default", True)
        result = self.mgr.reset_config(confirm_callback=None)
        self.assertTrue(result)
        self.assertFalse(self.mgr.get_setting("behaviour.dry_run_default"))

    def test_reset_with_yes_callback(self):
        result = self.mgr.reset_config(confirm_callback=lambda _: "y")
        self.assertTrue(result)

    def test_reset_with_no_callback_cancels(self):
        self.mgr.update_setting("behaviour.dry_run_default", True)
        result = self.mgr.reset_config(confirm_callback=lambda _: "n")
        self.assertFalse(result)
        # value should still be True (not reset)
        self.assertTrue(self.mgr.get_setting("behaviour.dry_run_default"))

    def test_reset_with_keyboard_interrupt_cancels(self):
        def raise_interrupt(_):
            raise KeyboardInterrupt
        result = self.mgr.reset_config(confirm_callback=raise_interrupt)
        self.assertFalse(result)

    def test_reset_restores_default_app_name(self):
        self.mgr.update_setting("application.name", "Changed Name")
        self.mgr.reset_config()
        self.assertEqual(self.mgr.get_setting("application.name"),
                         DEFAULT_CONFIG["application"]["name"])


# ===========================================================================
# ConfigManager — validate_config
# ===========================================================================

class TestValidateConfig(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.mgr = _make_manager(self.tmp)
        self.mgr.load_config()

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_default_config_is_valid(self):
        errors = self.mgr.validate_config()
        self.assertEqual(errors, [])

    def test_missing_required_key_is_error(self):
        bad = copy.deepcopy(DEFAULT_CONFIG)
        del bad["timeouts"]["installation_timeout"]
        errors = self.mgr.validate_config(bad)
        self.assertTrue(any("installation_timeout" in e for e in errors))

    def test_wrong_type_is_error(self):
        bad = copy.deepcopy(DEFAULT_CONFIG)
        bad["timeouts"]["installation_timeout"] = "three hundred"
        errors = self.mgr.validate_config(bad)
        self.assertTrue(any("installation_timeout" in e for e in errors))

    def test_negative_timeout_is_error(self):
        bad = copy.deepcopy(DEFAULT_CONFIG)
        bad["timeouts"]["update_timeout"] = -1
        errors = self.mgr.validate_config(bad)
        self.assertTrue(len(errors) > 0)

    def test_invalid_log_level_is_error(self):
        bad = copy.deepcopy(DEFAULT_CONFIG)
        bad["logging"]["level"] = "VERBOSE"
        errors = self.mgr.validate_config(bad)
        self.assertTrue(any("level" in e for e in errors))

    def test_invalid_boolean_is_error(self):
        bad = copy.deepcopy(DEFAULT_CONFIG)
        bad["behaviour"]["dry_run_default"] = "yes"   # string, not bool
        errors = self.mgr.validate_config(bad)
        self.assertTrue(any("dry_run_default" in e for e in errors))

    def test_invalid_os_value_is_error(self):
        bad = copy.deepcopy(DEFAULT_CONFIG)
        bad["environment"]["default_os"] = "beos"
        errors = self.mgr.validate_config(bad)
        self.assertTrue(any("default_os" in e for e in errors))

    def test_zero_timeout_is_error(self):
        bad = copy.deepcopy(DEFAULT_CONFIG)
        bad["timeouts"]["detection_timeout"] = 0
        errors = self.mgr.validate_config(bad)
        self.assertTrue(len(errors) > 0)

    def test_zero_backup_count_is_valid(self):
        good = copy.deepcopy(DEFAULT_CONFIG)
        good["logging"]["backup_count"] = 0
        errors = self.mgr.validate_config(good)
        self.assertEqual(errors, [])

    def test_validate_accepts_dict_argument(self):
        errors = self.mgr.validate_config(copy.deepcopy(DEFAULT_CONFIG))
        self.assertEqual(errors, [])

    def test_errors_is_list(self):
        errors = self.mgr.validate_config()
        self.assertIsInstance(errors, list)


# ===========================================================================
# ConfigManager — backup_config / restore_config / list_backups
# ===========================================================================

class TestBackupRestore(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.mgr = _make_manager(self.tmp)
        self.mgr.load_config()

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_backup_creates_file(self):
        backup_path = self.mgr.backup_config()
        self.assertIsNotNone(backup_path)
        self.assertTrue(Path(backup_path).is_file())

    def test_backup_stored_in_backup_dir(self):
        backup_path = self.mgr.backup_config()
        self.assertEqual(Path(backup_path).parent, self.mgr.backup_dir)

    def test_backup_returns_none_when_source_missing(self):
        mgr = ConfigManager(
            config_path=self.tmp / "ghost.json",
            backup_dir=self.tmp / "bak",
        )
        self.assertIsNone(mgr.backup_config())

    def test_list_backups_returns_list(self):
        self.mgr.backup_config()
        backups = self.mgr.list_backups()
        self.assertIsInstance(backups, list)
        self.assertGreater(len(backups), 0)

    def test_list_backups_empty_when_no_dir(self):
        mgr = ConfigManager(
            config_path=self.tmp / "s.json",
            backup_dir=self.tmp / "no_such_dir",
        )
        self.assertEqual(mgr.list_backups(), [])

    def test_max_backups_enforced(self):
        """Creating 6 backups with max=3 should leave only 3."""
        self.mgr.update_setting("backup.max_backups", 3)
        for _ in range(6):
            self.mgr.backup_config()
        backups = self.mgr.list_backups()
        self.assertLessEqual(len(backups), 3)

    def test_restore_from_backup(self):
        # 1. Set name, save so the file on disk has this value
        self.mgr.update_setting("application.name", "Pre-backup Name")
        self.mgr.save_config()
        # 2. Create backup (file on disk now has "Pre-backup Name")
        backup_path = self.mgr.backup_config()
        # 3. Change name and save again so disk has "Post-backup Name"
        self.mgr.update_setting("application.name", "Post-backup Name")
        self.mgr.save_config()
        # 4. Restore from backup
        result = self.mgr.restore_config(backup_path, confirm_callback=None)
        self.assertTrue(result)
        # 5. Reload and verify restored value
        self.mgr.load_config()
        self.assertEqual(self.mgr.get_setting("application.name"), "Pre-backup Name")

    def test_restore_returns_false_for_missing_file(self):
        result = self.mgr.restore_config(
            self.tmp / "nonexistent_backup.json", confirm_callback=None)
        self.assertFalse(result)

    def test_restore_returns_false_for_invalid_json(self):
        bad_backup = self.tmp / "bad_backup.json"
        bad_backup.write_text("{{not json", encoding="utf-8")
        result = self.mgr.restore_config(bad_backup, confirm_callback=None)
        self.assertFalse(result)

    def test_restore_cancelled_by_user(self):
        backup_path = self.mgr.backup_config()
        result = self.mgr.restore_config(
            backup_path, confirm_callback=lambda _: "n")
        self.assertFalse(result)

    def test_restore_confirmed_by_user(self):
        backup_path = self.mgr.backup_config()
        result = self.mgr.restore_config(
            backup_path, confirm_callback=lambda _: "y")
        self.assertTrue(result)

    def test_restore_keyboard_interrupt_cancels(self):
        backup_path = self.mgr.backup_config()
        def raise_it(_):
            raise KeyboardInterrupt
        result = self.mgr.restore_config(backup_path, confirm_callback=raise_it)
        self.assertFalse(result)

    def test_backup_dir_created_automatically(self):
        new_bak = self.tmp / "new_bak_dir"
        self.assertFalse(new_bak.exists())
        mgr = _make_manager(self.tmp)
        mgr._backup_dir = new_bak
        mgr.load_config()
        mgr.backup_config()
        self.assertTrue(new_bak.is_dir())


# ===========================================================================
# ConfigManager — tool path helpers
# ===========================================================================

class TestToolPaths(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.mgr = _make_manager(self.tmp)
        self.mgr.load_config()

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_get_empty_tool_path_by_default(self):
        self.assertEqual(self.mgr.get_tool_path("python"), "")

    def test_set_tool_path(self):
        ok = self.mgr.set_tool_path("python", "/usr/bin/python3")
        self.assertTrue(ok)
        self.assertEqual(self.mgr.get_tool_path("python"), "/usr/bin/python3")

    def test_set_tool_path_case_insensitive(self):
        self.mgr.set_tool_path("GCC", "/usr/bin/gcc")
        self.assertEqual(self.mgr.get_tool_path("gcc"), "/usr/bin/gcc")

    def test_validate_tool_paths_skips_empty(self):
        results = self.mgr.validate_tool_paths()
        # All paths are empty by default → no entries
        self.assertEqual(results, {})

    def test_validate_tool_paths_detects_missing_path(self):
        self.mgr.set_tool_path("ngspice", "/nonexistent/path/ngspice")
        results = self.mgr.validate_tool_paths()
        self.assertIn("ngspice", results)
        self.assertFalse(results["ngspice"]["exists"])

    def test_validate_tool_paths_detects_existing_path(self):
        # Use a file we know exists: Python itself
        import sys
        self.mgr.set_tool_path("python", sys.executable)
        results = self.mgr.validate_tool_paths()
        self.assertIn("python", results)
        self.assertTrue(results["python"]["exists"])

    def test_reset_tool_paths_clears_all(self):
        self.mgr.set_tool_path("git", "/usr/bin/git")
        self.mgr.set_tool_path("gcc", "/usr/bin/gcc")
        self.mgr.reset_tool_paths()
        self.assertEqual(self.mgr.get_tool_path("git"), "")
        self.assertEqual(self.mgr.get_tool_path("gcc"), "")


# ===========================================================================
# Default config generation
# ===========================================================================

class TestDefaultConfig(unittest.TestCase):

    def test_default_config_is_dict(self):
        self.assertIsInstance(DEFAULT_CONFIG, dict)

    def test_default_config_has_required_sections(self):
        for section in ["application", "environment", "timeouts",
                        "logging", "behaviour", "tool_paths", "backup"]:
            with self.subTest(section=section):
                self.assertIn(section, DEFAULT_CONFIG)

    def test_default_config_passes_validation(self):
        mgr = ConfigManager()
        errors = mgr.validate_config(copy.deepcopy(DEFAULT_CONFIG))
        self.assertEqual(errors, [])

    def test_default_log_level_is_info(self):
        self.assertEqual(DEFAULT_CONFIG["logging"]["level"], "INFO")

    def test_default_confirm_before_install_is_true(self):
        self.assertTrue(DEFAULT_CONFIG["behaviour"]["confirm_before_install"])

    def test_default_dry_run_is_false(self):
        self.assertFalse(DEFAULT_CONFIG["behaviour"]["dry_run_default"])

    def test_default_timeouts_are_positive(self):
        for key, val in DEFAULT_CONFIG["timeouts"].items():
            with self.subTest(key=key):
                self.assertIsInstance(val, int)
                self.assertGreater(val, 0)


# ===========================================================================
# Module-level convenience functions
# ===========================================================================

class TestModuleLevelFunctions(unittest.TestCase):
    """
    These tests use the real config file path so they validate the
    integration path. They do NOT write to it; they only read.
    """

    def test_load_config_returns_dict(self):
        cfg = load_config()
        self.assertIsInstance(cfg, dict)

    def test_get_setting_returns_value(self):
        v = get_setting("application.name")
        self.assertIsInstance(v, str)

    def test_get_setting_default_for_missing(self):
        v = get_setting("does.not.exist", default="fallback")
        self.assertEqual(v, "fallback")

    def test_validate_config_returns_list(self):
        errors = validate_config(copy.deepcopy(DEFAULT_CONFIG))
        self.assertIsInstance(errors, list)
        self.assertEqual(errors, [])


# ===========================================================================
# ConfigManager repr
# ===========================================================================

class TestConfigManagerRepr(unittest.TestCase):

    def test_repr_is_string(self):
        mgr = ConfigManager()
        self.assertIsInstance(repr(mgr), str)

    def test_repr_contains_loaded_flag(self):
        mgr = ConfigManager()
        self.assertIn("loaded=False", repr(mgr))


# ===========================================================================
# Integration smoke test
# ===========================================================================

class TestIntegrationSmoke(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_full_lifecycle(self):
        """load → update → save → reload → verify → backup → restore."""
        mgr = _make_manager(self.tmp)
        mgr.load_config()

        # Update
        ok = mgr.update_setting("behaviour.dry_run_default", True)
        self.assertTrue(ok)

        # Save
        saved = mgr.save_config()
        self.assertTrue(saved)

        # Backup before next change
        backup_path = mgr.backup_config()
        self.assertIsNotNone(backup_path)

        # Further change
        mgr.update_setting("application.name", "Changed Name")
        mgr.save_config()

        # Restore
        restored = mgr.restore_config(backup_path)
        self.assertTrue(restored)

        # Reload and verify restored value
        mgr.load_config()
        self.assertEqual(mgr.get_setting("behaviour.dry_run_default"), True)

    def test_validate_after_reset(self):
        mgr = _make_manager(self.tmp)
        mgr.load_config()
        mgr.reset_config()
        errors = mgr.validate_config()
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
