"""Focused tests for the Protocol 30 CAP-84 Soroban W-address fixture."""

from __future__ import annotations

import base64
import hashlib
import json
import struct
import tomllib
import unittest
from pathlib import Path

from tests import scval_xdr, xdr_codec
from tools.registry import generate as registry_generate
from tools.validate import validate

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "protocol-30"
FIXTURE_ID = "p30-soroban-cap84-muxed-contract-address"
FIXTURE = PACK / "soroban" / "cap-0084" / f"{FIXTURE_ID}.toml"
CAPTURE = PACK / "evidence" / "live" / "testnet" / "soroban" / "captures" / f"{FIXTURE_ID}.json"
LIVE_RECORD = PACK / "soroban" / "evidence" / "records" / f"{FIXTURE_ID}.json"
CONTRACT_HASH = hashlib.sha256(b"protocol-canary-cap84-muxed-contract-argument").digest()
MUXED_ID = 0x0102030405060708
W_ADDRESS = "WCKM73DAMJOVLYLMZPXYFBHVAGM2BS5RSCAXBEI4XSV6IM7YU4PIOAICAMCAKBQHBATWC"
SAC = "CDLZFC3SYJYDZT7K67VZ75HPJVIEUVNIXF47ZG2FB2RMQQVU2HHGCYSC"
ERROR = "HostError: Error(Value, UnexpectedType)"
EXPECTED_SCVAL = (
    "address",
    {"type": "muxed-contract", "id": MUXED_ID, "contract_id": CONTRACT_HASH},
)


def crc16_xmodem(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def strkey_payload(address: str) -> tuple[int, bytes]:
    raw = base64.b32decode(address + "=" * (-len(address) % 8))
    if crc16_xmodem(raw[:-2]).to_bytes(2, "little") != raw[-2:]:
        raise AssertionError("invalid StrKey checksum")
    return raw[0], raw[1:-2]


def u32(value: int) -> bytes:
    return struct.pack(">I", value)


def opaque(data: bytes) -> bytes:
    return u32(len(data)) + data + b"\x00" * (-len(data) % 4)


def build_envelope(fixture: dict) -> bytes:
    _, source = strkey_payload(fixture["source_account"])
    _, contract = strkey_payload(fixture["contract_id"])
    address = fixture["args"][0]["value"]
    _, w_payload = strkey_payload(address)
    muxed_id = int.from_bytes(w_payload[32:], "big")
    contract_id = w_payload[:32]
    arg = scval_xdr.encode(
        ("address", {"type": "muxed-contract", "id": muxed_id, "contract_id": contract_id})
    )
    tx = u32(0) + source + u32(100) + struct.pack(">q", fixture["sequence_number"])
    tx += u32(0) + u32(0)  # Preconditions::None, Memo::None
    tx += u32(1) + u32(0)  # one operation, no operation source
    tx += u32(24) + u32(0)  # InvokeHostFunction, InvokeContract
    tx += u32(1) + contract + opaque(fixture["function"].encode()) + u32(1) + arg
    tx += u32(0) + u32(0)  # empty auth, TransactionExt::V0
    return u32(2) + tx + u32(0)  # ENVELOPE_TYPE_TX, no signatures


class Protocol30Cap84MuxedContractAddressTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fixture = tomllib.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_fixture_is_valid_and_uses_a_deterministic_w_address(self) -> None:
        self.assertEqual(validate.validate_directory(PACK).errors, [])
        self.assertEqual(
            (self.fixture["protocol"], self.fixture["surface"], self.fixture["function"]),
            (30, "soroban", "balance"),
        )
        self.assertEqual(self.fixture["args"], [{"kind": "address", "value": W_ADDRESS}])
        version, payload = strkey_payload(W_ADDRESS)
        self.assertEqual(version, 22 << 3)
        self.assertEqual(payload, CONTRACT_HASH + MUXED_ID.to_bytes(8, "big"))
        self.assertEqual(
            CONTRACT_HASH,
            hashlib.sha256(b"protocol-canary-cap84-muxed-contract-argument").digest(),
        )
        registry = json.loads(registry_generate.generate(PACK))
        entry = next(item for item in registry["fixtures"] if item["id"] == FIXTURE_ID)
        self.assertEqual(
            entry["path"],
            f"soroban/cap-0084/{FIXTURE_ID}.toml",
        )
        self.assertEqual(entry["sha256"], hashlib.sha256(FIXTURE.read_bytes()).hexdigest())

    def test_w_address_encodes_and_roundtrips_exact_muxed_contract_fields(self) -> None:
        version, payload = strkey_payload(W_ADDRESS)
        self.assertEqual(version, 22 << 3)
        self.assertEqual(
            scval_xdr.decode(
                scval_xdr.encode(
                    (
                        "address",
                        {
                            "type": "muxed-contract",
                            "id": int.from_bytes(payload[32:], "big"),
                            "contract_id": payload[:32],
                        },
                    )
                )
            ),
            EXPECTED_SCVAL,
        )
        raw = build_envelope(self.fixture)
        envelope = xdr_codec.decode_transaction_envelope(raw)
        call = envelope.v1.tx.operations[0].body.invoke_host_function.host_function.invoke_contract
        self.assertEqual(call.args, [EXPECTED_SCVAL])
        self.assertEqual(xdr_codec.encode_transaction_envelope(envelope), raw)

    def test_live_simulation_capture_and_record_match_fixture(self) -> None:
        capture = json.loads(CAPTURE.read_text(encoding="utf-8"))
        record = json.loads(LIVE_RECORD.read_text(encoding="utf-8"))
        self.assertEqual(capture["endpointHost"], "soroban-testnet.stellar.org")
        self.assertEqual(capture["networkIdentity"]["response"]["result"]["protocolVersion"], 30)
        self.assertEqual(
            capture["networkIdentity"]["response"]["result"]["passphrase"],
            "Test SDF Network ; September 2015",
        )
        self.assertEqual(capture["versionInfo"]["response"]["result"]["protocolVersion"], 30)
        self.assertEqual(capture["request"]["method"], "simulateTransaction")
        self.assertEqual(
            capture["request"]["params"]["transaction"],
            base64.b64encode(build_envelope(self.fixture)).decode("ascii"),
        )
        result = capture["response"]["result"]
        self.assertEqual(result["error"], ERROR)
        self.assertTrue(result["events"])
        self.assertEqual(record["fixtureId"], FIXTURE_ID)
        self.assertEqual(record["method"], "live-simulation")
        self.assertEqual(record["outcome"], "matched")
        self.assertEqual(record["checkedAt"], capture["capturedAt"])
        self.assertEqual(record["network"]["observedProtocol"], 30)
        self.assertEqual(record["fixtureSha256"], hashlib.sha256(FIXTURE.read_bytes()).hexdigest())
        self.assertEqual(
            record["evidenceRef"],
            CAPTURE.relative_to(ROOT).as_posix(),
        )
        self.assertEqual(validate.validate_evidence(record), [])


if __name__ == "__main__":
    unittest.main()
