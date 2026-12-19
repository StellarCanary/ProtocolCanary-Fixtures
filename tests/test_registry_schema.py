"""Tests for schemas/registry-v1.schema.json (F-002, CF-02 section 3).

Stdlib only: the CI `validate` job runs `unittest discover` on a bare
interpreter with no third-party installs, so this file mirrors the schema
with plain predicates instead of importing a validator.

Run with: python3 -m unittest discover tests
"""
from __future__ import annotations

import copy
import json
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((REPO_ROOT / "schemas" / "registry-v1.schema.json").read_text())

_SHA = re.compile(r"^[0-9a-f]{64}$")
_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
_SURFACES = ("xdr", "rpc", "soroban")
_SOURCE_REF = re.compile(r"^(CAP-[0-9]{4}|https://[^\s/?#@]+/[^\s]+)$")
_CAPABILITIES = json.loads(
    (REPO_ROOT / "tests" / "fixtures" / "capabilities.json").read_text()
)["required_capabilities"]
_CAPABILITY_SET = frozenset(_CAPABILITIES)
_TOP_FIELDS = set(SCHEMA["properties"])
_ENTRY_FIELDS = set(SCHEMA["properties"]["fixtures"]["items"]["properties"])
_PAYLOAD_FIELDS = {"path", "sha256"}


# What the mirror checks raise: failed asserts, absent keys, unparsable values.
_VIOLATION = (AssertionError, KeyError, ValueError)


def check_manifest(record: dict) -> None:
    """Mirror of registry-v1.schema.json; raises AssertionError on violation."""
    assert set(record) <= _TOP_FIELDS, f"undeclared: {set(record) - _TOP_FIELDS}"
    assert record["registryVersion"] == 1
    assert isinstance(record["protocol"], int) and record["protocol"] >= 0, (
        "protocol must be a non-negative integer"
    )
    assert isinstance(record["fixtures"], list) and record["fixtures"], (
        "fixtures must be a non-empty array"
    )
    seen_ids: set[str] = set()
    for entry in record["fixtures"]:
        assert set(entry) <= _ENTRY_FIELDS, f"undeclared: {set(entry) - _ENTRY_FIELDS}"
        assert isinstance(entry.get("id"), str) and entry["id"]
        fid = entry["id"]
        assert fid not in seen_ids, f"duplicate fixture id: {fid}"
        seen_ids.add(fid)
        assert isinstance(entry.get("path"), str) and entry["path"].endswith(".toml"), (
            "fixture path must end in .toml"
        )
        assert _SHA.match(entry.get("sha256", "")), "sha256 must be 64 lowercase hex"
        assert entry.get("surface") in _SURFACES, f"unsupported surface: {entry.get('surface')}"
        assert isinstance(entry.get("category"), str) and entry["category"]
        assert isinstance(entry.get("description"), str) and entry["description"]
        assert isinstance(entry.get("payloads"), list)
        for payload in entry["payloads"]:
            assert set(payload) <= _PAYLOAD_FIELDS
            assert isinstance(payload.get("path"), str) and payload["path"]
            assert _SHA.match(payload.get("sha256", ""))
        if "sourceReference" in entry:
            ref = entry["sourceReference"]
            assert isinstance(ref, str) and ref, "sourceReference must be a non-empty string"
            assert len(ref) <= 2048, "sourceReference is too long"
            assert _SOURCE_REF.fullmatch(ref), (
                "sourceReference must be a CAP identifier or an absolute https URL"
            )
        if "requiredCapabilities" in entry:
            assert isinstance(entry["requiredCapabilities"], list)
            for capability in entry["requiredCapabilities"]:
                assert capability in _CAPABILITY_SET, (
                    f"unknown capability: {capability!r}"
                )
    assert _DIGEST.match(record.get("packDigest", "")), "packDigest must be sha256:<64hex>"


SHA = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

MANIFEST = {
    "registryVersion": 1,
    "protocol": 28,
    "fixtures": [
        {
            "id": "p28-xdr-cap85-external-ref-roundtrip",
            "path": "protocol-28/xdr/cap-0085/p28-xdr-cap85-external-ref-roundtrip.toml",
            "sha256": SHA,
            "surface": "xdr",
            "category": "cap-0085",
            "description": "CAP-0085 round-trip fixture",
            "payloads": [{"path": "payloads/a.bin", "sha256": SHA}],
            "sourceReference": "https://github.com/stellar/stellar-protocol/blob/master/core/cap-0085.md",
            "requiredCapabilities": ["stellar-sdk-dependency"],
        }
    ],
    "packDigest": f"sha256:{SHA}",
}


