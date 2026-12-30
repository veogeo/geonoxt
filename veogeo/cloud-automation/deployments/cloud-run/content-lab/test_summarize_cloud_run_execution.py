"""Tests for redacted Cloud Run job failure summaries."""

import unittest

from summarize_cloud_run_execution import summarize


class CloudRunExecutionSummaryTests(unittest.TestCase):
    def test_nested_json_logs_and_task_exit_codes_are_reported(self):
        result = summarize(
            {"metadata": {"name": "synthetic-execution"}, "status": {"failedCount": 1}},
            [{"severity": "ERROR", "jsonPayload": {"context": {"message": "AssertionError: hidden details"}}}],
            {"items": [{"status": {"containerStatuses": [{"exit_code": 1}]}}]},
            "synthetic-probe",
        )

        self.assertIn("Probe: synthetic-probe", result)
        self.assertIn("Cloud Logging entries: 1 (ERROR=1)", result)
        self.assertIn("Exception type: AssertionError", result)
        self.assertIn("Cloud Run task exit code: 1", result)
        self.assertFalse(any("hidden details" in line for line in result))

    def test_missing_logs_and_task_details_are_explicit(self):
        result = summarize({}, [], [])

        self.assertIn("No Cloud Logging entries matched this execution.", result)
        self.assertIn("Cloud Run task details unavailable.", result)


if __name__ == "__main__":
    unittest.main()
