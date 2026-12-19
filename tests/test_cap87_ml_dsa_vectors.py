"""Structural, length, negative-control, and secret-hygiene checks for CAP-87 ML-DSA vectors."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VECTOR_DIR = ROOT / "tests" / "vectors" / "cap-0087"

EXPECTED_SETS = {
    "ml-dsa-44.json": ("ML-DSA-44", 1312, 2420),
    "ml-dsa-65.json": ("ML-DSA-65", 1952, 3309),
    "ml-dsa-87.json": ("ML-DSA-87", 2592, 4627),
}

FORBIDDEN_KEY_SUBSTRINGS = ("seed", "secret", "private", "signing", "expanded")


def validate_corpus_data(data: dict, expected_alg: str, pk_bytes: int, sig_bytes: int) -> None:
    if data.get("schemaVersion") != 1:
        raise ValueError(f"unexpected schemaVersion: {data.get('schemaVersion')}")
    if data.get("algorithm") != expected_alg or data.get("parameterSet") != expected_alg:
        raise ValueError(f"unexpected algorithm/parameterSet for {expected_alg}")
    if data.get("publicKeyBytes") != pk_bytes or data.get("signatureBytes") != sig_bytes:
        raise ValueError(f"unexpected declared key/sig sizes for {expected_alg}")
    if not str(data.get("sourceReference", "")).startswith("https://"):
        raise ValueError("missing https sourceReference")

    vectors = data.get("vectors")
    if not isinstance(vectors, list) or len(vectors) != 9:
        raise ValueError(f"expected 9 vectors, got {type(vectors)} len={len(vectors or [])}")

    valid_count = 0
    invalid_count = 0
    by_id = {}
    for entry in vectors:
        for key in entry:
            lowered = key.lower()
            if any(bad in lowered for bad in FORBIDDEN_KEY_SUBSTRINGS):
                raise ValueError(f"forbidden secret-related key in vector: {key}")

        vid = entry["id"]
        by_id[vid] = entry
        msg = bytes.fromhex(entry["messageHex"])
        ctx = bytes.fromhex(entry["contextHex"])
        sig = bytes.fromhex(entry["signatureHex"])
        pk = bytes.fromhex(entry["publicKeyHex"])

        if len(pk) != pk_bytes:
            raise ValueError(f"{vid}: expected {pk_bytes} pk bytes, got {len(pk)}")
        if len(sig) != sig_bytes:
            raise ValueError(f"{vid}: expected {sig_bytes} sig bytes, got {len(sig)}")
        if not msg and not vid.endswith("-valid-empty-message"):
            raise ValueError(f"{vid}: only the empty-message vector may have empty messageHex")
        if entry["expectedValid"]:
            valid_count += 1
            if len(ctx) > 255:
                raise ValueError(f"{vid}: valid vector has context > 255 bytes")
        else:
            invalid_count += 1

    if valid_count != 4 or invalid_count != 5:
        raise ValueError(f"expected 4 valid and 5 negative cases, got {valid_count}/{invalid_count}")

    prefix = expected_alg.lower()
    base = by_id[f"{prefix}-valid-context"]
    if len(bytes.fromhex(by_id[f"{prefix}-valid-empty-context"]["contextHex"])) != 0:
        raise ValueError("valid-empty-context must have 0-byte context")
    empty_message = by_id[f"{prefix}-valid-empty-message"]
    if empty_message["messageHex"] != "" or not empty_message["expectedValid"]:
        raise ValueError("valid-empty-message must be a valid vector with empty messageHex")
    if empty_message["contextHex"] != base["contextHex"]:
        raise ValueError("valid-empty-message must reuse the valid-context context")
    if empty_message["signatureHex"] == base["signatureHex"]:
        raise ValueError("valid-empty-message signature must differ from valid-context")
    if len(bytes.fromhex(by_id[f"{prefix}-valid-max-context"]["contextHex"])) != 255:
        raise ValueError("valid-max-context must have 255-byte context")
    if len(bytes.fromhex(by_id[f"{prefix}-context-too-long"]["contextHex"])) != 256:
        raise ValueError("context-too-long must have 256-byte context")
    if by_id[f"{prefix}-wrong-message"]["messageHex"] == base["messageHex"]:
        raise ValueError("wrong-message must differ from valid-context message")
    if by_id[f"{prefix}-wrong-context"]["contextHex"] == base["contextHex"]:
        raise ValueError("wrong-context must differ from valid-context context")
    if by_id[f"{prefix}-wrong-public-key"]["publicKeyHex"] == base["publicKeyHex"]:
        raise ValueError("wrong-public-key must differ from valid-context publicKey")
    if by_id[f"{prefix}-corrupted-signature"]["signatureHex"] == base["signatureHex"]:
        raise ValueError("corrupted-signature must differ from valid-context signature")


class Cap87MlDsaVectorTests(unittest.TestCase):
    def test_all_three_parameter_sets_present_and_well_formed(self) -> None:
        for filename, (alg, pk_bytes, sig_bytes) in EXPECTED_SETS.items():
            path = VECTOR_DIR / filename
            self.assertTrue(path.is_file(), f"missing {path}")
            raw_text = path.read_text(encoding="utf-8")
            self.assertNotIn("ML_DSA_VECTOR_SEED_HEX", raw_text)
            data = json.loads(raw_text)
            for key in data:
                self.assertFalse(
                    any(bad in key.lower() for bad in FORBIDDEN_KEY_SUBSTRINGS),
                    f"forbidden top-level key {key}",
                )
            validate_corpus_data(data, alg, pk_bytes, sig_bytes)

    def test_rejects_malformed_lengths_and_oversized_valid_context(self) -> None:
        sample = json.loads((VECTOR_DIR / "ml-dsa-44.json").read_text(encoding="utf-8"))
        sample["vectors"][0]["publicKeyHex"] = "00" * 1311
        with self.assertRaisesRegex(ValueError, "1312 pk bytes"):
            validate_corpus_data(sample, "ML-DSA-44", 1312, 2420)

        sample = json.loads((VECTOR_DIR / "ml-dsa-44.json").read_text(encoding="utf-8"))
        sample["vectors"][0]["signatureHex"] = "00" * 2419
        with self.assertRaisesRegex(ValueError, "2420 sig bytes"):
            validate_corpus_data(sample, "ML-DSA-44", 1312, 2420)

        sample = json.loads((VECTOR_DIR / "ml-dsa-44.json").read_text(encoding="utf-8"))
        sample["vectors"][0]["contextHex"] = "ab" * 256
        with self.assertRaisesRegex(ValueError, "context > 255"):
            validate_corpus_data(sample, "ML-DSA-44", 1312, 2420)
