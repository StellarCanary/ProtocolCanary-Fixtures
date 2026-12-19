"""getHealth and getFeeStats capture (issue #697). Local mock only, no network."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mock_rpc  # noqa: E402
import pack_support as support  # noqa: E402

capture_live = support.load_tool("canary_capture_live_health_fee", "tools/evidence/capture_live.py")

METHODS = {"get-health": ("getHealth", "status"), "get-fee-stats": ("getFeeStats", "inclusionFee")}


def fixture_toml(method: str, field: str, extra: str = "") -> str:
    return (
        f'id = "p30-rpc-{method}-test"\n'
        'protocol = 30\nsurface = "rpc"\ncategory = "network"\n'
        'description = "test fixture"\n'
        'source_reference = "https://developers.stellar.org/docs/data/apis/rpc"\n'
        f'method = "{method}"\n{extra}\n'
        f'[[assert]]\nkind = "field-exists"\nfield = "{field}"\n'
    )


class HealthAndFeeStatsCaptureTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def pack(self, method: str, field: str, extra: str = "") -> Path:
        pack = self.root / method / "protocol-30"
        (pack / "rpc").mkdir(parents=True, exist_ok=True)
        (pack / "rpc" / "f.toml").write_text(fixture_toml(method, field, extra), encoding="utf-8")
        return pack

    def run_pack(self, pack: Path, behaviors: dict | None = None, timeout: float = 5.0):
        with mock_rpc.MockRpcServer(protocol=30, behaviors=behaviors or {}) as server:
            summary = capture_live.run(
                pack, output_dir=self.root / "out", local_endpoint=server.url, timeout=timeout
            )
            return summary, server.requests

    def test_successful_capture_calls_only_the_fixture_method(self) -> None:
        for method, (rpc, field) in METHODS.items():
            with self.subTest(method=method):
                summary, requests = self.run_pack(self.pack(method, field))
                self.assertEqual(summary.failures, [])
                self.assertEqual(requests, ["getNetwork", rpc])
                self.assertEqual([o for _, o, _ in summary.outcomes], ["matched"])
                self.assertTrue((self.root / "out" / "captures" / f"{method}.json").is_file())

    def test_failures_write_no_record(self) -> None:
        for method, (rpc, field) in METHODS.items():
            for behavior in (
                mock_rpc.BEHAVIOR_MALFORMED,
                mock_rpc.BEHAVIOR_RPC_ERROR,
                mock_rpc.BEHAVIOR_NO_RESULT,
                mock_rpc.BEHAVIOR_HANG,
            ):
                with self.subTest(method=method, behavior=behavior):
                    summary, _ = self.run_pack(self.pack(method, field), {rpc: behavior}, timeout=1.0)
                    self.assertEqual([name for name, _ in summary.failures], [rpc])
                    self.assertEqual(summary.records, [])

    def test_mismatched_assertion(self) -> None:
        for method in METHODS:
            with self.subTest(method=method):
                summary, _ = self.run_pack(self.pack(method, "noSuchField"))
                self.assertEqual([o for _, o, _ in summary.outcomes], ["mismatched"])

    def test_request_parameters_are_refused(self) -> None:
        pack = self.pack("get-health", "status", '[request]\nxdrFormat = "base64"\n')
        with self.assertRaisesRegex(capture_live.CaptureError, "takes no"):
            self.run_pack(pack)


if __name__ == "__main__":
    unittest.main()
