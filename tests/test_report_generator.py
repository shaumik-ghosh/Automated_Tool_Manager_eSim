"""
tests/test_report_generator.py
================================
Comprehensive tests for modules/report_generator.py.

All file I/O is redirected to temporary directories so the production
``reports/`` folder is never touched.

Run with:
    python -m unittest tests.test_report_generator -v
"""

import csv
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from modules.report_generator import (
    generate_detection_report,
    generate_installation_report,
    generate_update_report,
    generate_compatibility_report,
    generate_system_report,
    list_reports,
    FMT_TXT, FMT_JSON, FMT_CSV,
    RPT_DETECTION, RPT_INSTALLATION, RPT_UPDATE,
    RPT_COMPATIBILITY, RPT_SYSTEM,
    SUPPORTED_FORMATS,
    _ensure_reports_dir,
    _save_file,
    _save_json,
    _save_csv,
)


# ---------------------------------------------------------------------------
# Shared sample data
# ---------------------------------------------------------------------------

SAMPLE_DETECTION = {
    "python": {
        "name": "Python",
        "installed": True,
        "version": "3.14.0",
        "path": "/usr/bin/python3",
        "error": None,
    },
    "ngspice": {
        "name": "Ngspice",
        "installed": False,
        "version": None,
        "path": None,
        "error": "command not found",
    },
}

SAMPLE_INSTALL = [
    {
        "tool_key":    "ngspice",
        "tool_name":   "Ngspice",
        "success":     True,
        "dry_run":     False,
        "cancelled":   False,
        "stdout":      "Installed OK",
        "error":       None,
        "return_code": 0,
    },
    {
        "tool_key":    "kicad",
        "tool_name":   "KiCad",
        "success":     False,
        "dry_run":     False,
        "cancelled":   True,
        "stdout":      "",
        "error":       None,
        "return_code": None,
    },
]

SAMPLE_UPDATE = {
    "ngspice": {
        "tool_name":         "Ngspice",
        "installed_version": "36",
        "available_version": "40",
        "status":            "UPDATE_AVAILABLE",
        "error":             None,
    },
    "git": {
        "tool_name":         "Git",
        "installed_version": "2.43.0",
        "available_version": "2.43.0",
        "status":            "UP_TO_DATE",
        "error":             None,
    },
}

SAMPLE_COMPAT = {
    "python": {
        "tool_name":           "Python",
        "installed_version":   "3.14.0",
        "min_version":         "3.8",
        "recommended_version": "3.10",
        "status":              "COMPATIBLE",
        "explanation":         "Version meets requirements.",
        "recommended_action":  "",
    },
    "ngspice": {
        "tool_name":           "Ngspice",
        "installed_version":   None,
        "min_version":         "36",
        "recommended_version": "40",
        "status":              "NOT_INSTALLED",
        "explanation":         "Ngspice is not installed.",
        "recommended_action":  "Install ngspice.",
    },
}


# ===========================================================================
# Internal helpers
# ===========================================================================

