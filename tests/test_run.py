"""Checks for the benchmark runner's parsing and cost breakdown."""

import importlib.util
import json
import os
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = importlib.util.spec_from_file_location("bench_run", os.path.join(ROOT, "benchmarks", "run.py"))
bench = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bench)


def assistant(message_id, model, usage, tools=()):
    content = [{"type": "tool_use", "id": f"{message_id}-{i}", "name": name, "input": data} for i, (name, data) in enumerate(tools)]
    return {"type": "assistant", "message": {"id": message_id, "model": model, "usage": usage, "content": content}}


def denial(tool_use_id):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tool_use_id, "is_error": True,
                                                     "content": "Permission to use Bash has been denied."}]}}


class PhaseTests(unittest.TestCase):
    def test_phase_by_tool(self):
        self.assertEqual(bench.phase([{"name": "Edit"}, {"name": "Read"}]), "edit")
        self.assertEqual(bench.phase([{"name": "Agent"}]), "start helper")
        self.assertEqual(bench.phase([{"name": "Bash", "input": {"command": "npx vitest run src"}}]), "check")
        self.assertEqual(bench.phase([{"name": "Bash", "input": {"command": "grep -rn foo src"}}]), "explore")
        self.assertEqual(bench.phase([]), "reply")

    def test_request_cost_uses_cache_write_ttls(self):
        usage = {"input_tokens": 10, "output_tokens": 1000, "cache_read_input_tokens": 100000,
                 "cache_creation_input_tokens": 3000,
                 "cache_creation": {"ephemeral_5m_input_tokens": 1000, "ephemeral_1h_input_tokens": 2000}}
        expected = (10 * 4 + 1000 * 20 + 100000 * 0.2 + 1000 * 5 + 2000 * 8) / 1e6
        self.assertAlmostEqual(bench.request_cost("claude-opus-5-5", usage), expected)
        self.assertIsNone(bench.request_cost("some-other-model", usage))


class BreakdownTests(unittest.TestCase):
    def test_breakdown_counts_each_message_once_and_reads_helpers(self):
        usage = {"input_tokens": 0, "output_tokens": 1000, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
        with tempfile.TemporaryDirectory() as config:
            project = os.path.join(config, "projects", "-tmp-worktree")
            os.makedirs(os.path.join(project, "s1", "subagents"))
            main = [assistant("m1", "claude-opus-5-5", usage, [("Read", {"file_path": "a"})]),
                    assistant("m1", "claude-opus-5-5", usage, [("Edit", {"file_path": "a"})]),
                    assistant("m2", "claude-opus-5-5", usage)]
            helper = [assistant("h1", "claude-sonnet-5-5", usage, [("Bash", {"command": "git diff"})]), denial("h1-0")]
            for path, entries in ((os.path.join(project, "s1.jsonl"), main),
                                  (os.path.join(project, "s1", "subagents", "agent-x.jsonl"), helper)):
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write("\n".join(json.dumps(e) for e in entries) + "\n")
            with open(os.path.join(project, "s1", "subagents", "agent-x.meta.json"), "w", encoding="utf-8") as handle:
                json.dump({"agentType": "general-purpose"}, handle)
            with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": config}):
                data = bench.breakdown("s1")
        self.assertEqual(data["phases"]["edit"]["requests"], 1)  # m1 is one request with two tool calls
        self.assertEqual(data["phases"]["reply"]["requests"], 1)
        self.assertEqual(data["phases"]["helper: general-purpose (sonnet)"]["requests"], 1)
        self.assertAlmostEqual(data["computed_cost_usd"], (2 * 1000 * 20 + 1000 * 10) / 1e6)
        self.assertEqual(data["denied"], [{"command": "git diff"}])

    def test_missing_log_gives_none(self):
        with tempfile.TemporaryDirectory() as config, mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": config}):
            self.assertIsNone(bench.breakdown("missing"))


class ReplyTests(unittest.TestCase):
    def test_model_command(self):
        self.assertEqual(bench.model_command("claude", "/model sonnet\napproved"), ("sonnet", "approved"))
        self.assertEqual(bench.model_command("cursor", "/model sonnet\nok"), ("claude-sonnet-5-5-medium", "ok"))
        self.assertEqual(bench.model_command("claude", "/model haiku"), ("haiku", ""))
        self.assertEqual(bench.model_command("claude", "approved, /model sonnet"), (None, "approved, /model sonnet"))

    def test_score_review(self):
        defects = [{"name": "lint", "pattern": "no-unused-components"}, {"name": "heading", "pattern": "funding"}]
        verdict, found = bench.score_review("**Verdict: changes-required**. 7 vue/no-unused-components errors.", defects)
        self.assertEqual(verdict, "changes-required")
        self.assertEqual(found, {"lint": True, "heading": False})


if __name__ == "__main__":
    unittest.main()
