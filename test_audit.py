import contextlib
import io
import itertools
import json
import os
from pathlib import Path
import runpy
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.request


CLI = Path(__file__).with_name("audit.py")


def observation(identity, trace="synthetic-trace-a", parent=None, **extra):
    return {"id": identity, "traceId": trace, "parentObservationId": parent, **extra}


class AuditTests(unittest.TestCase):
    def invoke(self, arguments):
        output, errors = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", [str(CLI), *map(str, arguments)]), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            with self.assertRaises(SystemExit) as raised:
                runpy.run_path(str(CLI), run_name="__main__")
        return raised.exception.code, output.getvalue(), errors.getvalue()

    def raw(self, text):
        with tempfile.TemporaryDirectory(dir=os.environ["TMP"]) as directory:
            fixture = Path(directory) / "synthetic.json"
            fixture.write_text(text, encoding="utf-8")
            return self.invoke([fixture])

    def run_snapshot(self, snapshot):
        status, output, errors = self.raw(json.dumps(snapshot))
        self.assertEqual(errors, "")
        result = json.loads(output)
        self.assertEqual(status, 0 if result["ok"] else 1)
        return output, result

    def codes(self, snapshot):
        return {d["code"] for d in self.run_snapshot(snapshot)[1]["diagnostics"]}

    def test_two_traces_permutation_and_repeat(self):
        rows = [observation("a"), observation("b", parent="a"),
                observation("c", "synthetic-trace-b"),
                observation("d", "synthetic-trace-b", "c")]
        expected, result = self.run_snapshot(rows)
        self.assertEqual(result, {"diagnostics": [], "graph_complete": True,
                                  "observation_count": 4, "ok": True})
        for permutation in itertools.permutations(rows):
            self.assertEqual(self.run_snapshot(permutation)[0], expected)

    def test_required_fields_and_types(self):
        suffixes = {"id": "observation_id", "traceId": "trace_id",
                    "parentObservationId": "parent_observation_id"}
        for field, suffix in suffixes.items():
            bad = observation("bad")
            del bad[field]
            with self.subTest(field=field, case="missing"):
                self.assertEqual(self.codes([observation("control"), bad]),
                                 {"missing_" + suffix})
            for value in [False, 42, [], {}] + ([None] if field == "id" else []):
                bad = observation("bad")
                bad[field] = value
                with self.subTest(field=field, value=value):
                    self.assertEqual(self.codes([observation("control"), bad]),
                                     {"invalid_" + suffix})

    def test_null_trace_is_unsupported_and_graph_is_withheld(self):
        rows = [observation("control"), observation("unknown", None),
                observation("child", parent="unknown")]
        expected, result = self.run_snapshot(rows)
        self.assertFalse(result["graph_complete"])
        self.assertEqual(result["diagnostics"],
                         [{"code": "unsupported_null_trace_id", "id": "unknown"}])
        for permutation in itertools.permutations(rows):
            self.assertEqual(self.run_snapshot(permutation)[0], expected)

    def test_invalid_records_cannot_create_graph_claims(self):
        rows = [observation("control"), {"id": "invalid"},
                observation("child", parent="invalid")]
        result = self.run_snapshot(rows)[1]
        self.assertFalse(result["graph_complete"])
        self.assertEqual({d["code"] for d in result["diagnostics"]},
                         {"missing_trace_id", "missing_parent_observation_id"})

    def test_graph_errors_are_distinct_and_deterministic(self):
        cases = [([observation("same"), observation("same")],
                  "duplicate_observation_id"),
                 ([observation("orphan", parent="unknown")], "orphan_parent"),
                 ([observation("a"), observation("b", "synthetic-trace-b", "a")],
                  "cross_trace_parent"),
                 ([observation("a", parent="b"), observation("b", parent="a")],
                  "parent_cycle")]
        for rows, code in cases:
            rows = [observation("control"), *rows]
            with self.subTest(code=code):
                expected, result = self.run_snapshot(rows)
                self.assertEqual({d["code"] for d in result["diagnostics"]}, {code})
                self.assertEqual(self.run_snapshot(list(reversed(rows)))[0], expected)

    def test_self_cycle_and_deep_chain(self):
        self.assertEqual(self.codes([observation("control"),
                                    observation("self", parent="self")]), {"parent_cycle"})
        rows = [observation(str(i), parent=str(i - 1) if i else None)
                for i in range(2500)]
        self.assertTrue(self.run_snapshot(rows)[1]["ok"])
        rows[0]["parentObservationId"] = "2499"
        result = self.run_snapshot(rows)[1]
        self.assertEqual(len(result["diagnostics"][0]["ids"]), 2500)

    def test_duplicate_ids_withhold_ambiguous_graph(self):
        rows = [observation("control"), observation("a"),
                observation("a", "synthetic-trace-b"), observation("b", parent="a")]
        result = self.run_snapshot(rows)[1]
        self.assertFalse(result["graph_complete"])
        self.assertEqual(result["diagnostics"],
                         [{"code": "duplicate_observation_id", "count": 2, "id": "a"}])

    def test_empty_strings_follow_schema_and_physical_parent_is_used(self):
        self.assertTrue(self.run_snapshot([observation("", ""),
                                          observation("child", "", "")])[1]["ok"])
        self.assertEqual(self.codes([observation("control"),
                                    observation("logical", parent="missing",
                                                isRootObservation=True)]), {"orphan_parent"})

    def test_payloads_are_never_printed(self):
        secret = "SYNTHETIC_PROMPT_DO_NOT_PRINT"
        output, _ = self.run_snapshot([observation("control"),
                                      observation("bad", parent="absent", input=secret,
                                                  output=secret, metadata={secret: secret})])
        self.assertNotIn(secret, output)
        status, output, errors = self.raw('{"input":"' + secret)
        self.assertEqual(status, 1)
        self.assertNotIn(secret, output + errors)

    def test_invalid_container_and_record(self):
        self.assertEqual(self.codes({"data": []}), {"invalid_snapshot"})
        self.assertEqual(self.codes([observation("control"), None]), {"invalid_observation"})
        self.assertTrue(self.run_snapshot([])[1]["ok"])

    def test_json_and_file_errors(self):
        for text in ['{', '[NaN]', '[{"id":"a","id":"b"}]']:
            with self.subTest(text=text):
                status, output, _ = self.raw(text)
                self.assertEqual(status, 1)
                self.assertEqual(json.loads(output)["diagnostics"], [{"code": "invalid_json"}])
        status, output, _ = self.invoke([Path(os.environ["HOME"]) / "absent.json"])
        self.assertEqual(status, 1)
        self.assertEqual(json.loads(output)["diagnostics"], [{"code": "input_read_error"}])

    def test_explicit_input_is_required(self):
        status, output, errors = self.invoke([])
        self.assertEqual(status, 2)
        self.assertEqual(output, "")
        self.assertIn("required", errors)

    def test_isolation_is_active(self):
        self.assertEqual(set(os.environ), {"HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                                          "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
                                          "TMP", "TEMP", "TMPDIR"})
        self.assertEqual(Path.cwd(), Path(os.environ["HOME"]))
        for action in [lambda: socket.socket(),
                       lambda: socket.create_connection(("127.0.0.1", 1)),
                       lambda: socket.getaddrinfo("example.invalid", 80),
                       lambda: urllib.request.urlopen("https://example.invalid")]:
            with self.assertRaisesRegex(AssertionError, "Network access forbidden"):
                action()
