from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tracescope.analyzer import analyze, to_html, to_markdown


def valid_trace():
    return {
        "task": "fix a bug",
        "model": "mock-model",
        "status": "completed",
        "steps": 2,
        "messages": [
            {"role": "system", "content": "rules"},
            {"role": "user", "content": "fix it"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "call_1", "type": "function", "function": {"name": "read_file", "arguments": '{"path":"calc.py"}'}},
                {"id": "call_2", "type": "function", "function": {"name": "run_command", "arguments": '{"command":"pytest"}'}},
            ]},
            {"role": "tool", "tool_call_id": "call_1", "content": "1: return a - b"},
            {"role": "tool", "tool_call_id": "call_2", "content": "ERROR: tests failed"},
            {"role": "assistant", "content": "done"},
        ],
    }


class TraceScopeTests(unittest.TestCase):
    def test_valid_transcript_metrics(self):
        report = analyze(valid_trace(), "demo.json")
        self.assertTrue(report.valid, report.issues)
        self.assertEqual(2, report.assistant_turns)
        self.assertEqual(2, report.tool_calls)
        self.assertEqual(2, report.tool_results)
        self.assertEqual(1, report.tool_errors)
        self.assertEqual({"run_command": 1, "read_file": 1}, report.tools)
        self.assertEqual("completed", report.status)
        self.assertTrue(report.approx_tokens > 0)

    def test_orphan_tool_and_unmatched_result(self):
        report = analyze({"messages": [
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "wrong", "content": "x"},
        ]})
        codes = {issue.code for issue in report.issues}
        self.assertIn("unmatched_tool_result", codes)
        self.assertIn("orphan_tool_call", codes)
        self.assertFalse(report.valid)

    def test_duplicate_ids_and_malformed_arguments(self):
        report = analyze({"messages": [
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": "{not-json"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "x"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "list_files", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "y"},
        ]})
        codes = {issue.code for issue in report.issues}
        self.assertIn("invalid_tool_arguments", codes)
        self.assertIn("duplicate_call_id", codes)

    def test_denied_and_empty_final_warnings(self):
        report = analyze({"messages": [
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "write_file", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "DENIED: user said no"},
            {"role": "assistant", "content": ""},
        ]})
        self.assertEqual(1, report.denied)
        self.assertIn("empty_assistant", {i.code for i in report.issues})
        self.assertTrue(report.valid)  # warning only, no structural error

    def test_missing_messages_is_error_not_crash(self):
        report = analyze({"nothing": True})
        self.assertFalse(report.valid)
        self.assertEqual("messages_missing", report.issues[0].code)
        self.assertIn("INVALID", to_markdown(report))

    def test_markdown_and_html_escape_content(self):
        raw = {"messages": [{"role": "user", "content": "<script>alert(1)</script> | pipe"}]}
        report = analyze(raw)
        md = to_markdown(report)
        html_doc = to_html(report)
        self.assertIn("TraceScope", md)
        self.assertIn("&lt;script&gt;", html_doc)
        self.assertNotIn("<script>alert(1)</script>", html_doc)
        self.assertIn("<title>TraceScope", html_doc)

    def test_cli_report_html_and_check_exit(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "trace.json"
            path.write_text(json.dumps(valid_trace()), encoding="utf-8")
            html_path = Path(td) / "trace.html"
            root = Path(__file__).resolve().parents[1]
            p = subprocess.run([sys.executable, "-m", "tracescope", "report", str(path), "--json", "--html", str(html_path)], cwd=str(root), capture_output=True, text=True)
            self.assertEqual(0, p.returncode, p.stderr)
            data = json.loads(p.stdout)
            self.assertTrue(data["valid"])
            self.assertIn("<html", html_path.read_text(encoding="utf-8"))
            bad = Path(td) / "bad.json"
            bad.write_text(json.dumps({"messages": [{"role": "tool", "tool_call_id": "x", "content": "x"}]}), encoding="utf-8")
            c = subprocess.run([sys.executable, "-m", "tracescope", "check", str(bad)], cwd=str(root), capture_output=True, text=True)
            self.assertEqual(1, c.returncode)
            self.assertIn("INVALID", c.stdout)


if __name__ == "__main__":
    unittest.main()
