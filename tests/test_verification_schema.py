"""Tests for schemas/verification-v1.schema.json (F-015, CF-04 section 3).

Stdlib only: the CI `validate` job runs `unittest discover` on a bare
interpreter with no third-party installs, so this file mirrors the schema
with plain predicates instead of importing a validator.

Two ``evidenceRef`` rules are repository contracts the JSON Schema cannot
express (Windows reserved names, control characters); they are mirrored here
via ``portable_names.check_path`` and a category scan so this file and
``validate.py`` cannot drift.

Run with: python3 -m unittest discover tests
"""

from __future__ import annotations

import copy
import json
import re
import sys
import unicodedata
import unittest
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.validate import portable_names

SCHEMA = json.loads((REPO_ROOT / "schemas" / "verification-v1.schema.json").read_text())

_SHA = re.compile(r"^[0-9a-f]{64}$")
_HOST = re.compile(r"^[^/:?#@]+$")
_CHECKED_AT = re.compile(SCHEMA["properties"]["checkedAt"]["pattern"])
_METHODS = ("structural", "source-checked", "live-read-only", "live-simulation")
_LIVE = ("live-read-only", "live-simulation")
_OUTCOMES = ("matched", "mismatched")
_TOP_FIELDS = set(SCHEMA["properties"])

# What the mirror checks raise: failed asserts, absent keys, unparsable values.
_VIOLATION = (AssertionError, KeyError, ValueError)


def check_evidence_ref(ref: str) -> None:
    """Mirror of validate.py's evidenceRef rules; raises on violation.

    Beyond the schema's ``minLength: 1``: a non-empty relative path with no
    empty/``.``/``..`` segments, no control or invisible characters, and every
    segment portable to Windows (``portable_names.check_path``).
    """
    assert isinstance(ref, str) and ref, "evidenceRef must be a non-empty string"
    for character in ref:
        # Cc covers C0/C1 controls (including tab, LF, CR, NUL); Cf covers
        # bidi controls, zero-width characters and the BOM.
        category = unicodedata.category(character)
        assert category not in ("Cc", "Cf"), (
            f"evidenceRef must not contain control or invisible characters: U+{ord(character):04X}"
        )
    assert not ref.startswith("/") and "\\" not in ref, (
        "evidenceRef must be a relative path inside the repository"
    )
    parts = ref.split("/")
    assert not any(part in ("", ".", "..") for part in parts), (
        "evidenceRef must not contain empty, '.' or '..' path segments"
    )
    portable_names.check_path(ref)


def check_record(record: dict) -> None:
    """Mirror of verification-v1.schema.json; raises AssertionError on violation."""
    assert set(record) <= _TOP_FIELDS, f"undeclared: {set(record) - _TOP_FIELDS}"
    assert record["verificationVersion"] == 1
    assert isinstance(record["fixtureId"], str) and record["fixtureId"]
    assert _SHA.match(record["fixtureSha256"]), "fixtureSha256 must be 64 lowercase hex"
    assert record["method"] in _METHODS
    assert _CHECKED_AT.fullmatch(record["checkedAt"]), "checkedAt must be RFC 3339 UTC"
    datetime.strptime(record["checkedAt"].split(".")[0].rstrip("Z"), "%Y-%m-%dT%H:%M:%S")
    verifier = record["verifier"]
    assert isinstance(verifier.get("name"), str) and verifier["name"]
    assert isinstance(verifier.get("version"), str) and verifier["version"]
    assert set(verifier) <= {"name", "version"}
    assert record["outcome"] in _OUTCOMES
    network = record.get("network")
    if network is not None:
        assert set(network) <= {"name", "passphrase", "observedProtocol"}
        assert isinstance(network.get("name"), str) and network["name"]
        assert isinstance(network.get("passphrase"), str) and network["passphrase"]
        assert isinstance(network.get("observedProtocol"), int)
        assert network["observedProtocol"] >= 0
    host = record.get("endpointHost")
    if host is not None:
        assert isinstance(host, str) and _HOST.match(host), "bare hostname only"
    ref = record.get("evidenceRef")
    if ref is not None:
        check_evidence_ref(ref)
    if record["method"] in _LIVE:
        assert isinstance(network, dict), "live methods require network"
        assert isinstance(host, str), "live methods require endpointHost"


LIVE_RECORD = {
    "verificationVersion": 1,
    "fixtureId": "p29-rpc-obs-latest-ledger",
    "fixtureSha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "method": "live-read-only",
    "checkedAt": "2026-10-10T04:00:00Z",
    "verifier": {"name": "protocol-canary", "version": "0.3.0"},
    "outcome": "matched",
    "network": {
        "name": "testnet",
        "passphrase": "Test SDF Network ; September 2015",
        "observedProtocol": 29,
    },
    "endpointHost": "horizon-testnet.stellar.org",
    "evidenceRef": "protocol-29/rpc/p29-rpc-latest-ledger.toml",
}

