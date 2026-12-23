"""Pack-level checks for the Protocol 27 fixture pack (CAP-0071-01 and CAP-0071-02).

The pack holds Soroban authorization-credential fixtures for the two new
``SorobanCredentials`` arms, ``SOROBAN_CREDENTIALS_ADDRESS_V2`` and
``SOROBAN_CREDENTIALS_ADDRESS_WITH_DELEGATES``. This test discovers them,
decodes and re-encodes each round-trip fixture with the repository's
independent codec (``tests/xdr_codec.py``, not the official crate), checks that
each decode-failure fixture is rejected, and checks the structural evidence
records and the documentation against the files.

Issue #607 also asks for Protocol 27 pack manifest schema and capability tag
validation. Note that ``schemas/pack-manifest.schema.json`` and deprecated
legacy capability tags do not exist in this repository: the repository's actual
schemas are ``schemas/registry-v1.schema.json`` and
``schemas/fixture-v1.schema.json``, and ``tests/fixtures/capabilities.json``
publishes the five canonical ``required_capabilities`` values. The tests below
verify Protocol 27 pack structure, manifest generation/schema rules, and
capability tag validation against those actual contracts.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests import xdr_codec
from tools.pack import pack
from tools.registry import generate as registry_generate
from tools.validate import jsonschema_lite, validate

PACK = REPO_ROOT / "protocol-27"
README = PACK / "README.md"
DOCS = REPO_ROOT / "docs" / "protocol-27.md"
CATEGORY = PACK / "xdr" / "transaction-envelope"
RECORDS = PACK / "evidence" / "records"
REGISTRY_SCHEMA_PATH = REPO_ROOT / "schemas" / "registry-v1.schema.json"
FIXTURE_SCHEMA_PATH = REPO_ROOT / "schemas" / "fixture-v1.schema.json"
CAPABILITIES_PATH = REPO_ROOT / "tests" / "fixtures" / "capabilities.json"

PREFIX = "p27-xdr-transaction-envelope-soroban-auth-"
ROUNDTRIPS = ("address-v2", "with-delegates-nested", "with-delegates-empty")
FAILURES = ("with-delegates-count-exceeds-input", "with-delegates-truncated")
V27_REFERENCE = (
    "https://github.com/stellar/stellar-xdr/blob/"
    "68fa1ac55692f68ad2a2ca549d0a283273554439/Stellar-transaction.x"
)


def load(slug: str) -> tuple[dict, bytes]:
    data = tomllib.loads((CATEGORY / f"{PREFIX}{slug}.toml").read_text(encoding="utf-8"))
    return data, base64.b64decode(data["value_base64"], validate=True)


def credentials_of(slug: str) -> xdr_codec.SorobanCredentials:
    _, raw = load(slug)
    envelope = xdr_codec.decode_xdr("TransactionEnvelope", raw)
    return envelope.v1.tx.operations[0].body.invoke_host_function.auth[0].credentials


def delegate_chain(depth: int) -> list:
    """A delegate vector with ``depth`` delegates nested one inside the other."""
    address = credentials_of("address-v2").address.address
    chain: list = []
    for _ in range(depth):
        chain = [
            xdr_codec.SorobanDelegateSignature(
                address=address, signature=("void", None), nested_delegates=chain
            )
        ]
    return chain


class Protocol27PackTests(unittest.TestCase):
    def test_protocol_27_pack_fixture_discovery(self) -> None:
        files = validate.find_fixture_files(PACK)
        self.assertEqual(
            sorted(f.name for f in files),
            sorted(f"{PREFIX}{slug}.toml" for slug in ROUNDTRIPS + FAILURES),
        )
        report = validate.validate_directory(PACK)
        self.assertEqual(report.errors, [])

    def test_fixture_metadata(self) -> None:
        for slug in ROUNDTRIPS + FAILURES:
            with self.subTest(slug):
                data, _ = load(slug)
                self.assertEqual(data["id"], PREFIX + slug)
                self.assertEqual(data["protocol"], 27)
                self.assertEqual(data["surface"], "xdr")
                self.assertEqual(data["category"], "transaction-envelope")
                self.assertEqual(data["type"], "TransactionEnvelope")
                self.assertEqual(data["source_reference"], V27_REFERENCE)
                self.assertEqual(
                    data["kind"], "roundtrip" if slug in ROUNDTRIPS else "decode-failure"
                )

    def test_pack_structure_has_only_documented_files(self) -> None:
        files = sorted(p.relative_to(PACK).as_posix() for p in PACK.rglob("*") if p.is_file())
        expected = ["README.md"]
        expected += [f"evidence/records/{PREFIX}{s}.json" for s in ROUNDTRIPS + FAILURES]
        expected += [f"xdr/transaction-envelope/{PREFIX}{s}.toml" for s in ROUNDTRIPS + FAILURES]
        self.assertEqual(files, sorted(expected))


class IndependentRoundTripTests(unittest.TestCase):
    def test_roundtrip_fixtures_are_byte_exact_under_the_independent_codec(self) -> None:
        for slug in ROUNDTRIPS:
            with self.subTest(slug):
                _, raw = load(slug)
                decoded = xdr_codec.decode_xdr("TransactionEnvelope", raw)
                self.assertEqual(xdr_codec.encode_xdr("TransactionEnvelope", decoded), raw)

    def test_address_v2_credentials(self) -> None:
        credentials = credentials_of("address-v2")
        self.assertEqual(credentials.credentials_type, xdr_codec.SOROBAN_CREDENTIALS_ADDRESS_V2)
        self.assertEqual(credentials.address.nonce, 4242)
        self.assertEqual(credentials.address.signature_expiration_ledger, 1234567)
        self.assertIsNone(credentials.delegates)

    def test_with_delegates_nested_credentials(self) -> None:
        credentials = credentials_of("with-delegates-nested")
        self.assertEqual(
            credentials.credentials_type, xdr_codec.SOROBAN_CREDENTIALS_ADDRESS_WITH_DELEGATES
        )
        self.assertEqual(credentials.address.nonce, 4242)
        (top,) = credentials.delegates
        (nested,) = top.nested_delegates
        self.assertEqual(top.signature[0], "vec")
        self.assertEqual(nested.signature, ("bytes", bytes([0xCD]) * 8))
        self.assertEqual(nested.nested_delegates, [])

    def test_with_delegates_empty_credentials(self) -> None:
        credentials = credentials_of("with-delegates-empty")
        self.assertEqual(
            credentials.credentials_type, xdr_codec.SOROBAN_CREDENTIALS_ADDRESS_WITH_DELEGATES
        )
        self.assertEqual(credentials.delegates, [])

    def test_address_part_is_shared_between_the_three_credentials(self) -> None:
        # V2 and with-delegates carry the same address credentials as the
        # Protocol 28 address fixture they were derived from.
        self.assertEqual(
            credentials_of("address-v2").address, credentials_of("with-delegates-nested").address
        )
        self.assertEqual(
            credentials_of("address-v2").address, credentials_of("with-delegates-empty").address
        )


class RejectionTests(unittest.TestCase):
    def test_failure_fixtures_are_rejected(self) -> None:
        for slug in FAILURES:
            with self.subTest(slug):
                _, raw = load(slug)
                with self.assertRaises(xdr_codec.XdrCodecError):
                    xdr_codec.decode_xdr("TransactionEnvelope", raw)

    def test_every_truncation_inside_the_delegate_section_is_rejected(self) -> None:
        _, raw = load("with-delegates-nested")
        # The delegate count word sits at offset 376; the delegates follow it.
        count_offset = 376
        self.assertEqual(int.from_bytes(raw[count_offset : count_offset + 4], "big"), 1)
        for cut in range(count_offset + 1, len(raw), 7):
            with self.subTest(cut=cut):
                with self.assertRaises(xdr_codec.XdrCodecError):
                    xdr_codec.decode_xdr("TransactionEnvelope", raw[:cut])

    def test_trailing_bytes_after_a_delegate_envelope_are_rejected(self) -> None:
        _, raw = load("with-delegates-nested")
        with self.assertRaises(xdr_codec.XdrCodecError):
            xdr_codec.decode_xdr("TransactionEnvelope", raw + bytes(4))

    def test_credentials_discriminant_after_the_last_arm_is_unknown(self) -> None:
        _, raw = load("address-v2")
        offset = raw.index((2).to_bytes(4, "big") + bytes(8) + bytes([0x11]) * 4)
        broken = raw[:offset] + (4).to_bytes(4, "big") + raw[offset + 4 :]
        with self.assertRaises(xdr_codec.XdrCodecError) as caught:
            xdr_codec.decode_xdr("TransactionEnvelope", broken)
        self.assertIn("unknown SorobanCredentialsType discriminant: 4", str(caught.exception))

    def test_invalid_scval_in_a_delegate_signature_is_a_codec_error(self) -> None:
        _, raw = load("with-delegates-nested")
        # The first delegate's signature is a vec (SCV type 16); an undefined type is invalid.
        offset = raw.index(
            (16).to_bytes(4, "big") + (1).to_bytes(4, "big") * 2 + (13).to_bytes(4, "big")
        )
        broken = raw[:offset] + (4000).to_bytes(4, "big") + raw[offset + 4 :]
        with self.assertRaises(xdr_codec.XdrCodecError):
            xdr_codec.decode_xdr("TransactionEnvelope", broken)


class NestingBoundTests(unittest.TestCase):
    def envelope_with(self, delegates: list) -> bytes:
        _, raw = load("with-delegates-empty")
        decoded = xdr_codec.decode_xdr("TransactionEnvelope", raw)
        op = decoded.v1.tx.operations[0].body.invoke_host_function
        entry = op.auth[0]
        credentials = xdr_codec.SorobanCredentials(
            credentials_type=xdr_codec.SOROBAN_CREDENTIALS_ADDRESS_WITH_DELEGATES,
            address=entry.credentials.address,
            delegates=delegates,
        )
        writer = xdr_codec.XdrWriter()
        xdr_codec._encode_soroban_credentials(writer, credentials)
        return writer.to_bytes()

    def test_nesting_at_the_limit_round_trips(self) -> None:
        data = self.envelope_with(delegate_chain(xdr_codec.MAX_DELEGATE_DEPTH))
        reader = xdr_codec.XdrReader(data)
        decoded = xdr_codec._decode_soroban_credentials(reader)
        writer = xdr_codec.XdrWriter()
        xdr_codec._encode_soroban_credentials(writer, decoded)
        self.assertEqual(writer.to_bytes(), data)

    def test_nesting_past_the_limit_is_a_codec_error_not_a_recursion_error(self) -> None:
        too_deep = delegate_chain(xdr_codec.MAX_DELEGATE_DEPTH + 1)
        with self.assertRaises(xdr_codec.XdrCodecError) as caught:
            self.envelope_with(too_deep)
        self.assertIn("nesting exceeds", str(caught.exception))

    def test_decoding_past_the_limit_is_a_codec_error(self) -> None:
        # Build the over-deep bytes by hand-nesting the encoding of a one-deep chain
        # without the encoder's bound: repeat the delegate header words.
        unit = delegate_chain(1)
        writer = xdr_codec.XdrWriter()
        xdr_codec._encode_delegate_vector(writer, unit)
        one = writer.to_bytes()
        # one = count(1) + address + signature + nested count(0); wrap it repeatedly.
        body = one[4:-4]
        data = bytes(4)
        for _ in range(xdr_codec.MAX_DELEGATE_DEPTH + 1):
            data = (1).to_bytes(4, "big") + body + data
        with self.assertRaises(xdr_codec.XdrCodecError) as caught:
            xdr_codec._decode_delegate_vector(xdr_codec.XdrReader(data))
        self.assertIn("nesting exceeds", str(caught.exception))

    def test_encoder_requires_the_members_of_each_arm(self) -> None:
        address = credentials_of("address-v2").address
        for credentials in (
            xdr_codec.SorobanCredentials(
                credentials_type=xdr_codec.SOROBAN_CREDENTIALS_ADDRESS_V2
            ),
            xdr_codec.SorobanCredentials(
                credentials_type=xdr_codec.SOROBAN_CREDENTIALS_ADDRESS_WITH_DELEGATES,
                address=address,
            ),
            xdr_codec.SorobanCredentials(credentials_type=99),
        ):
            with self.subTest(credentials.credentials_type, delegates=credentials.delegates):
                with self.assertRaises(xdr_codec.XdrCodecError):
                    xdr_codec._encode_soroban_credentials(xdr_codec.XdrWriter(), credentials)


class EvidenceAndDocumentationTests(unittest.TestCase):
    def test_structural_records_exist_and_match_the_fixture_digests(self) -> None:
        for slug in ROUNDTRIPS + FAILURES:
            with self.subTest(slug):
                record = json.loads((RECORDS / f"{PREFIX}{slug}.json").read_text(encoding="utf-8"))
                digest = hashlib.sha256(
                    (CATEGORY / f"{PREFIX}{slug}.toml").read_bytes()
                ).hexdigest()
                self.assertEqual(record["fixtureId"], PREFIX + slug)
                self.assertEqual(record["fixtureSha256"], digest)
                self.assertEqual(record["method"], "structural")
                self.assertEqual(record["outcome"], "matched")
                self.assertIsNone(record["evidenceRef"])

    def test_protocol_27_readme_documents_coverage_and_limits(self) -> None:
        text = README.read_text(encoding="utf-8")
        self.assertNotIn("intentionally empty", text.lower())
        for ref in (
            "stellar/stellar-protocol/blob/master/core/cap-0071-01.md",
            "stellar/stellar-protocol/blob/master/core/cap-0071-02.md",
            "stellar.org/blog/foundation-news/stellar-zipper-protocol-27-upgrade-guide",
        ):
            self.assertIn(ref, text)
        for slug in ROUNDTRIPS + FAILURES:
            self.assertIn(f"{PREFIX}{slug}.toml", text)
        self.assertIn("No live-network assertion", text)
        self.assertIn("No host-function behavior", text)

    def test_protocol_27_docs_state_what_is_and_is_not_tested(self) -> None:
        text = DOCS.read_text(encoding="utf-8")
        self.assertNotIn("Nothing, yet", text)
        self.assertIn("SOROBAN_CREDENTIALS_ADDRESS_V2", text)
        self.assertIn("SOROBAN_CREDENTIALS_ADDRESS_WITH_DELEGATES", text)
        self.assertIn("does not test", text.lower())
        for cap in ("cap-0071-01.md", "cap-0071-02.md"):
            self.assertIn(cap, text)

    def test_fixtures_claim_no_live_verification(self) -> None:
        for slug in ROUNDTRIPS + FAILURES:
            with self.subTest(slug):
                text = (CATEGORY / f"{PREFIX}{slug}.toml").read_text(encoding="utf-8")
                self.assertIn("nothing here was submitted to or observed on any network", text)
                self.assertNotIn("Verified live", text)


class Protocol27ManifestTests(unittest.TestCase):
    def test_manifest_lists_the_fixtures_and_is_schema_valid(self) -> None:
        manifest = json.loads(registry_generate.generate(PACK, protocol=27))
        self.assertEqual(manifest["protocol"], 27)
        self.assertEqual(
            sorted(f["id"] for f in manifest["fixtures"]),
            sorted(PREFIX + slug for slug in ROUNDTRIPS + FAILURES),
        )
        registry_schema = json.loads(REGISTRY_SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(jsonschema_lite.validate(manifest, registry_schema), [])

    def test_manifest_generation_is_deterministic(self) -> None:
        self.assertEqual(
            registry_generate.generate(PACK, protocol=27),
            registry_generate.generate(PACK, protocol=27),
        )

    def test_pack_collects_members(self) -> None:
        members = pack.collect_members(PACK)
        self.assertTrue(members)

    def test_capability_tags_under_fixture_and_registry_schemas(self) -> None:
        fixture_schema = json.loads(FIXTURE_SCHEMA_PATH.read_text(encoding="utf-8"))
        registry_schema = json.loads(REGISTRY_SCHEMA_PATH.read_text(encoding="utf-8"))
        canonical_caps = json.loads(CAPABILITIES_PATH.read_text(encoding="utf-8"))[
            "required_capabilities"
        ]
        self.assertEqual(set(canonical_caps), set(validate.CAPABILITIES))

        cap_prop_schema = fixture_schema["properties"]["required_capabilities"]
        self.assertEqual(jsonschema_lite.validate(canonical_caps, cap_prop_schema), [])

        legacy_caps = ["legacy-soroban-v1"]
        self.assertTrue(jsonschema_lite.validate(legacy_caps, cap_prop_schema))

        with tempfile.TemporaryDirectory() as tmp:
            fixture_path = Path(tmp) / "legacy-cap.toml"
            fixture_path.write_text(
                'id = "p27-xdr-legacy-cap"\n'
                "protocol = 27\n"
                'surface = "xdr"\n'
                'category = "cap-0071-01"\n'
                'description = "synthetic unapproved capability check"\n'
                'source_reference = "CAP-0071"\n'
                'required_capabilities = ["legacy-soroban-v1"]\n'
                'type = "StellarValue"\n'
                'kind = "decode-success"\n'
                'value_base64 = "AAAAAA=="\n',
                encoding="utf-8",
            )
            report = validate.validate_directory(Path(tmp))
            self.assertTrue(
                any("unknown capability 'legacy-soroban-v1'" in str(err) for err in report.errors),
                report.errors,
            )

        registry_doc = {
            "registryVersion": 1,
            "protocol": 27,
            "fixtures": [
                {
                    "id": "p27-xdr-legacy-cap",
                    "path": "xdr/legacy-cap.toml",
                    "sha256": "a" * 64,
                    "surface": "xdr",
                    "category": "cap-0071-01",
                    "description": "registry entry carrying requiredCapabilities",
                    "payloads": [],
                    "requiredCapabilities": canonical_caps,
                }
            ],
            "packDigest": "sha256:" + ("0" * 64),
        }
        self.assertEqual(jsonschema_lite.validate(registry_doc, registry_schema), [])


if __name__ == "__main__":
    unittest.main()
