import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import soak


class SoakScheduleTests(unittest.TestCase):
    def test_projection_is_not_due_before_deadline(self):
        self.assertFalse(soak.due_projection(3599.9, 3600, 3600))

    def test_projection_is_due_at_deadline(self):
        self.assertTrue(soak.due_projection(3600, 3600, 3600))

    def test_nonpositive_interval_is_never_due(self):
        self.assertFalse(soak.due_projection(100, 0, 0))

    def test_extracts_process_pss(self):
        self.assertEqual(12345, soak.extract_pss_kb("TOTAL PSS: 12,345 TOTAL RSS: 22,000 KB\n"))

    def test_missing_process_pss_is_unknown(self):
        self.assertIsNone(soak.extract_pss_kb("meminfo unavailable"))

    def test_memory_summary_reports_first_last_and_range(self):
        records = [
            {"memory_pss_kb": 900}, {"memory_pss_kb": None}, {"memory_pss_kb": 1100},
        ]
        self.assertEqual(
            {"samples": 2, "first": 900, "last": 1100, "min": 900, "max": 1100, "delta": 200},
            soak.memory_pss_summary(records),
        )

    def test_soak_checkpoints_replace_json_atomically(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            soak.write_checkpoint(target, {"status": "running", "cycles": []})
            soak.write_checkpoint(target, {"status": "passed", "cycles": [{"checks": []}]})
            saved = soak.json.loads((target / "soak-result.json").read_text(encoding="utf-8"))
            self.assertEqual("passed", saved["status"])
            self.assertFalse((target / "soak-result.json.tmp").exists())

    def test_projection_wakes_and_launches_receiver_before_dlna(self):
        adb = unittest.mock.Mock()
        soak.prepare_projection(adb, "com.example.castbay")
        self.assertEqual(
            [
                unittest.mock.call("input keyevent KEYCODE_WAKEUP"),
                unittest.mock.call("monkey -p com.example.castbay 1"),
            ],
            adb.shell.call_args_list,
        )

    def test_failure_capture_writes_local_diagnostics_and_discovery(self):
        adb = Mock()
        adb.run.return_value = "captured"
        adb.shell.return_value = "private snapshot"
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(soak, "diagnostic_events", return_value="event"), \
                patch.object(soak, "mdns_snapshot", return_value={"services": {}}), \
                patch.object(soak, "ssdp_snapshot", return_value="ssdp"):
            soak._capture_failure(adb, "com.example.castbay", Path(directory))
            expected = {
                "logcat.txt", "process-and-services.txt", "device-properties.txt",
                "diagnostic-events.txt", "diagnostics-private-snapshot.txt",
                "mdns-snapshot.json", "ssdp-snapshot.txt",
            }
            self.assertEqual(expected, {path.name for path in Path(directory).iterdir()})


if __name__ == "__main__":
    unittest.main()
