"""Tests for tools/evidence/freshness.py (F-007, issue #271; #816)."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tools.evidence import freshness


def run_main(argv: list[str]) -> tuple[int, str, str]:
    """Run ``freshness.main`` capturing (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = freshness.main(argv)
    return code, out.getvalue(), err.getvalue()


def iso_days_ago(days: int, *, now: datetime | None = None) -> str:
    """An RFC 3339 UTC instant exactly *days* whole days before *now*."""
    reference = now if now is not None else datetime.now(UTC)
    return (reference - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_record(path: Path, fixture_id: str, checked_at: str) -> None:
    path.write_text(
        json.dumps({"verificationVersion": 1, "fixtureId": fixture_id, "checkedAt": checked_at}),
        encoding="utf-8",
    )


def json_keys(obj: object) -> set[str]:
    """Every object key appearing anywhere in a decoded JSON document."""
    keys: set[str] = set()
    stack: list[object] = [obj]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            for key, value in current.items():
                keys.add(str(key))
                stack.append(value)
        elif isinstance(current, list):
            stack.extend(current)
    return keys


class TestVerificationFreshness(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 10, 22, 12, 0, 0, tzinfo=UTC)

    def test_parse_checked_at_valid(self) -> None:
        valid_ts = "2026-10-22T08:00:00Z"
        dt = freshness.parse_checked_at(valid_ts, now=self.now)
        self.assertEqual(dt.year, 2026)
        self.assertEqual(dt.month, 10)
        self.assertEqual(dt.day, 22)
        self.assertEqual(dt.hour, 8)
        self.assertEqual(dt.tzinfo, UTC)

    def test_parse_checked_at_with_fractions(self) -> None:
        valid_ts = "2026-10-22T08:00:00.123456Z"
        dt = freshness.parse_checked_at(valid_ts, now=self.now)
        self.assertEqual(dt.microsecond, 123456)

    def test_parse_checked_at_truncates_fractions_beyond_microseconds(self) -> None:
        """Longer RFC 3339 fractions parse with the validator's truncation policy."""
        cases = {
            "2026-10-22T08:00:00.1Z": 100000,
            "2026-10-22T08:00:00.1234567Z": 123456,
            "2026-10-22T08:00:00.123456789Z": 123456,
            "2026-10-22T08:00:00.999999999999Z": 999999,
        }
        for value, expected_microsecond in cases.items():
            with self.subTest(value=value):
                dt = freshness.parse_checked_at(value, now=self.now)
                self.assertEqual(dt.microsecond, expected_microsecond)
                self.assertEqual(dt.tzinfo, UTC)

    def test_parse_checked_at_rejects_future_high_precision_timestamp(self) -> None:
        future_ts = "2026-10-23T12:00:00.123456789Z"
        with self.assertRaises(freshness.FreshnessFormatError) as ctx:
            freshness.parse_checked_at(future_ts, now=self.now)
        self.assertIn("future timestamp", str(ctx.exception))

    def test_parse_checked_at_rejects_future_timestamp(self) -> None:
        """Negative test: future timestamps report a format error."""
        future_ts = "2026-10-23T12:00:00Z"
        with self.assertRaises(freshness.FreshnessFormatError) as ctx:
            freshness.parse_checked_at(future_ts, now=self.now)
        self.assertIn("future timestamp", str(ctx.exception))

    def test_parse_checked_at_rejects_unparseable_date_strings(self) -> None:
        """Negative test: unparseable date strings report a format error."""
        invalid_cases = (
            "not-a-date",
            "2026-10-22",
            "2026-13-01T00:00:00Z",
            "2026-10-22T25:00:00Z",
            "2026-10-22T00:00:00",  # missing Z
            "2026-10-22T00:00:00+00:00",  # not ending in Z
            12345,
            None,
        )
        for val in invalid_cases:
            with self.subTest(value=val):
                with self.assertRaises(freshness.FreshnessFormatError) as ctx:
                    freshness.parse_checked_at(val, now=self.now)
                self.assertIn("unparseable date string", str(ctx.exception))

    def test_freshness_classification(self) -> None:
        # <30d: fresh
        self.assertEqual(freshness.classify_freshness(0), "fresh")
        self.assertEqual(freshness.classify_freshness(15), "fresh")
        self.assertEqual(freshness.classify_freshness(29), "fresh")

        # 30-90d: aging
        self.assertEqual(freshness.classify_freshness(30), "aging")
        self.assertEqual(freshness.classify_freshness(60), "aging")
        self.assertEqual(freshness.classify_freshness(90), "aging")

        # >90d: stale
        self.assertEqual(freshness.classify_freshness(91), "stale")
        self.assertEqual(freshness.classify_freshness(180), "stale")

    def test_calculate_record_freshness(self) -> None:
        path = Path("fake_record.json")

        # Record from 10 days ago
        data_fresh = {"fixtureId": "fixture-fresh", "checkedAt": "2026-10-12T12:00:00Z"}
        res_fresh = freshness.calculate_record_freshness(path, data_fresh, now=self.now)
        self.assertEqual(res_fresh.age_days, 10)
        self.assertEqual(res_fresh.status, "fresh")

        # Record from 40 days ago
        data_aging = {"fixtureId": "fixture-aging", "checkedAt": "2026-09-12T12:00:00Z"}
        res_aging = freshness.calculate_record_freshness(path, data_aging, now=self.now)
        self.assertEqual(res_aging.age_days, 40)
        self.assertEqual(res_aging.status, "aging")

        # Record from 100 days ago
        data_stale = {"fixtureId": "fixture-stale", "checkedAt": "2026-07-14T12:00:00Z"}
        res_stale = freshness.calculate_record_freshness(path, data_stale, now=self.now)
        self.assertEqual(res_stale.age_days, 100)
        self.assertEqual(res_stale.status, "stale")

    def test_strict_flag_exits_1_on_stale_records(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            stale_record = tmppath / "stale.json"
            stale_record.write_text(
                json.dumps(
                    {
                        "verificationVersion": 1,
                        "fixtureId": "test-stale",
                        "checkedAt": "2025-01-01T00:00:00Z",  # Over 90 days ago
                    }
                ),
                encoding="utf-8",
            )

            # Without --strict: returns 0
            code = freshness.main([str(tmppath)])
            self.assertEqual(code, 0)

            # With --strict: returns 1
            code_strict = freshness.main([str(tmppath), "--strict"])
            self.assertEqual(code_strict, 1)

    def test_strict_flag_exits_0_when_all_records_fresh(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            fresh_record = tmppath / "fresh.json"
            fresh_record.write_text(
                json.dumps(
                    {
                        "verificationVersion": 1,
                        "fixtureId": "test-fresh",
                        "checkedAt": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    }
                ),
                encoding="utf-8",
            )
            code = freshness.main([str(tmppath), "--strict"])
            self.assertEqual(code, 0)

    def test_format_error_handling_in_scan(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            future_record = tmppath / "future.json"
            future_record.write_text(
                json.dumps(
                    {
                        "verificationVersion": 1,
                        "fixtureId": "test-future",
                        "checkedAt": "2099-01-01T00:00:00Z",
                    }
                ),
                encoding="utf-8",
            )
            results, errors = freshness.scan_freshness([tmppath], now=self.now)
            self.assertEqual(len(results), 0)
            self.assertEqual(len(errors), 1)
            self.assertIn("future timestamp", errors[0][1])

            # main exits 1 when errors exist
            exit_code = freshness.main([str(tmppath)])
            self.assertEqual(exit_code, 1)

    def test_additional_coverage_paths(self) -> None:
        # parse_checked_at with now=None
        now_dt = datetime.now(UTC)
        parsed = freshness.parse_checked_at(now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"))
        self.assertIsNotNone(parsed)

        # calculate_record_freshness with now=None
        rec = freshness.calculate_record_freshness(
            Path("rec.json"),
            {"fixtureId": "f1", "checkedAt": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")},
        )
        self.assertEqual(rec.status, "fresh")

        # calculate_record_freshness missing checkedAt
        with self.assertRaises(freshness.FreshnessFormatError):
            freshness.calculate_record_freshness(Path("rec.json"), {"fixtureId": "f1"})

        # format_table with empty results
        self.assertEqual(freshness.format_table([]), "No evidence records evaluated.")

        # find_record_files with direct file path
        with tempfile.TemporaryDirectory() as tmpdir:
            f = Path(tmpdir) / "direct.json"
            f.write_text("{}", encoding="utf-8")
            self.assertEqual(freshness.find_record_files([f]), [f])

            # scan_freshness with invalid JSON
            bad_json = Path(tmpdir) / "bad.json"
            bad_json.write_text("{bad", encoding="utf-8")

            # scan_freshness with verificationVersion but missing checkedAt
            no_checked = Path(tmpdir) / "no_checked.json"
            no_checked.write_text(json.dumps({"verificationVersion": 1}), encoding="utf-8")

            _, errors = freshness.scan_freshness([f, bad_json, no_checked])
            self.assertTrue(any("JSON parse error" in e[1] for e in errors))
            self.assertTrue(any("missing 'checkedAt' field" in e[1] for e in errors))

    def test_default_main_execution(self) -> None:
        # main() with default paths
        code = freshness.main([])
        self.assertEqual(code, 0)


class FormatJsonTests(unittest.TestCase):
    """--format json output: deterministic, machine-readable, scoped (#816)."""

    def make_dir(self) -> Path:
        """A fresh temporary directory removed when the test ends."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def setUp(self) -> None:
        self.tmp = self.make_dir()
        self.now = datetime.now(UTC)
        # One record in each freshness class, all relative to the real clock
        # because main() judges checkedAt against the current UTC instant.
        write_record(self.tmp / "a-fresh.json", "test-fresh", iso_days_ago(0, now=self.now))
        write_record(self.tmp / "b-aging.json", "test-aging", iso_days_ago(40, now=self.now))
        write_record(self.tmp / "c-stale.json", "test-stale", iso_days_ago(100, now=self.now))

    def test_text_is_the_default_and_text_can_be_spelled_out(self) -> None:
        code_default, out_default, err_default = run_main([str(self.tmp)])
        code_text, out_text, err_text = run_main([str(self.tmp), "--format", "text"])
        self.assertEqual(code_default, 0)
        self.assertEqual(code_default, code_text)
        self.assertEqual(out_default, out_text)
        self.assertEqual(err_default, err_text)
        self.assertIn("Summary: Total: 3 | Fresh: 1 | Aging: 1 | Stale: 1 | Errors: 0", out_text)

    def test_json_is_one_document_with_a_trailing_newline_and_no_stderr(self) -> None:
        code, out, err = run_main([str(self.tmp), "--format", "json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertTrue(out.endswith("}\n"))
        self.assertFalse(out.endswith("}\n\n"))
        self.assertIsInstance(json.loads(out), dict)

    def test_json_output_is_byte_identical_between_runs(self) -> None:
        first = run_main([str(self.tmp), "--format", "json"])
        second = run_main([str(self.tmp), "--format", "json"])
        self.assertEqual(first, second)

    def test_json_output_is_the_canonical_sorted_encoding(self) -> None:
        _, out, _ = run_main([str(self.tmp), "--format", "json"])
        self.assertEqual(
            json.dumps(json.loads(out), indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            out,
        )

    def test_json_document_has_only_deterministic_fields(self) -> None:
        _, out, _ = run_main([str(self.tmp), "--format", "json"])
        document = json.loads(out)
        self.assertEqual(set(document), {"errors", "records", "summary"})
        self.assertEqual(set(document["summary"]), {"aging", "errors", "fresh", "stale", "total"})
        for record in document["records"]:
            self.assertEqual(set(record), {"ageDays", "checkedAt", "fixtureId", "path", "status"})

        # No run timestamp, wall-clock or non-reproducible key anywhere in the
        # document: the key set is a whitelist, so a field such as
        # "generatedAt" or "scannedAt" at any depth cannot appear.
        keys = json_keys(document)
        for forbidden in ("generatedat", "timestamp", "scannedat", "now", "date", "runid"):
            self.assertNotIn(forbidden, keys)

    def test_json_records_carry_provenance_and_the_summary_matches_the_table(self) -> None:
        code, out, _ = run_main([str(self.tmp), "--format", "json"])
        self.assertEqual(code, 0)
        document = json.loads(out)
        self.assertEqual(
            document["summary"], {"aging": 1, "errors": 0, "fresh": 1, "stale": 1, "total": 3}
        )

        by_id = {record["fixtureId"]: record for record in document["records"]}
        self.assertEqual(set(by_id), {"test-fresh", "test-aging", "test-stale"})
        # checkedAt is echoed verbatim: provenance is never rewritten.
        self.assertEqual(by_id["test-fresh"]["checkedAt"], iso_days_ago(0, now=self.now))
        self.assertEqual(by_id["test-aging"]["checkedAt"], iso_days_ago(40, now=self.now))
        self.assertEqual(by_id["test-stale"]["checkedAt"], iso_days_ago(100, now=self.now))
        self.assertEqual(by_id["test-fresh"]["status"], "fresh")
        self.assertEqual(by_id["test-aging"]["status"], "aging")
        self.assertEqual(by_id["test-stale"]["status"], "stale")
        self.assertEqual(by_id["test-fresh"]["ageDays"], 0)
        self.assertEqual(by_id["test-aging"]["ageDays"], 40)
        self.assertEqual(by_id["test-stale"]["ageDays"], 100)
        # The scanned path is preserved exactly as it was handed to the tool.
        self.assertEqual(by_id["test-fresh"]["path"], (self.tmp / "a-fresh.json").as_posix())
        # Records are in a stable order (sorted by fixture id).
        self.assertEqual(
            [record["fixtureId"] for record in document["records"]],
            ["test-aging", "test-fresh", "test-stale"],
        )

        # The text summary and the JSON summary cannot disagree.
        _, text_out, _ = run_main([str(self.tmp)])
        self.assertIn("Summary: Total: 3 | Fresh: 1 | Aging: 1 | Stale: 1 | Errors: 0", text_out)

    def test_json_status_boundaries_at_29_30_90_and_91_days(self) -> None:
        boundary_tmp = self.make_dir()
        now = datetime.now(UTC)
        for days in (29, 30, 90, 91):
            write_record(
                boundary_tmp / f"record-{days}.json",
                f"fixture-{days}d",
                iso_days_ago(days, now=now),
            )
        code, out, err = run_main([str(boundary_tmp), "--format", "json"])
        self.assertEqual(code, 0, err)
        statuses = {record["fixtureId"]: record["status"] for record in json.loads(out)["records"]}
        self.assertEqual(
            statuses,
            {
                "fixture-29d": "fresh",
                "fixture-30d": "aging",
                "fixture-90d": "aging",
                "fixture-91d": "stale",
            },
        )

    def test_malformed_record_is_reported_and_does_not_hide_other_entries(self) -> None:
        bad_tmp = self.make_dir()
        write_record(bad_tmp / "good.json", "test-good", iso_days_ago(0))
        (bad_tmp / "corrupt.json").write_text("{bad", encoding="utf-8")
        (bad_tmp / "duplicate.json").write_text(
            '{"fixtureId": "dup", "fixtureId": "dup", "checkedAt": "2026-01-01T00:00:00Z"}',
            encoding="utf-8",
        )
        (bad_tmp / "no-checked.json").write_text(
            json.dumps({"verificationVersion": 1}), encoding="utf-8"
        )

        results, errors = freshness.scan_freshness([bad_tmp])
        self.assertEqual([r.fixture_id for r in results], ["test-good"])
        messages = [message for _, message in errors]
        self.assertEqual(len(errors), 3)
        self.assertTrue(any("JSON parse error" in message for message in messages))
        self.assertTrue(any("duplicate object key" in message for message in messages))
        self.assertIn("missing 'checkedAt' field", messages)

        code, out, err = run_main([str(bad_tmp), "--format", "json"])
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        document = json.loads(out)
        self.assertEqual([r["fixtureId"] for r in document["records"]], ["test-good"])
        self.assertEqual(len(document["errors"]), 3)
        self.assertEqual(document["summary"]["errors"], 3)
        self.assertEqual(document["summary"]["total"], 1)
        self.assertEqual(
            {Path(entry["path"]).name for entry in document["errors"]},
            {"corrupt.json", "duplicate.json", "no-checked.json"},
        )

        # The same input in text format still exits 1 with every file named.
        code_text, _, err_text = run_main([str(bad_tmp)])
        self.assertEqual(code_text, 1)
        for name in ("corrupt.json", "duplicate.json", "no-checked.json"):
            self.assertIn(name, err_text)

    def test_unreadable_bytes_are_a_specific_error_not_a_crash(self) -> None:
        io_tmp = self.make_dir()
        write_record(io_tmp / "good.json", "test-good", iso_days_ago(0))
        (io_tmp / "not-utf8.json").write_bytes(b"\xff\xfe not utf-8")

        results, errors = freshness.scan_freshness([io_tmp])
        self.assertEqual([r.fixture_id for r in results], ["test-good"])
        self.assertEqual(len(errors), 1)
        self.assertIn("cannot read record", errors[0][1])

        code, out, err = run_main([str(io_tmp), "--format", "json"])
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        document = json.loads(out)
        self.assertEqual([r["fixtureId"] for r in document["records"]], ["test-good"])
        self.assertEqual(len(document["errors"]), 1)

    def test_future_checked_at_is_an_error_in_both_formats(self) -> None:
        future_tmp = self.make_dir()
        write_record(future_tmp / "future.json", "test-future", "2099-01-01T00:00:00Z")

        code_json, out_json, err_json = run_main([str(future_tmp), "--format", "json"])
        self.assertEqual(code_json, 1)
        self.assertEqual(err_json, "")
        document = json.loads(out_json)
        self.assertEqual(document["records"], [])
        self.assertEqual(len(document["errors"]), 1)
        self.assertIn("future timestamp", document["errors"][0]["message"])

        code_text, out_text, err_text = run_main([str(future_tmp), "--format", "text"])
        self.assertEqual(code_text, 1)
        self.assertIn("Errors: 1", out_text)
        self.assertIn("future timestamp", err_text)

    def test_strict_exit_codes_are_the_same_in_json_format(self) -> None:
        stale_tmp = self.make_dir()
        write_record(stale_tmp / "stale.json", "test-stale", iso_days_ago(100))
        code, out, err = run_main([str(stale_tmp), "--strict", "--format", "json"])
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        self.assertEqual(json.loads(out)["summary"]["stale"], 1)

        fresh_tmp = self.make_dir()
        write_record(fresh_tmp / "fresh.json", "test-fresh", iso_days_ago(0))
        code, out, err = run_main([str(fresh_tmp), "--strict", "--format", "json"])
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(json.loads(out)["summary"]["stale"], 0)

    def test_json_output_carries_no_absolute_paths_for_relative_arguments(self) -> None:
        with contextlib.chdir(self.tmp):
            code, out, err = run_main([".", "--format", "json"])
        self.assertEqual(code, 0, err)
        self.assertNotIn(self.tmp.name, out)
        for record in json.loads(out)["records"]:
            self.assertFalse(Path(record["path"]).is_absolute(), record["path"])
            self.assertFalse(record["path"].startswith("/"), record["path"])

    def test_unknown_format_is_a_command_line_error(self) -> None:
        with self.assertRaises(SystemExit) as caught, contextlib.redirect_stderr(io.StringIO()):
            freshness.main([str(self.tmp), "--format", "yaml"])
        self.assertEqual(caught.exception.code, 2)

    def test_json_makes_no_live_network_or_protocol_coverage_claim(self) -> None:
        _, out, _ = run_main([str(self.tmp), "--format", "json"])
        document = json.loads(out)
        # The document's key set is a whitelist of scan results only: no key
        # may assert live-network reachability, protocol coverage, or that a
        # fixture was verified against anything.
        keys = json_keys(document)
        claims = {"live", "network", "protocol", "coverage", "verified", "online", "reachable"}
        self.assertEqual(keys & claims, set())
        self.assertEqual(
            {record["status"] for record in document["records"]},
            {"fresh", "aging", "stale"},
        )


if __name__ == "__main__":
    unittest.main()
