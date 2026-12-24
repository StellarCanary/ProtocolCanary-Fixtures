"""Tests for tools/evidence/capture_live.py (issue #368).

Stdlib only, and no network: every test runs against the local mock
endpoint in ``tests/mock_rpc.py``. The mock can fail the way a real
endpoint can -- an HTTP error, an answer that never comes, an answer that
is not JSON -- and can report a protocol other than the one a fixture
targets.

Run with: python3 -m unittest discover tests
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mock_rpc  # noqa: E402
import pack_support as support  # noqa: E402

capture_live = support.load_tool("canary_capture_live", "tools/evidence/capture_live.py")
REPO_ROOT = support.REPO_ROOT
TOOL = REPO_ROOT / "tools" / "evidence" / "capture_live.py"
VALIDATOR = REPO_ROOT / "tools" / "validate" / "validate.py"
PACK = REPO_ROOT / "protocol-28"
PACK29 = REPO_ROOT / "protocol-29"


class CaptureLiveTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.output = Path(scratch.name) / "live"

    def records(self) -> list[Path]:
        directory = self.output / "records"
        return sorted(directory.glob("*.json")) if directory.is_dir() else []

    def read_json(self, path: Path) -> dict:
        return json.loads(path.read_text(encoding="utf-8"))

    # ---------------------------------------------------------- the happy path

    def test_a_successful_capture_writes_the_captures_and_the_records(self) -> None:
        with mock_rpc.MockRpcServer(protocol=28) as server:
            summary = capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        self.assertEqual(summary.failures, [])
        self.assertEqual(
            sorted(path.name for path in (self.output / "captures").glob("*.json")),
            [
                "get-fee-stats.json",
                "get-health.json",
                "get-latest-ledger.json",
                "get-ledgers.p28-rpc-get-ledgers-pagination-xdr-format.json",
                "get-network.json",
                "get-version-info.json",
            ],
        )
        self.assertEqual(
            [path.name for path in self.records()],
            [
                "p28-rpc-fee-stats.live-read-only.json",
                "p28-rpc-get-ledgers-pagination-xdr-format.live-read-only.json",
                "p28-rpc-health.live-read-only.json",
                "p28-rpc-latest-ledger.live-read-only.json",
                "p28-rpc-network.live-read-only.json",
                "p28-rpc-version-info.live-read-only.json",
            ],
        )

    def test_a_capture_holds_the_request_the_answer_the_instant_and_the_host(self) -> None:
        with mock_rpc.MockRpcServer(protocol=28) as server:
            capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        capture = self.read_json(self.output / "captures" / "get-network.json")
        # The same closed envelope the hand-taken corpus uses.
        self.assertEqual(sorted(capture), ["capturedAt", "endpointHost", "request", "response"])
        self.assertEqual(capture["endpointHost"], "127.0.0.1")
        self.assertEqual(capture["request"]["jsonrpc"], "2.0")
        self.assertEqual(capture["request"]["method"], "getNetwork")
        self.assertEqual(capture["response"]["id"], capture["request"]["id"])
        self.assertEqual(capture["response"]["result"]["protocolVersion"], 28)

    def test_a_record_names_the_fixture_the_capture_and_the_verifier(self) -> None:
        with mock_rpc.MockRpcServer(protocol=28) as server:
            capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        record = self.read_json(self.output / "records" / "p28-rpc-network.live-read-only.json")
        self.assertEqual(record["verificationVersion"], 1)
        self.assertEqual(record["fixtureId"], "p28-rpc-network")
        self.assertEqual(
            record["fixtureSha256"],
            hashlib.sha256((PACK / "rpc" / "p28-rpc-network.toml").read_bytes()).hexdigest(),
        )
        self.assertEqual(record["method"], "live-read-only")
        self.assertEqual(record["outcome"], "matched")
        self.assertEqual(
            record["verifier"],
            {
                "name": "protocolcanary-fixtures-capture-live",
                "version": record["verifier"]["version"],
            },
        )
        self.assertTrue(record["verifier"]["version"])

    def test_a_record_copies_the_observed_protocol_from_the_answer(self) -> None:
        with mock_rpc.MockRpcServer(protocol=28) as server:
            capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        record = self.read_json(self.output / "records" / "p28-rpc-network.live-read-only.json")
        self.assertEqual(
            record["network"],
            {
                "name": "local-mock",
                "passphrase": mock_rpc.TESTNET_PASSPHRASE,
                "observedProtocol": 28,
            },
        )
        self.assertEqual(record["endpointHost"], "127.0.0.1")

    def test_the_checked_at_is_the_capture_time_of_the_capture_it_points_at(self) -> None:
        with mock_rpc.MockRpcServer(protocol=28) as server:
            capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        record = self.read_json(self.output / "records" / "p28-rpc-network.live-read-only.json")
        reference = record["evidenceRef"]
        self.assertFalse(reference.startswith("/"))
        self.assertNotIn("..", reference)
        capture = self.read_json(self.output / reference)
        self.assertEqual(record["checkedAt"], capture["capturedAt"])
        self.assertEqual(capture["request"]["method"], "getNetwork")

    def test_the_records_pass_the_validator(self) -> None:
        with mock_rpc.MockRpcServer(protocol=28) as server:
            capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        result = subprocess.run(
            [
                sys.executable,
                str(VALIDATOR),
                str(PACK),
                "--evidence",
                str(self.output / "records"),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=REPO_ROOT,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_a_record_is_checked_against_the_fixture_it_names(self) -> None:
        with mock_rpc.MockRpcServer(protocol=28) as server:
            capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        record = self.read_json(self.output / "records" / "p28-rpc-network.live-read-only.json")
        self.assertEqual(capture_live.validate.validate_evidence(record), [])
        hashes = capture_live.validate.fixture_hashes([PACK])
        report = capture_live.validate.Report()
        capture_live.validate.check_evidence_against_fixtures(
            Path("record.json"), record, hashes, report
        )
        self.assertEqual(report.errors, [])

    def test_only_the_read_only_methods_are_called(self) -> None:
        with mock_rpc.MockRpcServer(protocol=28) as server:
            capture_live.run(
                PACK,
                output_dir=self.output,
                local_endpoint=server.url,
                capture_methods=["getVersionInfo", "getHealth", "getFeeStats"],
            )
            self.assertEqual(
                set(server.requests),
                set(capture_live.READ_ONLY_METHODS) | {"getLedgers"},
            )
        self.assertTrue((self.output / "captures" / "get-version-info.json").is_file())

    def test_the_captures_carry_no_credentials(self) -> None:
        with mock_rpc.MockRpcServer(protocol=28) as server:
            capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        for path in (self.output / "captures").glob("*.json"):
            raw = path.read_text(encoding="utf-8").lower()
            for token in (
                "authorization",
                "bearer",
                "api_key",
                "apikey",
                "secret",
                "password",
                "seed",
                "@",
            ):
                self.assertNotIn(token, raw, f"{path.name} carries {token!r}")

    def test_the_request_carries_a_user_agent_and_no_credential(self) -> None:
        # The public endpoint's edge refuses Python's default agent (HTTP
        # 403), so the tool identifies itself -- and sends nothing else: no
        # token, no cookie, no authorization header.
        with mock_rpc.MockRpcServer(protocol=28) as server:
            capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
            self.assertTrue(server.headers)
            for headers in server.headers:
                self.assertEqual(headers.get("user-agent"), capture_live.USER_AGENT)
                self.assertNotIn("authorization", headers)
                self.assertNotIn("cookie", headers)
                self.assertNotIn("x-api-key", headers)

    # ------------------------------------------------------------- the failures

    def test_an_http_error_produces_no_record_and_no_capture(self) -> None:
        behaviors = {"getLatestLedger": mock_rpc.BEHAVIOR_ERROR}
        with mock_rpc.MockRpcServer(protocol=28, behaviors=behaviors) as server:
            summary = capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        self.assertEqual(len(summary.failures), 1)
        self.assertIn("HTTP 500", summary.failures[0][1])
        self.assertFalse((self.output / "captures" / "get-latest-ledger.json").exists())
        self.assertFalse(
            (self.output / "records" / "p28-rpc-latest-ledger.live-read-only.json").exists()
        )
        # The fixture whose own call worked still has its record.
        self.assertTrue(
            (self.output / "records" / "p28-rpc-network.live-read-only.json").is_file()
        )

    def test_a_timeout_produces_no_record(self) -> None:
        behaviors = {"getLatestLedger": mock_rpc.BEHAVIOR_HANG}
        with mock_rpc.MockRpcServer(protocol=28, behaviors=behaviors, hang_seconds=2.0) as server:
            summary = capture_live.run(
                PACK, output_dir=self.output, local_endpoint=server.url, timeout=0.5
            )
        self.assertEqual(len(summary.failures), 1)
        self.assertIn("did not answer", summary.failures[0][1])
        self.assertFalse(
            (self.output / "records" / "p28-rpc-latest-ledger.live-read-only.json").exists()
        )

    def test_a_malformed_answer_produces_no_record(self) -> None:
        behaviors = {"getLatestLedger": mock_rpc.BEHAVIOR_MALFORMED}
        with mock_rpc.MockRpcServer(protocol=28, behaviors=behaviors) as server:
            summary = capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        self.assertEqual(len(summary.failures), 1)
        self.assertIn("not JSON", summary.failures[0][1])
        self.assertFalse(
            (self.output / "records" / "p28-rpc-latest-ledger.live-read-only.json").exists()
        )

    def test_a_json_rpc_error_produces_no_record(self) -> None:
        behaviors = {"getLatestLedger": mock_rpc.BEHAVIOR_RPC_ERROR}
        with mock_rpc.MockRpcServer(protocol=28, behaviors=behaviors) as server:
            summary = capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        self.assertEqual(len(summary.failures), 1)
        self.assertIn("JSON-RPC error", summary.failures[0][1])

    def test_a_failed_network_call_produces_no_record_at_all(self) -> None:
        behaviors = {"getNetwork": mock_rpc.BEHAVIOR_ERROR}
        with mock_rpc.MockRpcServer(protocol=28, behaviors=behaviors) as server:
            with self.assertRaises(capture_live.CaptureError) as raised:
                capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        self.assertIn("getNetwork", str(raised.exception))
        self.assertEqual(self.records(), [])

    def test_the_cli_fails_when_a_capture_fails(self) -> None:
        behaviors = {"getNetwork": mock_rpc.BEHAVIOR_ERROR}
        with mock_rpc.MockRpcServer(protocol=28, behaviors=behaviors) as server:
            result = subprocess.run(
                [
                    sys.executable,
                    str(TOOL),
                    str(PACK),
                    "--local-endpoint",
                    server.url,
                    "--output-dir",
                    str(self.output),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                cwd=REPO_ROOT,
            )
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAILED", result.stderr)
        self.assertEqual(self.records(), [])

    # ------------------------------------------------------------ the refusals

    def test_a_write_method_is_refused_before_a_request_is_made(self) -> None:
        with mock_rpc.MockRpcServer() as server:
            with self.assertRaises(capture_live.CaptureError) as raised:
                capture_live.capture_method(server.url, "submitTransaction", 1, 2.0)
            self.assertEqual(server.requests, [])
        self.assertIn("read-only", str(raised.exception))

    def test_the_cli_refuses_a_write_method(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                str(TOOL),
                str(PACK),
                "--capture-method",
                "submitTransaction",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=REPO_ROOT,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("read-only", result.stderr)

    def test_an_endpoint_that_is_not_approved_is_refused(self) -> None:
        with self.assertRaises(capture_live.CaptureError) as raised:
            capture_live.resolve_endpoint("mainnet.sorobanrpc.com", None)
        self.assertIn("not approved", str(raised.exception))

    def test_a_local_endpoint_that_is_not_a_loopback_address_is_refused(self) -> None:
        with self.assertRaises(capture_live.CaptureError) as raised:
            capture_live.resolve_endpoint(None, "http://example.com")
        self.assertIn("loopback", str(raised.exception))
        with self.assertRaises(capture_live.CaptureError):
            capture_live.resolve_endpoint(None, "https://127.0.0.1:8099")

    # ------------------------------------------------------------- the dry run

    def test_a_dry_run_writes_nothing(self) -> None:
        with mock_rpc.MockRpcServer(protocol=28) as server:
            summary = capture_live.run(
                PACK, output_dir=self.output, local_endpoint=server.url, dry_run=True
            )
        self.assertFalse(self.output.exists())
        self.assertTrue(summary.documents)
        kinds = {path.name for path, _ in summary.documents}
        self.assertIn("get-network.json", kinds)
        self.assertIn("p28-rpc-network.live-read-only.json", kinds)

    def test_the_cli_dry_run_prints_the_documents_it_would_write(self) -> None:
        with mock_rpc.MockRpcServer(protocol=28) as server:
            result = subprocess.run(
                [
                    sys.executable,
                    str(TOOL),
                    str(PACK),
                    "--local-endpoint",
                    server.url,
                    "--output-dir",
                    str(self.output),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                cwd=REPO_ROOT,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("p28-rpc-network.live-read-only.json", result.stdout)
        self.assertIn('"method": "live-read-only"', result.stdout)
        self.assertFalse(self.output.exists())


class CaptureLiveUnitTests(unittest.TestCase):
    """The tool's own branches, exercised in-process.

    The end-to-end tests above run the tool in a subprocess, which the
    coverage measurement does not see. These call the functions directly,
    so every refusal and every malformed answer is a measured line.
    """

    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.output = Path(scratch.name) / "live"

    def read_json(self, path: Path) -> dict:
        return json.loads(path.read_text(encoding="utf-8"))

    # ------------------------------------------------------- the pure helpers

    def test_json_type_name_names_every_json_type(self) -> None:
        self.assertEqual(capture_live.json_type_name(None), "null")
        self.assertEqual(capture_live.json_type_name(True), "bool")
        self.assertEqual(capture_live.json_type_name(1), "number")
        self.assertEqual(capture_live.json_type_name(1.5), "number")
        self.assertEqual(capture_live.json_type_name("x"), "string")
        self.assertEqual(capture_live.json_type_name([1]), "array")
        self.assertEqual(capture_live.json_type_name({}), "object")
        self.assertEqual(capture_live.json_type_name(object()), "object")

    def test_a_boolean_never_equals_a_number(self) -> None:
        # True == 1 in Python, so a boolean must not satisfy a number
        # assertion -- and the other way round either.
        self.assertFalse(capture_live.values_equal(True, 1))
        self.assertFalse(capture_live.values_equal(1, True))
        self.assertTrue(capture_live.values_equal(True, True))
        self.assertFalse(capture_live.values_equal(True, False))
        self.assertTrue(capture_live.values_equal(1, 1.0))
        self.assertTrue(capture_live.values_equal("a", "a"))
        self.assertFalse(capture_live.values_equal("a", "b"))
        self.assertTrue(capture_live.values_equal([1, [2]], [1, [2]]))
        self.assertFalse(capture_live.values_equal([1], [1, 2]))
        self.assertTrue(capture_live.values_equal({"a": 1}, {"a": 1}))
        self.assertFalse(capture_live.values_equal({"a": 1}, {"a": 1, "b": 2}))
        self.assertFalse(capture_live.values_equal({"a": 1}, {"b": 1}))
        # Two values of different types are never equal.
        self.assertFalse(capture_live.values_equal(1, "1"))
        self.assertFalse(capture_live.values_equal([1], {"0": 1}))

    def test_every_assertion_kind_is_evaluated(self) -> None:
        result = {
            "name": "x",
            "count": 3,
            "ratio": 3.5,
            "flag": True,
            "items": [1, 2],
        }
        # field-exists
        self.assertEqual(
            capture_live.evaluate_asserts([{"kind": "field-exists", "field": "name"}], result),
            [],
        )
        self.assertIn(
            "no 'missing' field",
            capture_live.evaluate_asserts([{"kind": "field-exists", "field": "missing"}], result)[
                0
            ],
        )
        # field-absent
        self.assertEqual(
            capture_live.evaluate_asserts([{"kind": "field-absent", "field": "missing"}], result),
            [],
        )
        self.assertIn(
            "has a 'name' field",
            capture_live.evaluate_asserts([{"kind": "field-absent", "field": "name"}], result)[0],
        )
        # field-type
        self.assertEqual(
            capture_live.evaluate_asserts(
                [{"kind": "field-type", "field": "count", "expected_type": "number"}],
                result,
            ),
            [],
        )
        self.assertEqual(
            capture_live.evaluate_asserts(
                [{"kind": "field-type", "field": "count", "expected_type": "integer"}],
                result,
            ),
            [],
        )
        self.assertIn(
            "expected 'integer'",
            capture_live.evaluate_asserts(
                [{"kind": "field-type", "field": "ratio", "expected_type": "integer"}],
                result,
            )[0],
        )
        self.assertIn(
            "expected 'string'",
            capture_live.evaluate_asserts(
                [{"kind": "field-type", "field": "count", "expected_type": "string"}],
                result,
            )[0],
        )
        self.assertIn(
            "no 'missing' field",
            capture_live.evaluate_asserts(
                [{"kind": "field-type", "field": "missing", "expected_type": "number"}],
                result,
            )[0],
        )
        # field-equals
        self.assertEqual(
            capture_live.evaluate_asserts(
                [{"kind": "field-equals", "field": "name", "value": "x"}], result
            ),
            [],
        )
        self.assertIn(
            "expected",
            capture_live.evaluate_asserts(
                [{"kind": "field-equals", "field": "name", "value": "y"}], result
            )[0],
        )
        self.assertIn(
            "no 'missing' field",
            capture_live.evaluate_asserts(
                [{"kind": "field-equals", "field": "missing", "value": "y"}], result
            )[0],
        )
        # field-one-of
        self.assertEqual(
            capture_live.evaluate_asserts(
                [{"kind": "field-one-of", "field": "name", "values": ["y", "x"]}],
                result,
            ),
            [],
        )
        self.assertIn(
            "expected one of",
            capture_live.evaluate_asserts(
                [{"kind": "field-one-of", "field": "name", "values": ["y", "z"]}],
                result,
            )[0],
        )
        self.assertIn(
            "no 'missing' field",
            capture_live.evaluate_asserts(
                [{"kind": "field-one-of", "field": "missing", "values": ["x"]}],
                result,
            )[0],
        )
        # field-number-range
        self.assertEqual(
            capture_live.evaluate_asserts(
                [{"kind": "field-number-range", "field": "count", "min": 1, "max": 5}],
                result,
            ),
            [],
        )
        self.assertIn(
            "below the minimum",
            capture_live.evaluate_asserts(
                [{"kind": "field-number-range", "field": "count", "min": 5}], result
            )[0],
        )
        self.assertIn(
            "above the maximum",
            capture_live.evaluate_asserts(
                [{"kind": "field-number-range", "field": "count", "max": 1}], result
            )[0],
        )
        self.assertIn(
            "not a number",
            capture_live.evaluate_asserts(
                [{"kind": "field-number-range", "field": "name", "min": 1}], result
            )[0],
        )
        self.assertIn(
            "no 'missing' field",
            capture_live.evaluate_asserts(
                [{"kind": "field-number-range", "field": "missing", "min": 1}], result
            )[0],
        )
        # An unknown kind is reported, never ignored.
        self.assertIn(
            "unknown kind",
            capture_live.evaluate_asserts([{"kind": "field-magic", "field": "name"}], result)[0],
        )

    def test_an_assertion_that_is_not_a_table_is_reported(self) -> None:
        problems = capture_live.evaluate_asserts(["not a table"], {})
        self.assertIn("is not a table", problems[0])

    def test_asserts_that_are_not_a_list_are_reported(self) -> None:
        problems = capture_live.evaluate_asserts({"kind": "field-exists"}, {})
        self.assertIn("no [[assert]] table", problems[0])

    def test_an_answer_that_is_not_an_object_is_reported(self) -> None:
        problems = capture_live.evaluate_asserts(
            [{"kind": "field-exists", "field": "name"}], [1, 2, 3]
        )
        self.assertIn("not an object", problems[0])

    def test_a_protocol29_get_version_info_fixture_maps_to_the_read_only_rpc(self) -> None:
        fixtures = capture_live.load_rpc_fixtures(PACK29)
        self.assertEqual(len(fixtures), 1)
        self.assertEqual(fixtures[0]["id"], "p29-rpc-version-info-protocol-29")
        self.assertEqual(fixtures[0]["method"], "get-version-info")
        self.assertEqual(fixtures[0]["live_method"], "getVersionInfo")
        self.assertIn(fixtures[0]["live_method"], capture_live.READ_ONLY_METHODS)

    def test_a_protocol29_live_capture_writes_a_linked_record(self) -> None:
        with mock_rpc.MockRpcServer(protocol=29) as server:
            summary = capture_live.run(
                PACK29,
                output_dir=self.output,
                local_endpoint=server.url,
                capture_methods=["getLatestLedger"],
            )

        self.assertEqual(summary.failures, [])
        self.assertEqual(
            sorted(path.name for path in (self.output / "captures").glob("*.json")),
            ["get-latest-ledger.json", "get-network.json", "get-version-info.json"],
        )
        record_path = (
            self.output / "records" / "p29-rpc-version-info-protocol-29.live-read-only.json"
        )
        record = self.read_json(record_path)
        version_capture = self.read_json(self.output / "captures" / "get-version-info.json")
        self.assertEqual(record["method"], "live-read-only")
        self.assertEqual(record["outcome"], "matched")
        self.assertEqual(
            record["fixtureSha256"],
            hashlib.sha256(
                (PACK29 / "rpc" / "p29-rpc-version-info-protocol-29.toml").read_bytes()
            ).hexdigest(),
        )
        self.assertEqual(record["checkedAt"], version_capture["capturedAt"])
        self.assertEqual(record["evidenceRef"], "captures/get-version-info.json")
        self.assertEqual(record["endpointHost"], "127.0.0.1")
        self.assertEqual(
            record["network"],
            {
                "name": "local-mock",
                "passphrase": mock_rpc.TESTNET_PASSPHRASE,
                "observedProtocol": 29,
            },
        )
        self.assertEqual(version_capture["request"]["method"], "getVersionInfo")
        self.assertEqual(version_capture["response"]["result"]["protocolVersion"], 29)

    def test_an_approved_endpoint_with_another_passphrase_keeps_captures_without_a_record(
        self,
    ) -> None:
        answers = {
            "getNetwork": {
                "passphrase": capture_live.FUTURENET_PASSPHRASE,
                "protocolVersion": 29,
            },
            "getVersionInfo": {"protocolVersion": 29},
        }
        with mock.patch.object(
            capture_live,
            "capture_method",
            side_effect=lambda _url, method, *_args: answers[method],
        ):
            summary = capture_live.run(
                PACK29,
                output_dir=self.output,
                endpoint="soroban-testnet.stellar.org",
            )
        self.assertFalse(summary.ok)
        self.assertEqual(summary.records, [])
        self.assertIn("does not identify testnet", summary.failures[0][1])
        captured_network = self.read_json(self.output / "captures" / "get-network.json")
        self.assertEqual(
            captured_network["response"]["result"]["passphrase"],
            capture_live.FUTURENET_PASSPHRASE,
        )
        self.assertFalse((self.output / "records").exists())

    # ---------------------------------------------------- the endpoint rules

    def test_the_default_endpoint_remains_testnet(self) -> None:
        endpoint = capture_live.resolve_endpoint(None, None)
        parser = capture_live.build_parser()
        endpoint_help = next(
            action.help for action in parser._actions if action.dest == "endpoint"
        )
        self.assertIn("soroban-testnet.stellar.org", endpoint_help)
        self.assertEqual(endpoint.host, "soroban-testnet.stellar.org")
        self.assertEqual(endpoint.network, "testnet")
        self.assertEqual(endpoint.expected_passphrase, capture_live.TESTNET_PASSPHRASE)
        self.assertTrue(endpoint.url.startswith("https://"))

    def test_both_published_test_network_endpoints_can_be_named(self) -> None:
        expected = {
            "soroban-testnet.stellar.org": "testnet",
            "rpc-futurenet.stellar.org": "futurenet",
        }
        self.assertEqual(capture_live.APPROVED_ENDPOINTS, expected)
        for host, network in expected.items():
            with self.subTest(host=host):
                endpoint = capture_live.resolve_endpoint(host, None)
                self.assertEqual(endpoint.host, host)
                self.assertEqual(endpoint.network, network)
                self.assertEqual(
                    endpoint.expected_passphrase,
                    capture_live.EXPECTED_PASSPHRASES[network],
                )
                self.assertEqual(endpoint.url, f"https://{host}")

    def test_a_local_endpoint_must_be_http_on_the_loopback(self) -> None:
        endpoint = capture_live.resolve_endpoint(None, "http://127.0.0.1:8099")
        self.assertEqual(endpoint.host, "127.0.0.1")
        self.assertEqual(endpoint.network, "local-mock")
        self.assertIsNone(endpoint.expected_passphrase)
        # The IPv6 loopback is a loopback address too.
        self.assertEqual(capture_live.resolve_endpoint(None, "http://[::1]:8099").host, "::1")
        # A routable address is not.
        with self.assertRaises(capture_live.CaptureError):
            capture_live.resolve_endpoint(None, "http://[2001:db8::1]:8099")
        with self.assertRaises(capture_live.CaptureError):
            capture_live.resolve_endpoint(None, "not a url")

    def test_the_version_of_the_verifier_is_the_commit_or_unknown(self) -> None:
        revision = capture_live.git_revision(REPO_ROOT)
        self.assertTrue(revision == "unknown" or len(revision) == 40)
        # A directory that is not a checkout cannot answer, and says so
        # rather than guessing a revision.
        with tempfile.TemporaryDirectory() as scratch:
            self.assertEqual(capture_live.git_revision(Path(scratch)), "unknown")

    def test_a_checkout_without_git_says_the_version_is_unknown(self) -> None:
        with mock.patch.object(capture_live.subprocess, "run", side_effect=OSError("no git here")):
            self.assertEqual(capture_live.git_revision(REPO_ROOT), "unknown")
        with mock.patch.object(
            capture_live.subprocess,
            "run",
            side_effect=capture_live.subprocess.TimeoutExpired("git", 1),
        ):
            self.assertEqual(capture_live.git_revision(REPO_ROOT), "unknown")
        with mock.patch.object(
            capture_live.subprocess,
            "run",
            return_value=subprocess.CompletedProcess([], 0, stdout="not-a-revision\n", stderr=""),
        ):
            self.assertEqual(capture_live.git_revision(REPO_ROOT), "unknown")

    def test_a_clean_checkout_records_the_commit(self) -> None:
        revision = "0123456789abcdef0123456789abcdef01234567"

        def fake_run(args, **_kwargs):
            stdout = "" if "status" in args else revision + "\n"
            return subprocess.CompletedProcess(args, 0, stdout=stdout, stderr="")

        with mock.patch.object(capture_live.subprocess, "run", side_effect=fake_run):
            self.assertEqual(capture_live.git_revision(REPO_ROOT), revision)

    def test_a_dirty_checkout_records_an_unknown_revision(self) -> None:
        """Uncommitted changes must not be attributed to the clean commit (#571)."""
        revision = "0123456789abcdef0123456789abcdef01234567"
        for status in (" M tools/evidence/capture_live.py\n", "?? scratch.txt\n"):
            with self.subTest(status=status):

                def fake_run(args, _status=status, **_kwargs):
                    stdout = _status if "status" in args else revision + "\n"
                    return subprocess.CompletedProcess(args, 0, stdout=stdout, stderr="")

                with mock.patch.object(capture_live.subprocess, "run", side_effect=fake_run):
                    self.assertEqual(capture_live.git_revision(REPO_ROOT), "unknown")

    def test_a_failing_status_check_records_an_unknown_revision(self) -> None:
        revision = "0123456789abcdef0123456789abcdef01234567"
        with mock.patch.object(capture_live.subprocess, "run") as run:
            run.side_effect = [
                subprocess.CompletedProcess([], 0, stdout=revision, stderr=""),
                subprocess.CompletedProcess([], 128, stdout="", stderr="fatal"),
            ]
            self.assertEqual(capture_live.git_revision(REPO_ROOT), "unknown")
        self.assertIn("status", run.call_args_list[-1].args[0])

    def test_a_summary_knows_whether_it_failed(self) -> None:
        endpoint = capture_live.Endpoint(
            url="http://127.0.0.1:1",
            host="127.0.0.1",
            network="local-mock",
            expected_passphrase=None,
        )
        summary = capture_live.Summary(endpoint=endpoint)
        self.assertTrue(summary.ok)
        summary.failures.append(("getNetwork", "it failed"))
        self.assertFalse(summary.ok)

    def test_the_instant_is_an_rfc_3339_utc_instant(self) -> None:
        instant = capture_live.utc_now()
        self.assertRegex(instant, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    # -------------------------------------------------- the transport errors

    def test_an_unreachable_endpoint_is_reported(self) -> None:
        with self.assertRaises(capture_live.CaptureError) as raised:
            capture_live.capture_method("http://127.0.0.1:1", "getNetwork", 1, 2.0)
        # An unused loopback port may refuse immediately or time out,
        # depending on the host networking stack (notably Windows CI).
        self.assertTrue(
            "could not be reached" in str(raised.exception)
            or "the request failed" in str(raised.exception)
            or "did not answer within" in str(raised.exception),
            str(raised.exception),
        )

    def test_a_transport_error_is_reported(self) -> None:
        with mock.patch.object(
            capture_live.urllib.request, "urlopen", side_effect=OSError("broken pipe")
        ):
            with self.assertRaises(capture_live.CaptureError) as raised:
                capture_live.capture_method("http://127.0.0.1:8099", "getNetwork", 1, 2.0)
        self.assertIn("the request failed", str(raised.exception))

    def test_a_url_error_with_a_timeout_is_reported_as_a_timeout(self) -> None:
        error = urllib.error.URLError(TimeoutError("timed out"))
        with mock.patch.object(capture_live.urllib.request, "urlopen", side_effect=error):
            with self.assertRaises(capture_live.CaptureError) as raised:
                capture_live.capture_method("http://127.0.0.1:8099", "getNetwork", 1, 2.0)
        self.assertIn("did not answer", str(raised.exception))

    def test_an_answer_that_is_not_a_json_rpc_object_is_refused(self) -> None:
        behaviors = {"getLatestLedger": mock_rpc.BEHAVIOR_NOT_OBJECT}
        with mock_rpc.MockRpcServer(protocol=28, behaviors=behaviors) as server:
            with self.assertRaises(capture_live.CaptureError) as raised:
                capture_live.capture_method(server.url, "getLatestLedger", 1, 2.0)
        self.assertIn("not a JSON-RPC object", str(raised.exception))

    def test_an_answer_without_a_result_is_refused(self) -> None:
        behaviors = {"getLatestLedger": mock_rpc.BEHAVIOR_NO_RESULT}
        with mock_rpc.MockRpcServer(protocol=28, behaviors=behaviors) as server:
            with self.assertRaises(capture_live.CaptureError) as raised:
                capture_live.capture_method(server.url, "getLatestLedger", 1, 2.0)
        self.assertIn("carried no result", str(raised.exception))

    def test_an_answer_with_another_request_id_is_refused(self) -> None:
        behaviors = {"getLatestLedger": mock_rpc.BEHAVIOR_WRONG_ID}
        with mock_rpc.MockRpcServer(protocol=28, behaviors=behaviors) as server:
            with self.assertRaises(capture_live.CaptureError) as raised:
                capture_live.capture_method(server.url, "getLatestLedger", 1, 2.0)
        self.assertIn("does not match", str(raised.exception))

    def test_an_answer_over_the_size_limit_is_refused(self) -> None:
        with mock_rpc.MockRpcServer(protocol=28) as server:
            with mock.patch.object(capture_live, "MAX_RESPONSE_BYTES", 8):
                with self.assertRaises(capture_live.CaptureError) as raised:
                    capture_live.capture_method(server.url, "getNetwork", 1, 2.0)
        self.assertIn("larger than", str(raised.exception))

    # ------------------------------------------------------ the pack handling

    def test_a_pack_that_is_not_a_directory_is_refused(self) -> None:
        with self.assertRaises(capture_live.CaptureError) as raised:
            capture_live.load_rpc_fixtures(Path("/nonexistent/pack"))
        self.assertIn("pack not found", str(raised.exception))

    def test_a_pack_without_an_rpc_fixture_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            pack = Path(scratch) / "pack"
            pack.mkdir()
            (pack / "p28-xdr-a.toml").write_text(
                'id = "p28-xdr-a"\nprotocol = 28\nsurface = "xdr"\n', encoding="utf-8"
            )
            with self.assertRaises(capture_live.CaptureError) as raised:
                capture_live.load_rpc_fixtures(pack)
        self.assertIn("no RPC fixture", str(raised.exception))

    def test_a_fixture_that_cannot_be_loaded_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            pack = Path(scratch) / "pack"
            pack.mkdir()
            (pack / "broken.toml").write_text("not valid [[[ toml", encoding="utf-8")
            with self.assertRaises(capture_live.CaptureError) as raised:
                capture_live.load_rpc_fixtures(pack)
        self.assertIn("could not be loaded", str(raised.exception))

    def test_a_fixture_without_a_usable_id_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            pack = Path(scratch) / "pack"
            pack.mkdir()
            (pack / "no-id.toml").write_text(
                'protocol = 28\nsurface = "rpc"\nmethod = "get-network"\n', encoding="utf-8"
            )
            with self.assertRaises(capture_live.CaptureError) as raised:
                capture_live.load_rpc_fixtures(pack)
        self.assertIn("no usable id", str(raised.exception))

    def test_a_fixture_whose_method_has_no_live_counterpart_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            pack = Path(scratch) / "pack"
            pack.mkdir()
            (pack / "other.toml").write_text(
                'id = "p28-rpc-other"\nprotocol = 28\nsurface = "rpc"\n'
                'method = "get-something-else"\n',
                encoding="utf-8",
            )
            with self.assertRaises(capture_live.CaptureError) as raised:
                capture_live.load_rpc_fixtures(pack)
        self.assertIn("no read-only live counterpart", str(raised.exception))

    def test_a_fixture_that_is_not_rpc_is_not_verified_live(self) -> None:
        fixtures = capture_live.load_rpc_fixtures(PACK)
        self.assertEqual(
            sorted(fixture["id"] for fixture in fixtures),
            [
                "p28-rpc-fee-stats",
                "p28-rpc-get-ledgers-pagination-xdr-format",
                "p28-rpc-health",
                "p28-rpc-latest-ledger",
                "p28-rpc-network",
                "p28-rpc-version-info",
            ],
        )
        for fixture in fixtures:
            self.assertIn(
                fixture["live_method"],
                set(capture_live.READ_ONLY_METHODS) | set(capture_live.PAGED_METHODS),
            )
            self.assertRegex(fixture["sha256"], r"^[0-9a-f]{64}$")

    # -------------------------------------------------------- the run failures

    def test_a_get_network_answer_that_is_not_an_object_writes_no_record(self) -> None:
        behaviors = {"getNetwork": mock_rpc.BEHAVIOR_RESULT_NOT_OBJECT}
        with mock_rpc.MockRpcServer(protocol=28, behaviors=behaviors) as server:
            with self.assertRaises(capture_live.CaptureError) as raised:
                capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        self.assertIn("not an object", str(raised.exception))
        self.assertTrue((self.output / "captures" / "get-network.json").is_file())
        self.assertFalse((self.output / "records").exists())

    def test_a_get_network_answer_without_a_passphrase_writes_no_record(self) -> None:
        behaviors = {"getNetwork": mock_rpc.BEHAVIOR_NO_PASSPHRASE}
        with mock_rpc.MockRpcServer(protocol=28, behaviors=behaviors) as server:
            with self.assertRaises(capture_live.CaptureError) as raised:
                capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        self.assertIn("no passphrase", str(raised.exception))
        self.assertTrue((self.output / "captures" / "get-network.json").is_file())
        self.assertFalse((self.output / "records").exists())

    def test_a_get_network_answer_without_a_protocol_writes_no_record(self) -> None:
        behaviors = {"getNetwork": mock_rpc.BEHAVIOR_NO_PROTOCOL}
        with mock_rpc.MockRpcServer(protocol=28, behaviors=behaviors) as server:
            with self.assertRaises(capture_live.CaptureError) as raised:
                capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        self.assertIn("no protocolVersion", str(raised.exception))
        self.assertTrue((self.output / "captures" / "get-network.json").is_file())
        self.assertFalse((self.output / "records").exists())

    def test_a_fixture_that_targets_another_protocol_is_mismatched(self) -> None:
        # The endpoint has moved past protocol 28, so the fixtures that
        # target 28 are honestly reported as mismatched.
        with mock_rpc.MockRpcServer(protocol=29) as server:
            summary = capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        self.assertEqual(summary.failures, [])
        for _fixture_id, outcome, problems in summary.outcomes:
            self.assertEqual(outcome, "mismatched")
            self.assertTrue(any("protocol 29" in problem for problem in problems))
        record = self.read_json(self.output / "records" / "p28-rpc-network.live-read-only.json")
        self.assertEqual(record["outcome"], "mismatched")
        self.assertEqual(record["network"]["observedProtocol"], 29)

    def test_a_record_the_validator_refuses_is_not_written(self) -> None:
        with mock_rpc.MockRpcServer(protocol=28) as server:
            with mock.patch.object(
                capture_live.validate, "validate_evidence", return_value=["not a real record"]
            ):
                with self.assertRaises(capture_live.CaptureError) as raised:
                    capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)
        self.assertIn("does not satisfy the CF-04 rules", str(raised.exception))
        self.assertFalse(self.output.exists())

    def test_an_extra_method_that_is_not_read_only_is_refused(self) -> None:
        with mock_rpc.MockRpcServer(protocol=28) as server:
            with self.assertRaises(capture_live.CaptureError) as raised:
                capture_live.run(
                    PACK,
                    output_dir=self.output,
                    local_endpoint=server.url,
                    capture_methods=["submitTransaction"],
                )
            self.assertEqual(server.requests, [])
        self.assertIn("read-only", str(raised.exception))

    def test_a_capture_that_cannot_be_written_is_reported(self) -> None:
        with mock.patch.object(
            capture_live, "write_bytes_atomic", side_effect=OSError("write failed")
        ):
            with self.assertRaises(capture_live.CaptureError) as raised:
                capture_live.write_documents([(Path("capture.json"), {"a": 1})])
        self.assertIn("could not write", str(raised.exception))

    def test_an_evidence_reference_outside_the_repository_is_absolute(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            outside = Path(scratch) / "capture.json"
            reference = capture_live.evidence_reference(outside, Path(scratch) / "live")
        self.assertTrue(Path(reference).is_absolute(), reference)
        self.assertNotIn("..", reference)

    # ------------------------------------------------------------- the command

    def test_the_command_reports_a_failure_on_stderr_and_returns_one(self) -> None:
        behaviors = {"getLatestLedger": mock_rpc.BEHAVIOR_ERROR}
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock_rpc.MockRpcServer(protocol=28, behaviors=behaviors) as server:
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = capture_live.main(
                    [
                        str(PACK),
                        "--local-endpoint",
                        server.url,
                        "--output-dir",
                        str(self.output),
                    ]
                )
        self.assertEqual(code, 1)
        self.assertIn("FAILED", stderr.getvalue())
        self.assertIn("Captures: 5", stdout.getvalue())

    def test_require_matched_fails_when_zero_fixture_checks_executed(self) -> None:
        endpoint = capture_live.Endpoint(
            url="http://127.0.0.1:8099",
            host="127.0.0.1",
            network="local-mock",
            expected_passphrase=None,
        )
        summary = capture_live.Summary(endpoint=endpoint, fixture_count=1)
        summary.failures.append(("getNetwork", "endpoint identity was not verified"))
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.object(capture_live, "run", return_value=summary):
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = capture_live.main(
                    [str(PACK29), "--output-dir", str(self.output), "--require-matched"]
                )
        self.assertEqual(code, 1)
        self.assertIn("Checks: executed=0 passed=0 failed=0 skipped=1", stdout.getvalue())
        self.assertIn("--require-matched", stderr.getvalue())

    def test_require_matched_fails_when_a_fixture_check_mismatches(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock_rpc.MockRpcServer(protocol=29) as server:
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = capture_live.main(
                    [
                        str(PACK),
                        "--local-endpoint",
                        server.url,
                        "--output-dir",
                        str(self.output),
                        "--require-matched",
                    ]
                )
        self.assertEqual(code, 1)
        self.assertIn("Checks: executed=6 passed=0 failed=6 skipped=0", stdout.getvalue())
        self.assertIn("--require-matched", stderr.getvalue())

    def test_the_command_prints_the_reasons_a_fixture_did_not_match(self) -> None:
        # The endpoint has moved past protocol 28, so the fixtures that
        # target 28 are reported as mismatched, with the reasons.
        stdout = io.StringIO()
        with mock_rpc.MockRpcServer(protocol=29) as server:
            with contextlib.redirect_stdout(stdout):
                code = capture_live.main(
                    [
                        str(PACK),
                        "--local-endpoint",
                        server.url,
                        "--output-dir",
                        str(self.output),
                    ]
                )
        self.assertEqual(code, 0)
        self.assertIn("p28-rpc-network: mismatched", stdout.getvalue())
        self.assertIn("the endpoint reports protocol 29", stdout.getvalue())

    def test_the_command_reports_a_capture_error_on_stderr_and_returns_one(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = capture_live.main(
                [str(PACK), "--endpoint", "example.invalid", "--output-dir", str(self.output)]
            )
        self.assertEqual(code, 1)
        self.assertIn("not approved", stderr.getvalue())
        self.assertIn("no record was written", stderr.getvalue())

    def test_the_command_succeeds_and_prints_what_it_did(self) -> None:
        stdout = io.StringIO()
        with mock_rpc.MockRpcServer(protocol=28) as server:
            with contextlib.redirect_stdout(stdout):
                code = capture_live.main(
                    [
                        str(PACK),
                        "--local-endpoint",
                        server.url,
                        "--output-dir",
                        str(self.output),
                        "--verifier-version",
                        "test-version",
                    ]
                )
        self.assertEqual(code, 0)
        self.assertIn("OK: the captures and the records are written", stdout.getvalue())
        record = self.read_json(self.output / "records" / "p28-rpc-network.live-read-only.json")
        self.assertEqual(record["verifier"]["version"], "test-version")

    def test_the_command_prints_the_documents_of_a_dry_run(self) -> None:
        stdout = io.StringIO()
        with mock_rpc.MockRpcServer(protocol=28) as server:
            with contextlib.redirect_stdout(stdout):
                code = capture_live.main(
                    [
                        str(PACK),
                        "--local-endpoint",
                        server.url,
                        "--output-dir",
                        str(self.output),
                        "--dry-run",
                    ]
                )
        self.assertEqual(code, 0)
        self.assertIn("Dry run: nothing was written", stdout.getvalue())
        self.assertIn("p28-rpc-network.live-read-only.json", stdout.getvalue())
        self.assertFalse(self.output.exists())

    def test_the_command_rejects_an_unknown_option(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            with contextlib.redirect_stderr(io.StringIO()):
                capture_live.main([str(PACK), "--not-an-option"])
        self.assertEqual(raised.exception.code, 2)

    def test_the_command_reports_a_usage_error(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            with contextlib.redirect_stderr(io.StringIO()):
                capture_live.main(["--help"])
        self.assertEqual(raised.exception.code, 0)


class NumberRangeBoundaryTests(unittest.TestCase):
    """field-number-range at and around its limits (issue #453, F-134)."""

    RANGE = [{"kind": "field-number-range", "field": "n", "min": 5, "max": 10}]

    def problems(self, answer: dict) -> list[str]:
        return capture_live.evaluate_asserts(self.RANGE, answer)

    def test_values_at_and_inside_the_limits_pass(self) -> None:
        for value in (5, 7, 10, 5.0, 10.0):
            with self.subTest(value=value):
                self.assertEqual(self.problems({"n": value}), [])

    def test_a_value_just_below_the_minimum_is_reported(self) -> None:
        problems = self.problems({"n": 4})
        self.assertEqual(len(problems), 1)
        self.assertIn("below the minimum 5", problems[0])

    def test_a_value_just_above_the_maximum_is_reported(self) -> None:
        problems = self.problems({"n": 11})
        self.assertEqual(len(problems), 1)
        self.assertIn("above the maximum 10", problems[0])

    def test_a_boolean_is_not_a_number(self) -> None:
        for value in (True, False):
            with self.subTest(value=value):
                problems = self.problems({"n": value})
                self.assertEqual(len(problems), 1)
                self.assertIn("bool, not a number", problems[0])

    def test_a_string_is_not_a_number(self) -> None:
        problems = self.problems({"n": "7"})
        self.assertEqual(len(problems), 1)
        self.assertIn("string, not a number", problems[0])

    def test_a_missing_field_is_reported(self) -> None:
        problems = self.problems({"other": 7})
        self.assertEqual(len(problems), 1)
        self.assertIn("has no 'n' field", problems[0])

    def test_a_missing_bound_leaves_that_side_open(self) -> None:
        only_min = [{"kind": "field-number-range", "field": "n", "min": 5}]
        only_max = [{"kind": "field-number-range", "field": "n", "max": 10}]
        self.assertEqual(capture_live.evaluate_asserts(only_min, {"n": 10**9}), [])
        self.assertEqual(capture_live.evaluate_asserts(only_max, {"n": -(10**9)}), [])


class ValuesEqualTypeMixTests(unittest.TestCase):
    """values_equal answers False, and never raises, for values of different types."""

    def test_a_list_is_not_equal_to_anything_that_is_not_a_list(self) -> None:
        for other in ("abc", 1, None, {"a": 1}, True):
            with self.subTest(other=other):
                self.assertIs(capture_live.values_equal([1], other), False)
                self.assertIs(capture_live.values_equal(other, [1]), False)

    def test_a_dict_is_not_equal_to_a_list_or_a_string(self) -> None:
        for other in ([("a", 1)], "a", 1, None):
            with self.subTest(other=other):
                self.assertIs(capture_live.values_equal({"a": 1}, other), False)
                self.assertIs(capture_live.values_equal(other, {"a": 1}), False)

    def test_a_string_is_not_equal_to_a_number(self) -> None:
        self.assertIs(capture_live.values_equal("1", 1), False)
        self.assertIs(capture_live.values_equal(1, "1"), False)
        self.assertIs(capture_live.values_equal("1.5", 1.5), False)

    def test_equal_values_of_the_same_type_still_match(self) -> None:
        self.assertIs(capture_live.values_equal([1, "a"], [1, "a"]), True)
        self.assertIs(capture_live.values_equal({"a": [1]}, {"a": [1]}), True)
        self.assertIs(capture_live.values_equal(1, 1.0), True)


class _NetworkAnswerServer(mock_rpc.MockRpcServer):
    """A mock endpoint whose getNetwork answer is chosen by the test."""

    def __init__(self, network: dict) -> None:
        super().__init__(protocol=28)
        self._network = network

    def result(self, method: str) -> dict:
        if method == "getNetwork":
            return dict(self._network)
        return super().result(method)


class NetworkFactsTests(unittest.TestCase):
    """The passphrase and protocol that become evidence are checked (issue #453)."""

    GOOD = {"passphrase": mock_rpc.TESTNET_PASSPHRASE, "protocolVersion": 28}
    NOT_RECORDED = "so no record was written"

    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.output = Path(scratch.name) / "live"

    def attempt(self, network: dict) -> None:
        with _NetworkAnswerServer(network) as server:
            capture_live.run(PACK, output_dir=self.output, local_endpoint=server.url)

    def assert_refused(self, network: dict, fragment: str) -> None:
        with self.assertRaises(capture_live.CaptureError) as raised:
            self.attempt(network)
        self.assertIn(self.NOT_RECORDED, str(raised.exception))
        self.assertIn(fragment, str(raised.exception))
        self.assertTrue(
            (self.output / "captures" / "get-network.json").is_file(),
            "the exact successful RPC response is preserved even when it cannot support a record",
        )
        self.assertFalse((self.output / "records").exists())

    def test_a_good_answer_is_recorded(self) -> None:
        self.attempt(self.GOOD)
        self.assertTrue((self.output / "records").is_dir())

    def test_an_unusable_passphrase_is_refused(self) -> None:
        cases = {
            "empty": {**self.GOOD, "passphrase": ""},
            "missing": {"protocolVersion": 28},
            "a number": {**self.GOOD, "passphrase": 7},
            "null": {**self.GOOD, "passphrase": None},
        }
        for label, network in cases.items():
            with self.subTest(passphrase=label):
                self.assert_refused(network, "no passphrase")

    def test_an_unusable_protocol_version_is_refused(self) -> None:
        cases = {
            "missing": {"passphrase": mock_rpc.TESTNET_PASSPHRASE},
            "a boolean": {**self.GOOD, "protocolVersion": True},
            "negative": {**self.GOOD, "protocolVersion": -1},
            "a string": {**self.GOOD, "protocolVersion": "28"},
            "a float": {**self.GOOD, "protocolVersion": 28.0},
        }
        for label, network in cases.items():
            with self.subTest(protocolVersion=label):
                self.assert_refused(network, "no protocolVersion")

    def test_a_protocol_version_of_zero_is_accepted_and_recorded_as_observed(self) -> None:
        # Current behaviour: the check refuses only a negative number, so 0 is
        # a usable observation. Every pack fixture then reports "mismatched"
        # because it targets protocol 28, but the record is written.
        self.attempt({**self.GOOD, "protocolVersion": 0})
        records = sorted((self.output / "records").glob("*.json"))
        self.assertTrue(records)
        record = json.loads(records[0].read_text(encoding="utf-8"))
        self.assertEqual(record["network"]["observedProtocol"], 0)
        self.assertEqual(record["outcome"], "mismatched")


class RenderJsonFormatTests(unittest.TestCase):
    def test_two_space_indent_and_exactly_one_trailing_newline(self) -> None:
        text = capture_live.render_json({"a": {"b": [1, 2]}})
        self.assertEqual(text, '{\n  "a": {\n    "b": [\n      1,\n      2\n    ]\n  }\n}\n')
        self.assertTrue(text.endswith("}\n"))
        self.assertFalse(text.endswith("\n\n"))

    def test_non_ascii_text_is_written_as_utf8_not_escaped(self) -> None:
        self.assertIn("é", capture_live.render_json({"name": "é"}))


class PagedCaptureTests(unittest.TestCase):
    """Bounded getLedgers and getTransactions captures (issue #699)."""

    METHODS = (
        ("get-ledgers", "getLedgers", "ledgers"),
        ("get-transactions", "getTransactions", "transactions"),
    )
    START = mock_rpc.LATEST_LEDGER - 10

    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def pack(self, *fixtures: tuple[str, str, str]) -> Path:
        """A pack of paged fixtures, each given as (id, method, request TOML)."""
        pack = Path(tempfile.mkdtemp(dir=self.root)) / "protocol-30"
        pack.mkdir()
        for fixture_id, method, request in fixtures:
            (pack / f"{fixture_id}.toml").write_text(
                f'id = "{fixture_id}"\nprotocol = 30\nsurface = "rpc"\ncategory = "pagination"\n'
                'description = "d"\nsource_reference = "https://developers.stellar.org/docs"\n'
                f'method = "{method}"\n{request}\n'
                '[[assert]]\nkind = "field-type"\nfield = "cursor"\nexpected_type = "string"\n',
                encoding="utf-8",
            )
        return pack

    @staticmethod
    def request(limit: int = 2, start: int | None = None, cursor: str | None = None) -> str:
        text = "[request]\n" + (f"startLedger = {start}\n" if start is not None else "")
        text += f"[request.pagination]\nlimit = {limit}\n"
        return text + (f'cursor = "{cursor}"\n' if cursor is not None else "")

    def capture(self, pack: Path, server: mock_rpc.MockRpcServer, **options):
        output = Path(tempfile.mkdtemp(dir=self.root))
        return capture_live.run(
            pack, output_dir=output, local_endpoint=server.url, version="test", **options
        )

    def test_first_page_and_cursor_follow_up_are_separate_captures(self) -> None:
        for method, rpc, listing in self.METHODS:
            with self.subTest(method=method), mock_rpc.MockRpcServer(protocol=30) as server:
                first = self.pack(("first", method, self.request(start=self.START)))
                summary = self.capture(first, server)
                page = summary.documents[1][1]["response"]["result"]
                self.assertEqual(len(page[listing]), 2)

                both = self.pack(
                    ("first", method, self.request(start=self.START)),
                    ("next", method, self.request(cursor=page["cursor"])),
                )
                summary = self.capture(both, server)
                self.assertEqual(summary.failures, [])
                self.assertEqual([o for _, o, _ in summary.outcomes], ["matched", "matched"])
                self.assertEqual(
                    [path.name for path in summary.captures],
                    ["get-network.json", f"{method}.first.json", f"{method}.next.json"],
                )
                captures = {
                    path.name: json.loads(path.read_text(encoding="utf-8"))
                    for path in summary.captures
                }
                pages = [captures[f"{method}.{name}.json"] for name in ("first", "next")]
                key = "sequence" if listing == "ledgers" else "ledger"
                self.assertEqual(
                    [
                        record[key]
                        for page in pages
                        for record in page["response"]["result"][listing]
                    ],
                    [self.START + offset for offset in range(4)],
                )

                # The capture holds exactly what was sent, so it can be repeated.
                expected = [
                    {"startLedger": self.START, "pagination": {"limit": 2}},
                    {"pagination": {"limit": 2, "cursor": page_cursor(pages[0])}},
                ]
                self.assertEqual([page["request"]["params"] for page in pages], expected)
                self.assertEqual(server.params[-2:], expected)
                self.assertEqual(server.requests[-3:], ["getNetwork", rpc, rpc])

                for path in summary.records:
                    record = json.loads(path.read_text(encoding="utf-8"))
                    self.assertTrue(
                        record["evidenceRef"].endswith(f"{method}.{record['fixtureId']}.json")
                    )

    def test_an_empty_page_echoes_the_cursor(self) -> None:
        for (method, _rpc, listing), cursor in zip(
            self.METHODS, ("4294967294", "9223372032559808512"), strict=True
        ):
            with self.subTest(method=method), mock_rpc.MockRpcServer(protocol=30) as server:
                summary = self.capture(
                    self.pack(("empty", method, self.request(cursor=cursor))), server
                )
                result = summary.documents[1][1]["response"]["result"]
                self.assertEqual(result[listing], [])
                self.assertEqual(result["cursor"], cursor)
                self.assertEqual(summary.outcomes, [("empty", "matched", [])])

    def test_the_limit_bounds_are_inclusive(self) -> None:
        for method, _rpc, listing in self.METHODS:
            for limit in (1, capture_live.MAX_PAGE_LIMIT):
                with (
                    self.subTest(method=method, limit=limit),
                    mock_rpc.MockRpcServer(protocol=30) as server,
                ):
                    pack = self.pack(("edge", method, self.request(limit, start=self.START)))
                    summary = self.capture(pack, server)
                    self.assertEqual(
                        len(summary.documents[1][1]["response"]["result"][listing]), limit
                    )

    def test_a_request_out_of_bounds_is_refused_before_any_call(self) -> None:
        self.assertEqual(capture_live.MAX_PAGE_LIMIT, 10)
        ok = f"startLedger = {self.START}\n"
        cases = {
            "no request table": ("", "request"),
            "no pagination": (f"[request]\n{ok}", "explicit limit"),
            "no limit": ('[request.pagination]\ncursor = "1"\n', "pagination.limit"),
            "no starting point": (self.request(), "exactly one"),
            "both starting points": (self.request(start=self.START, cursor="1"), "exactly one"),
            "limit 0": (self.request(0, start=self.START), "pagination.limit"),
            "limit 11": (self.request(11, start=self.START), "1..=10"),
            "limit 50": (self.request(50, start=self.START), "1..=10"),
            "boolean limit": (
                f"[request]\n{ok}[request.pagination]\nlimit = true\n",
                "pagination.limit",
            ),
            "ledger 0": (self.request(start=0), "startLedger"),
            "negative ledger": (self.request(start=-1), "startLedger"),
            "ledger past uint32": (self.request(start=2**32), "startLedger"),
            "range past the last ledger": (
                self.request(2, start=2**32 - 1),
                "startLedger|ends past",
            ),
            "end ledger": (
                f"[request]\n{ok}endLedger = 1\n[request.pagination]\nlimit = 1\n",
                "endLedger",
            ),
            "unknown pagination key": (self.request(start=self.START) + "page = 1\n", "page"),
            "empty cursor": (self.request(cursor=""), "cursor"),
            "text cursor": (self.request(cursor="abc"), "cursor"),
            "signed cursor": (self.request(cursor="-1"), "cursor"),
            "padded cursor": (self.request(cursor="01"), "cursor"),
            "non-ASCII digits": (self.request(cursor="\u0661"), "cursor"),
            "cursor past the type": (self.request(cursor=str(2**63)), "cursor"),
        }
        with mock_rpc.MockRpcServer(protocol=30) as server:
            for method, _rpc, _listing in self.METHODS:
                for name, (request, message) in cases.items():
                    with self.subTest(method=method, case=name):
                        with self.assertRaisesRegex(capture_live.CaptureError, message):
                            self.capture(self.pack(("bad", method, request)), server)
            self.assertEqual(server.requests, [])

    def test_the_largest_cursor_and_ledger_depend_on_the_method(self) -> None:
        def problems(method: str, **page) -> list[str]:
            start = {"startLedger": page.pop("start")} if "start" in page else {}
            return capture_live.page_request_problems(
                method, {**start, "pagination": {"limit": 1, **page}}
            )

        for method, ledger, cursor in (
            ("getLedgers", 2**32 - 1, 2**32 - 2),
            ("getTransactions", 2**31 - 1, 2**63 - 1),
        ):
            with self.subTest(method=method):
                self.assertEqual(problems(method, start=ledger), [])
                self.assertEqual(len(problems(method, start=ledger + 1)), 1)
                self.assertEqual(problems(method, cursor=str(cursor)), [])
                self.assertEqual(len(problems(method, cursor=str(cursor + 1))), 1)

    def test_failed_and_malformed_answers_leave_no_capture_and_no_record(self) -> None:
        behaviors = (
            mock_rpc.BEHAVIOR_ERROR,
            mock_rpc.BEHAVIOR_MALFORMED,
            mock_rpc.BEHAVIOR_RPC_ERROR,
            mock_rpc.BEHAVIOR_NO_RESULT,
            mock_rpc.BEHAVIOR_WRONG_ID,
            mock_rpc.BEHAVIOR_NOT_OBJECT,
            mock_rpc.BEHAVIOR_RESULT_NOT_OBJECT,
        )
        for method, rpc, _listing in self.METHODS:
            pack = self.pack(("page", method, self.request(start=self.START)))
            for behavior in behaviors:
                with self.subTest(method=method, behavior=behavior):
                    with mock_rpc.MockRpcServer(protocol=30, behaviors={rpc: behavior}) as server:
                        summary = self.capture(pack, server)
                    self.assertEqual([name for name, _ in summary.failures], [rpc])
                    self.assertEqual(
                        [path.name for path in summary.captures], ["get-network.json"]
                    )
                    self.assertEqual(summary.records, [])

    def test_a_timeout_leaves_no_capture_and_no_record(self) -> None:
        for method, rpc, _listing in self.METHODS:
            with (
                self.subTest(method=method),
                mock_rpc.MockRpcServer(
                    protocol=30, behaviors={rpc: mock_rpc.BEHAVIOR_HANG}, hang_seconds=2.0
                ) as server,
            ):
                pack = self.pack(("page", method, self.request(start=self.START)))
                summary = self.capture(pack, server, timeout=1.0)
                self.assertIn("did not answer within", summary.failures[0][1])
                self.assertEqual(summary.records, [])

    def test_an_oversized_answer_is_refused(self) -> None:
        for method, _rpc, _listing in self.METHODS:
            with self.subTest(method=method), mock_rpc.MockRpcServer(protocol=30) as server:
                pack = self.pack(("page", method, self.request(10, start=self.START)))
                # Large enough for getNetwork, too small for a page of ten.
                with mock.patch.object(capture_live, "MAX_RESPONSE_BYTES", 400):
                    summary = self.capture(pack, server)
                self.assertIn("larger than the 400 byte limit", summary.failures[0][1])
                self.assertEqual(summary.records, [])

    def test_an_answer_that_is_not_one_bounded_page_is_refused(self) -> None:
        for _method, rpc, listing in self.METHODS:
            params = {"startLedger": 5, "pagination": {"limit": 1}}
            good = {listing: [{}], "cursor": "5"}
            self.assertEqual(capture_live.page_result_problems(rpc, params, good), [])
            for change, message in (
                ({listing: None}, "not an array"),
                ({listing: [{}, {}]}, "more than the limit 1"),
                ({listing: ["x"]}, "not an object"),
                ({"cursor": None}, "'cursor'"),
                ({"cursor": 5}, "'cursor'"),
                ({"cursor": "abc"}, "'cursor'"),
            ):
                with self.subTest(method=rpc, change=change):
                    problems = capture_live.page_result_problems(rpc, params, {**good, **change})
                    self.assertEqual(len(problems), 1)
                    self.assertIn(message, problems[0])

    def test_paged_methods_need_a_fixture_and_the_allowlist_stays_closed(self) -> None:
        self.assertEqual(
            set(capture_live.ALLOWED_METHODS),
            {
                "getNetwork",
                "getLatestLedger",
                "getVersionInfo",
                "getHealth",
                "getFeeStats",
                "getLedgers",
                "getTransactions",
            },
        )
        with mock_rpc.MockRpcServer(protocol=30) as server:
            for _method, rpc, _listing in self.METHODS:
                with self.subTest(method=rpc):
                    with self.assertRaisesRegex(capture_live.CaptureError, "bounded request"):
                        self.capture(PACK, server, capture_methods=[rpc])
                    with self.assertRaisesRegex(capture_live.CaptureError, "is refused"):
                        capture_live.capture_method(server.url, rpc, 1, 5.0)
            for name in ("sendTransaction", "submitTransaction", "getEvents"):
                with self.subTest(method=name):
                    with self.assertRaisesRegex(capture_live.CaptureError, "not a read-only"):
                        capture_live.capture_method(server.url, name, 1, 5.0, {"x": 1})
            with self.assertRaisesRegex(capture_live.CaptureError, "takes no parameters"):
                capture_live.capture_method(server.url, "getNetwork", 1, 5.0, {"x": 1})
            self.assertEqual(server.requests, [])

    def test_capture_method_rejects_duplicate_keys(self) -> None:
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer

        raw_body = b'{"jsonrpc":"2.0","id":1,"result":{"a":1,"a":2}}'

        class _Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                # Drain the request and declare the body length: closing with
                # unread request bytes resets the connection on macOS.
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw_body)))
                self.end_headers()
                self.wfile.write(raw_body)

            def log_message(self, *args: object) -> None:
                pass

        httpd = HTTPServer(("127.0.0.1", 0), _Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{httpd.server_address[1]}"
            with self.assertRaisesRegex(capture_live.CaptureError, "not JSON"):
                capture_live.capture_method(url, "getNetwork", 1, 5.0)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_blank_verifier_version_raises_capture_error(self) -> None:
        with mock_rpc.MockRpcServer(protocol=30) as server:
            for blank in ("", "   "):
                with self.subTest(version=blank):
                    with self.assertRaisesRegex(capture_live.CaptureError, "must not be blank"):
                        capture_live.run(PACK, local_endpoint=server.url, version=blank)

    def test_write_documents_uses_write_bytes_atomic(self) -> None:
        import tempfile
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "sub" / "doc.json"
            with mock.patch.object(
                capture_live, "write_bytes_atomic", wraps=capture_live.write_bytes_atomic
            ) as spy:
                written = capture_live.write_documents([(target, {"ok": True})])
            self.assertEqual(written, [target])
            self.assertEqual(spy.call_count, 1)
            self.assertTrue(target.is_file())


class LocalEndpointGuardTests(unittest.TestCase):
    """A local endpoint is one plain loopback URL, nothing else (#814).

    Credentials (``user:pass@``), a query string and a fragment are refused
    before any call is made, so the endpoint URL a run calls can never carry
    a secret or a part of the URL that is not the loopback host. The scheme
    and loopback rules that were already there are unchanged.
    """

    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.output = Path(scratch.name) / "live"

    def test_a_plain_loopback_url_still_resolves(self) -> None:
        for url, host in (
            ("http://127.0.0.1:8099", "127.0.0.1"),
            ("http://localhost:8099", "localhost"),
            ("http://[::1]:8099", "::1"),
            ("http://127.0.0.1:8099/rpc", "127.0.0.1"),
            # A percent-encoded delimiter is part of the path, not one.
            ("http://127.0.0.1:8099/r%3Fq%23r", "127.0.0.1"),
            # An '@' inside the path is not userinfo.
            ("http://127.0.0.1:8099/a@b", "127.0.0.1"),
        ):
            with self.subTest(url=url):
                endpoint = capture_live.resolve_endpoint(None, url)
                self.assertEqual(endpoint.host, host)
                self.assertEqual(endpoint.network, "local-mock")
                self.assertEqual(endpoint.url, url)
                self.assertIsNone(endpoint.expected_passphrase)

    def test_credentials_in_a_local_endpoint_are_refused(self) -> None:
        for url in (
            "http://user:pass@127.0.0.1:8099",
            "http://user@127.0.0.1:8099",
            "http://:secret@127.0.0.1:8099",
            "http://@127.0.0.1:8099",
            "http://user:pass@[::1]:8099",
            "http://p%40ss@localhost:8099",
        ):
            with self.subTest(url=url):
                with self.assertRaisesRegex(capture_live.CaptureError, "credentials"):
                    capture_live.resolve_endpoint(None, url)

    def test_a_query_string_in_a_local_endpoint_is_refused(self) -> None:
        for url in (
            "http://127.0.0.1:8099?token=abc",
            "http://127.0.0.1:8099?",
            "http://localhost:8099/rpc?a=1&b=2",
            "http://[::1]:8099?limit=1",
        ):
            with self.subTest(url=url):
                with self.assertRaisesRegex(capture_live.CaptureError, "query string"):
                    capture_live.resolve_endpoint(None, url)

    def test_a_fragment_in_a_local_endpoint_is_refused(self) -> None:
        for url in (
            "http://127.0.0.1:8099#section",
            "http://127.0.0.1:8099/rpc#",
            "http://localhost:8099#?not-a-query",
        ):
            with self.subTest(url=url):
                with self.assertRaisesRegex(capture_live.CaptureError, "fragment"):
                    capture_live.resolve_endpoint(None, url)

    def test_the_rejections_leave_the_scheme_and_loopback_rules_in_force(self) -> None:
        # The new refusals are added to the existing ones, never instead of
        # them: an approved-looking host that is not loopback, and a scheme
        # that is not http, are still refused for the same reason as before.
        with self.assertRaisesRegex(capture_live.CaptureError, "loopback"):
            capture_live.resolve_endpoint(None, "http://example.com")
        with self.assertRaisesRegex(capture_live.CaptureError, "http://"):
            capture_live.resolve_endpoint(None, "https://127.0.0.1:8099")
        with self.assertRaisesRegex(capture_live.CaptureError, "not approved"):
            capture_live.resolve_endpoint("mainnet.sorobanrpc.com", None)

    def test_the_cli_reports_a_refused_local_endpoint_and_writes_nothing(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = capture_live.main(
                [
                    str(PACK),
                    "--local-endpoint",
                    "http://user:pass@127.0.0.1:8099",
                    "--output-dir",
                    str(self.output),
                ]
            )
        self.assertEqual(code, 1)
        self.assertIn("credentials", stderr.getvalue())
        self.assertIn("no record was written", stderr.getvalue())
        self.assertFalse(self.output.exists())


class _RecordingSocket:
    """A socket-shaped double that records every timeout it is given."""

    def __init__(self) -> None:
        self.timeouts: list[float] = []

    def settimeout(self, seconds: float) -> None:
        self.timeouts.append(seconds)


class _RawDouble:
    """The ``raw`` layer of the chain, holding whatever the test gives it."""

    def __init__(self, sock: object | None) -> None:
        self._sock = sock


class _FpDouble:
    """The ``fp`` layer of the chain, holding whatever the test gives it."""

    def __init__(self, raw: object | None) -> None:
        self.raw = raw


_UNSET = object()


class _ResponseDouble:
    """An ``urlopen`` answer: a JSON-RPC body and an optional ``fp`` chain.

    Without *fp* the response has no ``fp`` attribute at all, which is one
    of the shapes the guard has to survive (#814).
    """

    def __init__(self, body: bytes, fp: object = _UNSET) -> None:
        self._body = body
        self._offset = 0
        if fp is not _UNSET:
            self.fp = fp

    def read(self, size: int) -> bytes:
        chunk = self._body[self._offset : self._offset + size]
        self._offset += len(chunk)
        return chunk

    def __enter__(self) -> _ResponseDouble:
        return self

    def __exit__(self, *_exc: object) -> bool:
        return False


class ReadTimeoutGuardTests(unittest.TestCase):
    """The private socket chain behind a read is guarded, never assumed (#814).

    ``capture_method`` reaches the socket of an answer through
    ``response.fp.raw._sock`` to bound each blocking read. Every layer of
    that chain is private and optional, so a response that carries less than
    the full chain must still be answered -- and a response that carries it
    must still have its reads bounded.
    """

    ANSWER = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": 28}}).encode(
        "utf-8"
    )

    @staticmethod
    def chain(sock: object) -> _ResponseDouble:
        """A response whose chain ends in *sock*."""
        return _ResponseDouble(ReadTimeoutGuardTests.ANSWER, _FpDouble(_RawDouble(sock)))

    def test_a_response_without_a_usable_socket_still_answers(self) -> None:
        variants = {
            "no fp attribute": _ResponseDouble(self.ANSWER),
            "fp is None": _ResponseDouble(self.ANSWER, None),
            "raw is None": _ResponseDouble(self.ANSWER, _FpDouble(None)),
            "_sock is None": self.chain(None),
            "no settimeout": self.chain(SimpleNamespace()),
            "settimeout is None": self.chain(SimpleNamespace(settimeout=None)),
            "settimeout is a string": self.chain(SimpleNamespace(settimeout="settimeout")),
        }
        for name, response in variants.items():
            with (
                self.subTest(case=name),
                mock.patch.object(capture_live.urllib.request, "urlopen", return_value=response),
            ):
                result = capture_live.capture_method("http://127.0.0.1:8099", "getNetwork", 1, 5.0)
            self.assertEqual(result, {"protocolVersion": 28})

    def test_a_response_with_a_socket_has_its_reads_bounded(self) -> None:
        sock = _RecordingSocket()
        with mock.patch.object(
            capture_live.urllib.request, "urlopen", return_value=self.chain(sock)
        ):
            result = capture_live.capture_method("http://127.0.0.1:8099", "getNetwork", 1, 5.0)
        self.assertEqual(result, {"protocolVersion": 28})
        # One bound per read, every bound inside the call's own timeout.
        self.assertTrue(sock.timeouts)
        for seconds in sock.timeouts:
            self.assertGreater(seconds, 0)
            self.assertLessEqual(seconds, 5.0)

    def test_bound_read_timeout_passes_the_remaining_time_on(self) -> None:
        sock = _RecordingSocket()
        capture_live.bound_read_timeout(self.chain(sock), 1.5)
        self.assertEqual(sock.timeouts, [1.5])

    def test_bound_read_timeout_is_silent_for_every_shape_of_response(self) -> None:
        for response in (
            object(),
            _ResponseDouble(self.ANSWER),
            _ResponseDouble(self.ANSWER, None),
            _ResponseDouble(self.ANSWER, _FpDouble(None)),
            self.chain(None),
            self.chain(SimpleNamespace()),
            self.chain(SimpleNamespace(settimeout=None)),
            self.chain(SimpleNamespace(settimeout=12)),
        ):
            with self.subTest(response=type(response).__name__):
                capture_live.bound_read_timeout(response, 1.0)  # never raises


def page_cursor(capture: dict) -> str:
    return capture["response"]["result"]["cursor"]


if __name__ == "__main__":
    unittest.main()