class TestEnsureReportsDir(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_creates_directory(self):
        new_dir = self.tmp / "reports"
        self.assertFalse(new_dir.exists())
        result = _ensure_reports_dir(new_dir)
        self.assertIsNotNone(result)
        self.assertTrue(new_dir.is_dir())

    def test_existing_directory_returned(self):
        result = _ensure_reports_dir(self.tmp)
        self.assertEqual(result, self.tmp)

    def test_returns_none_on_permission_error(self):
        with patch("pathlib.Path.mkdir", side_effect=PermissionError("denied")):
            result = _ensure_reports_dir(self.tmp / "noaccess")
        self.assertIsNone(result)


class TestSaveFile(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_writes_content(self):
        p = self.tmp / "out.txt"
        ok = _save_file(p, "hello world")
        self.assertTrue(ok)
        self.assertEqual(p.read_text(encoding="utf-8"), "hello world")

    def test_returns_false_on_permission_error(self):
        p = self.tmp / "out.txt"
        with patch("pathlib.Path.write_text", side_effect=PermissionError("denied")):
            ok = _save_file(p, "data")
        self.assertFalse(ok)


class TestSaveJson(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_valid_data_written_as_json(self):
        p = self.tmp / "data.json"
        ok = _save_json(p, {"key": "value", "num": 42})
        self.assertTrue(ok)
        loaded = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(loaded["key"], "value")
        self.assertEqual(loaded["num"], 42)

    def test_returns_false_on_io_error(self):
        p = self.tmp / "data.json"
        with patch("pathlib.Path.write_text", side_effect=OSError("disk full")):
            ok = _save_json(p, {"k": "v"})
        self.assertFalse(ok)


class TestSaveCsv(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_csv_has_header_and_rows(self):
        p = self.tmp / "out.csv"
        fields = ["a", "b", "c"]
        rows   = [{"a": 1, "b": 2, "c": 3}, {"a": 4, "b": 5, "c": 6}]
        ok = _save_csv(p, fields, rows)
        self.assertTrue(ok)
        with open(p, newline="", encoding="utf-8") as fh:
            reader = list(csv.DictReader(fh))
        self.assertEqual(len(reader), 2)
        self.assertEqual(reader[0]["a"], "1")

    def test_returns_false_on_io_error(self):
        p = self.tmp / "out.csv"
        with patch("pathlib.Path.open", side_effect=PermissionError("denied")):
            ok = _save_csv(p, ["a"], [{"a": 1}])
        self.assertFalse(ok)


# ===========================================================================
# generate_detection_report
# ===========================================================================

class TestGenerateDetectionReport(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def _gen(self, fmt):
        return generate_detection_report(SAMPLE_DETECTION, fmt=fmt,
                                         reports_dir=self.tmp)

    def test_txt_returns_path(self):
        p = self._gen(FMT_TXT)
        self.assertIsNotNone(p)
        self.assertTrue(p.is_file())

    def test_txt_filename_prefix(self):
        p = self._gen(FMT_TXT)
        self.assertTrue(p.name.startswith(RPT_DETECTION))

    def test_txt_contains_tool_names(self):
        p = self._gen(FMT_TXT)
        content = p.read_text(encoding="utf-8")
        self.assertIn("Python", content)
        self.assertIn("Ngspice", content)

    def test_txt_contains_ok_and_missing_markers(self):
        p = self._gen(FMT_TXT)
        content = p.read_text(encoding="utf-8")
        self.assertIn("[OK]", content)
        self.assertIn("[--]", content)

    def test_json_returns_path(self):
        p = self._gen(FMT_JSON)
        self.assertIsNotNone(p)
        self.assertTrue(p.name.endswith(".json"))

    def test_json_structure(self):
        p = self._gen(FMT_JSON)
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(data["report_type"], "Tool Detection Report")
        self.assertIn("tools", data)
        self.assertIn("python", data["tools"])

    def test_csv_returns_path(self):
        p = self._gen(FMT_CSV)
        self.assertIsNotNone(p)
        self.assertTrue(p.name.endswith(".csv"))

    def test_csv_has_expected_columns(self):
        p = self._gen(FMT_CSV)
        with open(p, newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            self.assertIn("tool_key", reader.fieldnames)
            self.assertIn("installed", reader.fieldnames)

    def test_unsupported_format_returns_none(self):
        p = generate_detection_report(SAMPLE_DETECTION, fmt="xml",
                                      reports_dir=self.tmp)
        self.assertIsNone(p)

    def test_invalid_input_type_returns_none(self):
        p = generate_detection_report("not a dict", fmt=FMT_TXT,
                                      reports_dir=self.tmp)
        self.assertIsNone(p)

    def test_returns_none_when_dir_creation_fails(self):
        with patch("modules.report_generator._ensure_reports_dir",
                   return_value=None):
            p = generate_detection_report(SAMPLE_DETECTION, fmt=FMT_TXT)
        self.assertIsNone(p)

    def test_empty_detection_results(self):
        p = generate_detection_report({}, fmt=FMT_TXT, reports_dir=self.tmp)
        self.assertIsNotNone(p)
        self.assertTrue(p.is_file())


# ===========================================================================
# generate_installation_report
# ===========================================================================

class TestGenerateInstallationReport(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def _gen(self, fmt):
        return generate_installation_report(SAMPLE_INSTALL, fmt=fmt,
                                            reports_dir=self.tmp)

    def test_txt_created(self):
        p = self._gen(FMT_TXT)
        self.assertIsNotNone(p)
        self.assertTrue(p.name.startswith(RPT_INSTALLATION))

    def test_txt_contains_tool_names(self):
        p = self._gen(FMT_TXT)
        content = p.read_text(encoding="utf-8")
        self.assertIn("Ngspice", content)
        self.assertIn("KiCad", content)

    def test_json_structure(self):
        p = self._gen(FMT_JSON)
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(data["report_type"], "Installation Report")
        self.assertIsInstance(data["results"], list)
        self.assertEqual(len(data["results"]), 2)

    def test_csv_rows(self):
        p = self._gen(FMT_CSV)
        with open(p, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["tool_key"], "ngspice")

    def test_unsupported_format_returns_none(self):
        p = generate_installation_report(SAMPLE_INSTALL, fmt="html",
                                         reports_dir=self.tmp)
        self.assertIsNone(p)

    def test_non_list_returns_none(self):
        p = generate_installation_report({"key": "val"}, fmt=FMT_TXT,
                                         reports_dir=self.tmp)
        self.assertIsNone(p)

    def test_object_attributes_extracted(self):
        """InstallResult-like objects (with attributes) should be accepted."""
        class FakeResult:
            tool_key    = "git"
            tool_name   = "Git"
            success     = True
            dry_run     = False
            cancelled   = False
            stdout      = "Done"
            error       = None
            return_code = 0

        p = generate_installation_report([FakeResult()], fmt=FMT_JSON,
                                         reports_dir=self.tmp)
        self.assertIsNotNone(p)
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(data["results"][0]["tool_name"], "Git")


# ===========================================================================
# generate_update_report
# ===========================================================================

class TestGenerateUpdateReport(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def _gen(self, fmt):
        return generate_update_report(SAMPLE_UPDATE, fmt=fmt,
                                      reports_dir=self.tmp)

    def test_txt_created(self):
        p = self._gen(FMT_TXT)
        self.assertIsNotNone(p)
        self.assertTrue(p.name.startswith(RPT_UPDATE))

    def test_txt_contains_versions(self):
        p = self._gen(FMT_TXT)
        content = p.read_text(encoding="utf-8")
        self.assertIn("Ngspice", content)
        self.assertIn("36", content)
        self.assertIn("40", content)

    def test_json_structure(self):
        p = self._gen(FMT_JSON)
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(data["report_type"], "Update Report")
        keys = [r["tool_key"] for r in data["results"]]
        self.assertIn("ngspice", keys)

    def test_csv_has_status_column(self):
        p = self._gen(FMT_CSV)
        with open(p, newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            self.assertIn("status", reader.fieldnames)

    def test_unsupported_format_returns_none(self):
        p = generate_update_report(SAMPLE_UPDATE, fmt="pdf",
                                   reports_dir=self.tmp)
        self.assertIsNone(p)

    def test_non_dict_returns_none(self):
        p = generate_update_report(["list"], fmt=FMT_TXT,
                                   reports_dir=self.tmp)
        self.assertIsNone(p)

    def test_object_with_attributes(self):
        class FakeInfo:
            tool_name         = "Make"
            installed_version = "4.3"
            available_version = "4.3"
            status            = "UP_TO_DATE"
            error             = None

        p = generate_update_report({"make": FakeInfo()}, fmt=FMT_JSON,
                                   reports_dir=self.tmp)
        self.assertIsNotNone(p)
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(data["results"][0]["tool_name"], "Make")


# ===========================================================================
# generate_compatibility_report
# ===========================================================================

class TestGenerateCompatibilityReport(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def _gen(self, fmt):
        return generate_compatibility_report(SAMPLE_COMPAT, fmt=fmt,
                                             reports_dir=self.tmp)

    def test_txt_created(self):
        p = self._gen(FMT_TXT)
        self.assertIsNotNone(p)
        self.assertTrue(p.name.startswith(RPT_COMPATIBILITY))

    def test_txt_contains_status_and_action(self):
        p = self._gen(FMT_TXT)
        content = p.read_text(encoding="utf-8")
        self.assertIn("COMPATIBLE", content)
        self.assertIn("Install ngspice", content)

    def test_json_structure(self):
        p = self._gen(FMT_JSON)
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(data["report_type"], "Compatibility Report")
        self.assertIsInstance(data["results"], list)

    def test_csv_contains_recommended_version(self):
        p = self._gen(FMT_CSV)
        with open(p, newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            self.assertIn("recommended_version", reader.fieldnames)

    def test_unsupported_format_returns_none(self):
        p = generate_compatibility_report(SAMPLE_COMPAT, fmt="rtf",
                                          reports_dir=self.tmp)
        self.assertIsNone(p)

    def test_non_dict_returns_none(self):
        p = generate_compatibility_report(None, fmt=FMT_TXT,
                                          reports_dir=self.tmp)
        self.assertIsNone(p)

    def test_object_attributes_extracted(self):
        class FakeCompat:
            tool_name           = "GCC"
            installed_version   = "13.0"
            min_version         = "10.0"
            recommended_version = "13.0"
            status              = "COMPATIBLE"
            explanation         = "Fine"
            recommended_action  = ""

        p = generate_compatibility_report({"gcc": FakeCompat()}, fmt=FMT_JSON,
                                          reports_dir=self.tmp)
        self.assertIsNotNone(p)
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(data["results"][0]["tool_name"], "GCC")


# ===========================================================================
# generate_system_report
# ===========================================================================

class TestGenerateSystemReport(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def _gen(self, fmt):
        return generate_system_report(SAMPLE_DETECTION, SAMPLE_COMPAT,
                                      fmt=fmt, reports_dir=self.tmp)

    def test_txt_created(self):
        p = self._gen(FMT_TXT)
        self.assertIsNotNone(p)
        self.assertTrue(p.name.startswith(RPT_SYSTEM))

    def test_txt_contains_summary_counts(self):
        p = self._gen(FMT_TXT)
        content = p.read_text(encoding="utf-8")
        self.assertIn("Total Tools", content)
        self.assertIn("Installed", content)
        self.assertIn("Missing", content)

    def test_json_summary_counts(self):
        p = self._gen(FMT_JSON)
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(data["summary"]["total_tools"], len(SAMPLE_DETECTION))
        self.assertEqual(data["summary"]["installed"], 1)   # only python is installed
        self.assertEqual(data["summary"]["missing"], 1)

    def test_json_has_tools_and_compatibility_sections(self):
        p = self._gen(FMT_JSON)
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertIn("tools", data)
        self.assertIn("compatibility", data)

    def test_csv_merged_columns(self):
        p = self._gen(FMT_CSV)
        with open(p, newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            self.assertIn("compat_status", reader.fieldnames)
            self.assertIn("installed", reader.fieldnames)

    def test_unsupported_format_returns_none(self):
        p = generate_system_report(SAMPLE_DETECTION, SAMPLE_COMPAT,
                                   fmt="xls", reports_dir=self.tmp)
        self.assertIsNone(p)

    def test_non_dict_detection_returns_none(self):
        p = generate_system_report(None, SAMPLE_COMPAT, fmt=FMT_TXT,
                                   reports_dir=self.tmp)
        self.assertIsNone(p)

    def test_non_dict_compat_returns_none(self):
        p = generate_system_report(SAMPLE_DETECTION, None, fmt=FMT_TXT,
                                   reports_dir=self.tmp)
        self.assertIsNone(p)

    def test_empty_dicts_still_produce_report(self):
        p = generate_system_report({}, {}, fmt=FMT_TXT, reports_dir=self.tmp)
        self.assertIsNotNone(p)
        self.assertTrue(p.is_file())


# ===========================================================================
# list_reports
# ===========================================================================

class TestListReports(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def _write(self, name: str) -> Path:
        p = self.tmp / name
        p.write_text("content", encoding="utf-8")
        return p

    def test_empty_directory_returns_empty_list(self):
        result = list_reports(reports_dir=self.tmp)
        self.assertEqual(result, [])

    def test_nonexistent_directory_returns_empty_list(self):
        result = list_reports(reports_dir=self.tmp / "ghost")
        self.assertEqual(result, [])

    def test_returns_list_of_paths(self):
        self._write("detection_20250101_120000.txt")
        self._write("system_20250101_120100.json")
        result = list_reports(reports_dir=self.tmp)
        self.assertIsInstance(result, list)
        self.assertEqual(len(result), 2)
        for p in result:
            self.assertIsInstance(p, Path)

    def test_all_three_formats_included(self):
        self._write("detection_20250101_120000.txt")
        self._write("compat_20250101_120100.json")
        self._write("update_20250101_120200.csv")
        result = list_reports(reports_dir=self.tmp)
        exts = {p.suffix for p in result}
        self.assertIn(".txt", exts)
        self.assertIn(".json", exts)
        self.assertIn(".csv", exts)

    def test_sorted_newest_first(self):
        """Files already created with tiny time gaps should come back newest-first."""
        import time
        p1 = self._write("detection_20250101_120000.txt")
        time.sleep(0.05)
        p2 = self._write("system_20250101_120001.txt")
        result = list_reports(reports_dir=self.tmp)
        # p2 is newer, should be first
        self.assertEqual(result[0], p2)

    def test_no_duplicates(self):
        self._write("detection_20250101_120000.txt")
        result = list_reports(reports_dir=self.tmp)
        self.assertEqual(len(result), len(set(result)))


# ===========================================================================
# SUPPORTED_FORMATS constant
# ===========================================================================

class TestConstants(unittest.TestCase):

    def test_supported_formats_contains_expected(self):
        self.assertIn(FMT_TXT,  SUPPORTED_FORMATS)
        self.assertIn(FMT_JSON, SUPPORTED_FORMATS)
        self.assertIn(FMT_CSV,  SUPPORTED_FORMATS)

    def test_report_type_prefixes_non_empty(self):
        for prefix in (RPT_DETECTION, RPT_INSTALLATION, RPT_UPDATE,
                       RPT_COMPATIBILITY, RPT_SYSTEM):
            self.assertTrue(len(prefix) > 0)

    def test_all_format_strings_lowercase(self):
        for fmt in SUPPORTED_FORMATS:
            self.assertEqual(fmt, fmt.lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