OFFLINE_RECORD = {
    "verificationVersion": 1,
    "fixtureId": "p28-xdr-cap85-external-ref-roundtrip",
    "fixtureSha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "method": "structural",
    "checkedAt": "2026-10-10T04:00:00Z",
    "verifier": {"name": "protocol-canary", "version": "0.3.0"},
    "outcome": "matched",
    "network": None,
}


class VerificationSchemaTest(unittest.TestCase):
    def test_live_record_validates(self) -> None:
        check_record(LIVE_RECORD)

    def test_offline_record_with_null_network_validates(self) -> None:
        check_record(OFFLINE_RECORD)

    def test_offline_record_with_omitted_network_validates(self) -> None:
        record = copy.deepcopy(OFFLINE_RECORD)
        del record["network"]
        check_record(record)

    def test_live_missing_network_fails(self) -> None:
        record = copy.deepcopy(LIVE_RECORD)
        del record["network"]
        with self.assertRaises(_VIOLATION):
            check_record(record)

    def test_live_missing_endpoint_host_fails(self) -> None:
        record = copy.deepcopy(LIVE_RECORD)
        del record["endpointHost"]
        with self.assertRaises(_VIOLATION):
            check_record(record)

    def test_live_null_network_fails(self) -> None:
        record = copy.deepcopy(LIVE_RECORD)
        record["network"] = None
        with self.assertRaises(_VIOLATION):
            check_record(record)

    def test_live_null_endpoint_host_fails(self) -> None:
        record = copy.deepcopy(LIVE_RECORD)
        record["endpointHost"] = None
        with self.assertRaises(_VIOLATION):
            check_record(record)

    def test_non_utc_and_malformed_checked_at_fail(self) -> None:
        for bad in (
            "2026-10-10",
            "2026-10-10 04:00:00Z",
            "2026-10-10T04:00:00",
            "2026-10-10T04:00:00+00:00",
            "2026-10-10T04:00:00+02:00",
            "2026-10-10T04:00:00z",
            "2026-13-10T04:00:00Z",
            "2026-10-10T25:00:00Z",
            "2026-10-10T04:00:00Z\n",
        ):
            with self.subTest(checkedAt=bad):
                record = copy.deepcopy(LIVE_RECORD)
                record["checkedAt"] = bad
                with self.assertRaises(_VIOLATION):
                    check_record(record)

    def test_utc_checked_at_with_fractional_seconds_validates(self) -> None:
        record = copy.deepcopy(LIVE_RECORD)
        record["checkedAt"] = "2026-10-10T04:00:00.123Z"
        check_record(record)

    def test_undeclared_property_rejected(self) -> None:
        record = copy.deepcopy(LIVE_RECORD)
        record["surprise"] = 1
        with self.assertRaises(_VIOLATION):
            check_record(record)

    def test_bad_sha_and_version_rejected(self) -> None:
        record = copy.deepcopy(LIVE_RECORD)
        record["fixtureSha256"] = "XYZ"
        with self.assertRaises(_VIOLATION):
            check_record(record)
        record = copy.deepcopy(LIVE_RECORD)
        record["verificationVersion"] = 2
        with self.assertRaises(_VIOLATION):
            check_record(record)

    def test_missing_required_top_level_fields_fail(self) -> None:
        for field in (
            "verificationVersion",
            "fixtureId",
            "fixtureSha256",
            "method",
            "checkedAt",
            "verifier",
            "outcome",
        ):
            with self.subTest(missing=field):
                record = copy.deepcopy(OFFLINE_RECORD)
                del record[field]
                with self.assertRaises(_VIOLATION):
                    check_record(record)

    def test_empty_fixture_id_and_invalid_sha_boundaries_fail(self) -> None:
        record = copy.deepcopy(OFFLINE_RECORD)
        record["fixtureId"] = ""
        with self.assertRaises(_VIOLATION):
            check_record(record)

        for bad_sha in ("a" * 63, "a" * 65, "A" * 64, "g" * 64):
            with self.subTest(fixtureSha256=bad_sha):
                record = copy.deepcopy(OFFLINE_RECORD)
                record["fixtureSha256"] = bad_sha
                with self.assertRaises(_VIOLATION):
                    check_record(record)

    def test_invalid_method_and_outcome_fail(self) -> None:
        for bad_method in ("", "live", "offline", "source_checked"):
            with self.subTest(method=bad_method):
                record = copy.deepcopy(LIVE_RECORD)
                record["method"] = bad_method
                with self.assertRaises(_VIOLATION):
                    check_record(record)

        for bad_outcome in ("", "passed", "failed", "unknown"):
            with self.subTest(outcome=bad_outcome):
                record = copy.deepcopy(LIVE_RECORD)
                record["outcome"] = bad_outcome
                with self.assertRaises(_VIOLATION):
                    check_record(record)

    def test_live_simulation_requires_network_and_endpoint_host(self) -> None:
        for field in ("network", "endpointHost"):
            for value in (None, "REMOVE"):
                with self.subTest(field=field, value=value):
                    record = copy.deepcopy(LIVE_RECORD)
                    record["method"] = "live-simulation"
                    if value == "REMOVE":
                        del record[field]
                    else:
                        record[field] = value
                    with self.assertRaises(_VIOLATION):
                        check_record(record)

    def test_invalid_verifier_fails(self) -> None:
        for field in ("name", "version"):
            with self.subTest(missing=field):
                record = copy.deepcopy(OFFLINE_RECORD)
                del record["verifier"][field]
                with self.assertRaises(_VIOLATION):
                    check_record(record)

            with self.subTest(empty=field):
                record = copy.deepcopy(OFFLINE_RECORD)
                record["verifier"][field] = ""
                with self.assertRaises(_VIOLATION):
                    check_record(record)

        record = copy.deepcopy(OFFLINE_RECORD)
        record["verifier"]["extra"] = "unexpected"
        with self.assertRaises(_VIOLATION):
            check_record(record)

    def test_invalid_network_fails(self) -> None:
        for field in ("name", "passphrase", "observedProtocol"):
            with self.subTest(missing=field):
                record = copy.deepcopy(LIVE_RECORD)
                del record["network"][field]
                with self.assertRaises(_VIOLATION):
                    check_record(record)

        for field in ("name", "passphrase"):
            with self.subTest(empty=field):
                record = copy.deepcopy(LIVE_RECORD)
                record["network"][field] = ""
                with self.assertRaises(_VIOLATION):
                    check_record(record)

        for bad_proto in (-1, "29", 29.5):
            with self.subTest(observedProtocol=bad_proto):
                record = copy.deepcopy(LIVE_RECORD)
                record["network"]["observedProtocol"] = bad_proto
                with self.assertRaises(_VIOLATION):
                    check_record(record)

        record = copy.deepcopy(LIVE_RECORD)
        record["network"]["extra"] = "unexpected"
        with self.assertRaises(_VIOLATION):
            check_record(record)

    def test_invalid_endpoint_host_and_evidence_ref_fail(self) -> None:
        for bad_host in (
            "",
            "https://horizon-testnet.stellar.org",
            "horizon-testnet.stellar.org:443",
            "horizon-testnet.stellar.org/ledgers",
            "user@horizon-testnet.stellar.org",
            "horizon-testnet.stellar.org?foo=bar",
            "horizon-testnet.stellar.org#frag",
        ):
            with self.subTest(endpointHost=bad_host):
                record = copy.deepcopy(LIVE_RECORD)
                record["endpointHost"] = bad_host
                with self.assertRaises(_VIOLATION):
                    check_record(record)

        record = copy.deepcopy(LIVE_RECORD)
        record["evidenceRef"] = ""
        with self.assertRaises(_VIOLATION):
            check_record(record)

    def test_evidence_ref_must_be_a_portable_relative_path(self) -> None:
        # Shape rules the validator enforces (absolute, backslash, empty/dot
        # segments) plus the portable-name and control-character contracts.
        for bad in (
            "/etc/passwd",
            "../outside.json",
            "a/../b.json",
            "a\\b.json",
            "a//b.json",
            "con.json",
            "AUX.v2.json",
            "captures/lpt1/req.json",
            "bad./x.json",
            "trailing /x.json".replace(" ", "") + " ",
            "a:b.json",
            "a?b.json",
            "a*b.json",
            "a\x01b.json",
            "a\nb.json",
            "a\tb.json",
            "a‮b.json",
            "a​b.json",
            "﻿capture.json",
        ):
            with self.subTest(evidenceRef=bad):
                with self.assertRaises(_VIOLATION):
                    check_record(dict(LIVE_RECORD, evidenceRef=bad))

        for good in (
            "protocol-29/rpc/p29-rpc-latest-ledger.toml",
            "protocol-28/evidence/records/p28-xdr-a.json",
            "captures/get-version-info.json",
            "console.toml",
            "p28-xdr-con.toml",
            "lpt10.toml",
        ):
            with self.subTest(evidenceRef=good):
                check_record(dict(LIVE_RECORD, evidenceRef=good))

    def test_evidence_ref_null_and_omitted_still_validate(self) -> None:
        record = copy.deepcopy(LIVE_RECORD)
        record["evidenceRef"] = None
        check_record(record)
        record = copy.deepcopy(LIVE_RECORD)
        del record["evidenceRef"]
        check_record(record)


if __name__ == "__main__":
    unittest.main()
