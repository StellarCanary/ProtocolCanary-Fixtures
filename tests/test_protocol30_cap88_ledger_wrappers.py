"""CAP-88 values inside LedgerHeader and LedgerCloseMeta (#695, #696).

Expected values are the ones the fixtures were encoded from with the official
stellar-xdr 30.0.0 types. Structural checks only: no signature is verified.
"""
from __future__ import annotations

import base64
import tomllib
import unittest
from dataclasses import replace
from pathlib import Path

from tests import xdr_codec

CAP88 = Path(__file__).resolve().parents[1] / "protocol-30" / "xdr" / "cap-0088"
CLOSE_TIME_MS = 1_700_000_123_456


def load(name: str) -> tuple[str, bytes]:
    data = tomllib.loads((CAP88 / f"p30-xdr-cap0088-{name}.toml").read_text(encoding="utf-8"))
    return data["type"], base64.b64decode(data["value_base64"], validate=True)


class LedgerWrapperTests(unittest.TestCase):
    def check_header(self, header: xdr_codec.LedgerHeader, empty_tx_set: bool) -> None:
        value = header.scp_value
        self.assertEqual(header.ledger_version, 30)
        self.assertEqual(header.previous_ledger_hash, b"\x44" * 32)
        self.assertEqual(header.tx_set_result_hash, b"\x22" * 32)
        self.assertEqual(header.bucket_list_hash, b"\x77" * 32)
        self.assertEqual(header.ledger_seq, 4_000_000)
        self.assertEqual((header.total_coins, header.fee_pool, header.id_pool), (10**12, 12_345, 99))
        self.assertEqual((header.base_fee, header.base_reserve, header.max_tx_set_size), (100, 5_000_000, 1000))
        self.assertEqual(header.skip_list, [bytes([b]) * 32 for b in (0x81, 0x82, 0x83, 0x84)])
        self.assertEqual(value.close_time, CLOSE_TIME_MS // 1000)
        if empty_tx_set:
            self.assertEqual(value.ext.ext_type, xdr_codec.STELLAR_VALUE_EMPTY_TX_SET_MS)
            self.assertEqual(value.tx_set_hash, bytes(32))
            arm = value.ext.proposed_ms_value
            self.assertEqual(arm.tx_set_hash, b"\x33" * 32)
            self.assertEqual(arm.previous_ledger_hash, b"\x44" * 32)
            self.assertEqual(arm.previous_ledger_version, 30)
        else:
            self.assertEqual(value.ext.ext_type, xdr_codec.STELLAR_VALUE_SIGNED_MS)
            self.assertEqual(value.tx_set_hash, b"\x11" * 32)
            arm = value.ext.signed_ms_value
        self.assertEqual(arm.close_time_ms, CLOSE_TIME_MS)
        self.assertEqual(arm.lc_value_signature.node_id.ed25519, b"\x66" * 32)
        self.assertEqual(arm.lc_value_signature.signature, b"\x55" * 64)

    def check_roundtrip(self, name: str):
        type_name, raw = load(name)
        decoded = xdr_codec.decode_xdr(type_name, raw)
        self.assertEqual(xdr_codec.encode_xdr(type_name, decoded), raw)
        for bad in (raw[:-1], raw + bytes(4)):
            with self.assertRaises(xdr_codec.XdrCodecError):
                xdr_codec.decode_xdr(type_name, bad)
        return decoded

    def test_ledger_headers(self) -> None:
        for arm, empty in (("signed-ms", False), ("empty-tx-set-ms", True)):
            with self.subTest(arm=arm):
                self.check_header(self.check_roundtrip(f"ledger-header-{arm}"), empty)

    def test_ledger_close_meta_arms(self) -> None:
        for version, empty, ext, fee, size in (
            (0, False, 0, None, None),
            (1, True, 1, 2048, 4096),
            (2, False, 0, None, 8192),
        ):
            with self.subTest(version=version):
                meta = self.check_roundtrip(f"ledger-close-meta-v{version}")
                self.assertEqual(meta.version, version)
                self.assertEqual((meta.ext_version, meta.soroban_fee_write1_kb), (ext, fee))
                self.assertEqual(meta.header_hash, b"\x99" * 32)
                self.assertEqual(meta.tx_set_previous_ledger_hash, b"\x44" * 32)
                self.assertEqual(meta.total_byte_size_of_live_soroban_state, size)
                self.check_header(meta.header, empty)

    def test_unsupported_content_is_rejected_not_skipped(self) -> None:
        _, raw = load("ledger-close-meta-v0")
        with self.assertRaisesRegex(xdr_codec.XdrCodecError, "non-empty scpInfo"):
            xdr_codec.decode_ledger_close_meta(raw[:-4] + (1).to_bytes(4, "big"))
        with self.assertRaisesRegex(xdr_codec.XdrCodecError, "unknown LedgerCloseMeta version"):
            xdr_codec.decode_ledger_close_meta((3).to_bytes(4, "big") + raw[4:])
        _, raw = load("ledger-header-signed-ms")
        with self.assertRaisesRegex(xdr_codec.XdrCodecError, "LedgerHeader extension"):
            xdr_codec.decode_ledger_header(raw[:-4] + (1).to_bytes(4, "big"))

    def test_encoder_rejects_a_short_hash(self) -> None:
        header = self.check_roundtrip("ledger-header-signed-ms")
        with self.assertRaises(xdr_codec.XdrCodecError):
            xdr_codec.encode_ledger_header(replace(header, bucket_list_hash=bytes(31)))


if __name__ == "__main__":
    unittest.main()
