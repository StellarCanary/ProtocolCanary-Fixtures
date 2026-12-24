"""Focused test for non-empty InvokeContract arguments and authorization entries (issue #720)."""

from __future__ import annotations

import base64
import hashlib
import json
import sys
import tomllib
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests import scval_xdr, xdr_codec  # noqa: E402

CATEGORY = REPO_ROOT / "protocol-28" / "xdr" / "transaction-envelope"
RECORDS = REPO_ROOT / "protocol-28" / "evidence" / "records"
PREFIX = "p28-xdr-transaction-envelope-soroban-"
ROUNDTRIPS = ("invoke-args", "auth-source-account", "auth-address-nested")
FAILURES = (
    "invoke-args-unknown-scval-discriminant",
    "auth-unknown-credentials-discriminant",
)


def load(slug: str) -> tuple[dict, bytes]:
    data = tomllib.loads((CATEGORY / f"{PREFIX}{slug}.toml").read_text(encoding="utf-8"))
    return data, base64.b64decode(data["value_base64"], validate=True)


def invoke_op(slug: str) -> xdr_codec.InvokeHostFunctionOp:
    _, raw = load(slug)
    envelope = xdr_codec.decode_transaction_envelope(raw)
    return envelope.v1.tx.operations[0].body.invoke_host_function


def patched(raw: bytes, offset: int, old: int, new: int) -> bytes:
    assert int.from_bytes(raw[offset : offset + 4], "big") == old
    return raw[:offset] + new.to_bytes(4, "big") + raw[offset + 4 :]


class FixtureTests(unittest.TestCase):
    def test_roundtrip_fixtures_are_byte_exact(self) -> None:
        for slug in ROUNDTRIPS:
            with self.subTest(slug):
                data, raw = load(slug)
                self.assertEqual(data["id"], PREFIX + slug)
                self.assertEqual(data["kind"], "roundtrip")
                decoded = xdr_codec.decode_xdr("TransactionEnvelope", raw)
                self.assertEqual(xdr_codec.encode_xdr("TransactionEnvelope", decoded), raw)

    def test_failure_fixtures_are_rejected(self) -> None:
        for slug in FAILURES:
            with self.subTest(slug):
                data, raw = load(slug)
                self.assertEqual(data["kind"], "decode-failure")
                with self.assertRaises(xdr_codec.XdrCodecError):
                    xdr_codec.decode_xdr("TransactionEnvelope", raw)

    def test_structural_records_exist_and_match(self) -> None:
        for slug in ROUNDTRIPS + FAILURES:
            with self.subTest(slug):
                record = json.loads((RECORDS / f"{PREFIX}{slug}.json").read_text(encoding="utf-8"))
                self.assertEqual(record["fixtureId"], PREFIX + slug)
                digest = hashlib.sha256(
                    (CATEGORY / f"{PREFIX}{slug}.toml").read_bytes()
                ).hexdigest()
                self.assertEqual(record["fixtureSha256"], digest)
                self.assertEqual(record["outcome"], "matched")


class ArgumentTests(unittest.TestCase):
    def test_arguments_decode_to_the_expected_scvals(self) -> None:
        args = invoke_op("invoke-args").host_function.invoke_contract.args
        self.assertEqual(
            [kind for kind, _ in args], ["address", "address", "i128", "bytes", "void"]
        )
        self.assertEqual(args[3][1], bytes([0xDE, 0xAD, 0xBE, 0xEF, 0x01]))

    def test_invalid_scval_inside_the_vector_is_a_codec_error(self) -> None:
        _, raw = load("invoke-args-unknown-scval-discriminant")
        with self.assertRaises(xdr_codec.XdrCodecError) as caught:
            xdr_codec.decode_xdr("TransactionEnvelope", raw)
        self.assertIn("invalid SCVal in vector", str(caught.exception))

    def test_truncated_argument_is_rejected(self) -> None:
        _, raw = load("invoke-args")
        # Cut inside the I128 argument: the vector claims five arguments.
        cut = raw.index(b"transfer") + 8 + 4 + 4 + 36 + 4 + 36 + 8
        with self.assertRaises(xdr_codec.XdrCodecError):
            xdr_codec.decode_xdr("TransactionEnvelope", raw[:cut])

    def test_invalid_argument_cannot_be_encoded(self) -> None:
        op = invoke_op("invoke-args")
        bad = xdr_codec.InvokeContractArgs(
            contract_address=op.host_function.invoke_contract.contract_address,
            function_name="transfer",
            args=[("no-such-kind", None)],
        )
        writer = xdr_codec.XdrWriter()
        with self.assertRaises(xdr_codec.XdrCodecError):
            xdr_codec._encode_invoke_contract_args(writer, bad)