class RegistrySchemaTest(unittest.TestCase):
    def test_conforming_manifest_validates(self) -> None:
        check_manifest(MANIFEST)

    def test_optional_fields_may_be_omitted(self) -> None:
        record = copy.deepcopy(MANIFEST)
        del record["fixtures"][0]["sourceReference"]
        del record["fixtures"][0]["requiredCapabilities"]
        check_manifest(record)

    def test_bad_digest_rejected(self) -> None:
        record = copy.deepcopy(MANIFEST)
        record["packDigest"] = SHA
        with self.assertRaises(_VIOLATION):
            check_manifest(record)

    def test_missing_required_field_rejected(self) -> None:
        record = copy.deepcopy(MANIFEST)
        del record["fixtures"]
        with self.assertRaises(_VIOLATION):
            check_manifest(record)

    def test_unsupported_version_rejected(self) -> None:
        record = copy.deepcopy(MANIFEST)
        record["registryVersion"] = 2
        with self.assertRaises(_VIOLATION):
            check_manifest(record)

    def test_undeclared_property_rejected(self) -> None:
        record = copy.deepcopy(MANIFEST)
        record["fixtures"][0]["bogus"] = 1
        with self.assertRaises(_VIOLATION):
            check_manifest(record)

    def test_invalid_registry_vectors_name_the_failed_rule(self) -> None:
        cases = (
            ("negative protocol", lambda record: record.update(protocol=-1), "protocol must"),
            ("empty fixture list", lambda record: record.update(fixtures=[]), "non-empty array"),
            (
                "non-toml fixture path",
                lambda record: record["fixtures"][0].update(path="xdr/a.bin"),
                "fixture path must end in .toml",
            ),
        )
        for label, mutate, expected in cases:
            with self.subTest(label=label):
                record = copy.deepcopy(MANIFEST)
                mutate(record)
                with self.assertRaisesRegex(AssertionError, expected):
                    check_manifest(record)

    def test_invalid_surface_enum_rejected(self) -> None:
        """Unsupported surface types are rejected."""
        record = copy.deepcopy(MANIFEST)
        record["fixtures"][0]["surface"] = "unsupported_surface"
        with self.assertRaisesRegex(AssertionError, "unsupported surface"):
            check_manifest(record)

    def test_duplicate_fixture_ids_rejected(self) -> None:
        """Duplicate fixture IDs across entries are rejected."""
        record = copy.deepcopy(MANIFEST)
        dup = copy.deepcopy(record["fixtures"][0])
        dup["category"] = "different-category"
        record["fixtures"].append(dup)
        with self.assertRaisesRegex(AssertionError, "duplicate fixture id"):
            check_manifest(record)

    def test_source_reference_accepts_cap_and_https_urls(self) -> None:
        for ref in (
            "CAP-0083",
            "https://github.com/stellar/stellar-protocol/blob/main/core/cap-0083.md",
        ):
            with self.subTest(ref=ref):
                record = copy.deepcopy(MANIFEST)
                record["fixtures"][0]["sourceReference"] = ref
                check_manifest(record)

    def test_invalid_source_references_rejected(self) -> None:
        for ref in (
            "",
            "CAP-83",
            "cap-0083",
            "http://example.org/cap.md",
            "https://",
            "https://example.org",
            "https://example.org/a b",
            "https://example.org/" + "a" * 2040,
            42,
        ):
            with self.subTest(ref=ref):
                record = copy.deepcopy(MANIFEST)
                record["fixtures"][0]["sourceReference"] = ref
                with self.assertRaises(_VIOLATION):
                    check_manifest(record)

    def test_required_capabilities_must_use_the_canonical_vocabulary(self) -> None:
        record = copy.deepcopy(MANIFEST)
        record["fixtures"][0]["requiredCapabilities"] = []
        check_manifest(record)
        record = copy.deepcopy(MANIFEST)
        record["fixtures"][0]["requiredCapabilities"] = list(_CAPABILITIES)
        check_manifest(record)
        for bad in (["not-a-capability"], [""], ["RPC-CLIENT"], [1], "rpc-client"):
            with self.subTest(value=bad):
                record = copy.deepcopy(MANIFEST)
                record["fixtures"][0]["requiredCapabilities"] = bad
                with self.assertRaises(_VIOLATION):
                    check_manifest(record)

    def test_schema_declares_the_tightened_constraints(self) -> None:
        properties = SCHEMA["properties"]["fixtures"]["items"]["properties"]
        self.assertEqual(properties["requiredCapabilities"]["items"]["enum"], _CAPABILITIES)
        self.assertEqual(properties["sourceReference"]["maxLength"], 2048)
        self.assertEqual(properties["sourceReference"]["pattern"], _SOURCE_REF.pattern)


if __name__ == "__main__":
    unittest.main()