class AuthorizationTests(unittest.TestCase):
    def test_source_account_entry(self) -> None:
        (entry,) = invoke_op("auth-source-account").auth
        self.assertEqual(
            entry.credentials.credentials_type, xdr_codec.SOROBAN_CREDENTIALS_SOURCE_ACCOUNT
        )
        self.assertIsNone(entry.credentials.address)
        self.assertEqual(entry.root_invocation.function.function_name, "hello")
        self.assertEqual(entry.root_invocation.sub_invocations, [])

    def test_address_entry_with_nested_invocation(self) -> None:
        first, second = invoke_op("auth-address-nested").auth
        creds = first.credentials.address
        self.assertEqual(first.credentials.credentials_type, xdr_codec.SOROBAN_CREDENTIALS_ADDRESS)
        self.assertEqual(creds.nonce, 4242)
        self.assertEqual(creds.signature_expiration_ledger, 1234567)
        self.assertEqual(creds.signature[0], "vec")
        (inner,) = first.root_invocation.sub_invocations
        self.assertEqual(inner.function.function_name, "inner")
        self.assertEqual(inner.function.args, [("u32", 2)])
        self.assertEqual(
            second.credentials.credentials_type, xdr_codec.SOROBAN_CREDENTIALS_SOURCE_ACCOUNT
        )

    def test_unknown_credentials_discriminant_names_the_value(self) -> None:
        _, raw = load("auth-unknown-credentials-discriminant")
        with self.assertRaises(xdr_codec.XdrCodecError) as caught:
            xdr_codec.decode_xdr("TransactionEnvelope", raw)
        self.assertIn("unknown SorobanCredentialsType discriminant: 4", str(caught.exception))

    def test_v2_arm_is_the_address_payload_under_a_new_discriminant(self) -> None:
        # Changing only the discriminant of the address-credential fixture gives the
        # V2 arm, which has the same payload (CAP-0071-02).
        _, raw = load("auth-address-nested")
        offset = raw.index((2).to_bytes(4, "big") + (1).to_bytes(4, "big") + bytes(8)) + 4
        patched_raw = patched(raw, offset, 1, 2)
        envelope = xdr_codec.decode_xdr("TransactionEnvelope", patched_raw)
        credentials = envelope.v1.tx.operations[0].body.invoke_host_function.auth[0].credentials
        self.assertEqual(credentials.credentials_type, xdr_codec.SOROBAN_CREDENTIALS_ADDRESS_V2)
        self.assertEqual(xdr_codec.encode_xdr("TransactionEnvelope", envelope), patched_raw)

    def test_delegates_arm_needs_its_delegate_vector(self) -> None:
        # The with-delegates arm has a delegate vector after the address credentials; the
        # address-credential fixture has none, so the discriminant alone is not enough.
        _, raw = load("auth-address-nested")
        offset = raw.index((2).to_bytes(4, "big") + (1).to_bytes(4, "big") + bytes(8)) + 4
        with self.assertRaises(xdr_codec.XdrCodecError):
            xdr_codec.decode_xdr("TransactionEnvelope", patched(raw, offset, 1, 3))

    def test_create_contract_function_arms_are_reported_as_unsupported(self) -> None:
        _, raw = load("auth-source-account")
        # entry: credentials word, then the SorobanAuthorizedFunction discriminant.
        offset = raw.index((1).to_bytes(4, "big") + bytes(8) + (1).to_bytes(4, "big")) + 8
        for arm, message in ((1, "unsupported"), (2, "unsupported"), (3, "unknown")):
            with self.subTest(arm):
                with self.assertRaises(xdr_codec.XdrCodecError) as caught:
                    xdr_codec.decode_xdr("TransactionEnvelope", patched(raw, offset, 0, arm))
                self.assertIn(f"{message} SorobanAuthorizedFunctionType", str(caught.exception))

    def test_truncated_entry_is_rejected(self) -> None:
        _, raw = load("auth-address-nested")
        for cut in (len(raw) - 1, len(raw) - 200, len(raw) - 400):
            with self.subTest(cut):
                with self.assertRaises(xdr_codec.XdrCodecError):
                    xdr_codec.decode_xdr("TransactionEnvelope", raw[:cut])

    def test_invocation_nesting_beyond_the_codec_limit_is_a_codec_error(self) -> None:
        call = invoke_op("auth-source-account").auth[0].root_invocation
        deepest = call
        for _ in range(xdr_codec.MAX_AUTH_INVOCATION_DEPTH + 1):
            deepest = xdr_codec.SorobanAuthorizedInvocation(
                function=call.function, sub_invocations=[deepest]
            )
        writer = xdr_codec.XdrWriter()
        with self.assertRaises(xdr_codec.XdrCodecError):
            xdr_codec._encode_authorized_invocation(writer, deepest)


class DecodePrefixTests(unittest.TestCase):
    def test_returns_value_and_end_offset_with_trailing_bytes_allowed(self) -> None:
        encoded = scval_xdr.encode(("u32", 7))
        value, end = scval_xdr.decode_prefix(b"\xff\xff" + encoded + b"tail", 2)
        self.assertEqual((value, end), (("u32", 7), 2 + len(encoded)))

    def test_offset_outside_the_buffer_is_rejected(self) -> None:
        for offset in (-1, 5):
            with self.subTest(offset), self.assertRaises(scval_xdr.XdrDecodeError):
                scval_xdr.decode_prefix(b"1234", offset)


if __name__ == "__main__":
    unittest.main()
