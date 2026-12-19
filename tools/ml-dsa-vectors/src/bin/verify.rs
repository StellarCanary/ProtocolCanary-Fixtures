//! Independently verify the public CAP-87 ML-DSA test vectors without
//! needing any signing key or seed.

use std::{env, fs, path::Path, path::PathBuf};

use ml_dsa::{
    EncodedSignature, EncodedVerifyingKey, MlDsa44, MlDsa65, MlDsa87, MlDsaParams, Signature,
    VerifyingKey,
};
use serde::Deserialize;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Corpus {
    schema_version: u32,
    algorithm: String,
    parameter_set: String,
    public_key_bytes: usize,
    signature_bytes: usize,
    source_reference: String,
    vectors: Vec<Vector>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Vector {
    id: String,
    message_hex: String,
    context_hex: String,
    signature_hex: String,
    public_key_hex: String,
    expected_valid: bool,
    rationale: String,
}

fn verify_vector<P: MlDsaParams>(
    algorithm: &str,
    expected_pk_bytes: usize,
    expected_sig_bytes: usize,
    vector: &Vector,
) -> Result<bool, String> {
    let message = hex::decode(&vector.message_hex)
        .map_err(|e| format!("{algorithm}/{}: invalid messageHex: {e}", vector.id))?;
    let context = hex::decode(&vector.context_hex)
        .map_err(|e| format!("{algorithm}/{}: invalid contextHex: {e}", vector.id))?;
    let pk_bytes = hex::decode(&vector.public_key_hex)
        .map_err(|e| format!("{algorithm}/{}: invalid publicKeyHex: {e}", vector.id))?;
    let sig_bytes = hex::decode(&vector.signature_hex)
        .map_err(|e| format!("{algorithm}/{}: invalid signatureHex: {e}", vector.id))?;

    if pk_bytes.len() != expected_pk_bytes {
        return Err(format!(
            "{algorithm}/{}: expected {expected_pk_bytes} public key bytes, got {}",
            vector.id,
            pk_bytes.len()
        ));
    }
    if sig_bytes.len() != expected_sig_bytes {
        return Err(format!(
            "{algorithm}/{}: expected {expected_sig_bytes} signature bytes, got {}",
            vector.id,
            sig_bytes.len()
        ));
    }

    let encoded_pk = EncodedVerifyingKey::<P>::try_from(pk_bytes.as_slice()).map_err(|_| {
        format!(
            "{algorithm}/{}: failed to frame encoded public key",
            vector.id
        )
    })?;
    let verifying_key = VerifyingKey::<P>::decode(&encoded_pk);

    let encoded_sig = EncodedSignature::<P>::try_from(sig_bytes.as_slice()).map_err(|_| {
        format!(
            "{algorithm}/{}: failed to frame encoded signature",
            vector.id
        )
    })?;
    let Some(signature) = Signature::<P>::decode(&encoded_sig) else {
        return Ok(false);
    };

    Ok(verifying_key.verify_with_context(&message, &context, &signature))
}

fn verify_corpus<P: MlDsaParams>(
    dir: &Path,
    filename: &str,
    expected_algorithm: &str,
    expected_pk_bytes: usize,
    expected_sig_bytes: usize,
) -> Result<usize, String> {
    let path = dir.join(filename);
    let raw =
        fs::read_to_string(&path).map_err(|e| format!("cannot read {}: {e}", path.display()))?;
    let corpus: Corpus =
        serde_json::from_str(&raw).map_err(|e| format!("cannot parse {}: {e}", path.display()))?;

    if corpus.schema_version != 1 {
        return Err(format!(
            "{filename}: unexpected schemaVersion {}",
            corpus.schema_version
        ));
    }
    if corpus.algorithm != expected_algorithm || corpus.parameter_set != expected_algorithm {
        return Err(format!("{filename}: unexpected algorithm/parameterSet"));
    }
    if corpus.public_key_bytes != expected_pk_bytes || corpus.signature_bytes != expected_sig_bytes
    {
        return Err(format!("{filename}: unexpected declared byte lengths"));
    }
    if corpus.source_reference.trim().is_empty() {
        return Err(format!("{filename}: missing sourceReference"));
    }
    if corpus.vectors.len() != 9 {
        return Err(format!(
            "{filename}: expected 9 vectors, got {}",
            corpus.vectors.len()
        ));
    }

    let mut valid_count = 0usize;
    let mut invalid_count = 0usize;
    for vector in &corpus.vectors {
        if vector.rationale.trim().is_empty() {
            return Err(format!("{filename}/{}: missing rationale", vector.id));
        }
        let verified = verify_vector::<P>(
            expected_algorithm,
            expected_pk_bytes,
            expected_sig_bytes,
            vector,
        )?;
        if verified != vector.expected_valid {
            return Err(format!(
                "{filename}/{}: expectedValid={} but independent verification returned {verified}",
                vector.id, vector.expected_valid
            ));
        }
        if verified {
            valid_count += 1;
        } else {
            invalid_count += 1;
        }
    }

    if valid_count != 4 || invalid_count != 5 {
        return Err(format!(
            "{filename}: expected 4 valid and 5 invalid vectors, got {valid_count} valid and {invalid_count} invalid"
        ));
    }

    println!(
        "verified {}: {} cases ({} valid, {} negative), pk={}B, sig={}B",
        filename,
        corpus.vectors.len(),
        valid_count,
        invalid_count,
        expected_pk_bytes,
        expected_sig_bytes
    );
    Ok(corpus.vectors.len())
}

fn run() -> Result<(), String> {
    let dir = env::args_os()
        .nth(1)
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("tests/vectors/cap-0087"));

    let total = verify_corpus::<MlDsa44>(&dir, "ml-dsa-44.json", "ML-DSA-44", 1312, 2420)?
        + verify_corpus::<MlDsa65>(&dir, "ml-dsa-65.json", "ML-DSA-65", 1952, 3309)?
        + verify_corpus::<MlDsa87>(&dir, "ml-dsa-87.json", "ML-DSA-87", 2592, 4627)?;

    println!("OK: independently verified {total} CAP-87 ML-DSA vectors without signing seed");
    Ok(())
}

fn main() {
    if let Err(error) = run() {
        eprintln!("error: {error}");
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_malformed_lengths_and_non_hex() {
        let bad_hex = Vector {
            id: "bad-hex".to_string(),
            message_hex: "zz".to_string(),
            context_hex: String::new(),
            signature_hex: "00".repeat(2420),
            public_key_hex: "00".repeat(1312),
            expected_valid: false,
            rationale: "test".to_string(),
        };
        assert!(verify_vector::<MlDsa44>("ML-DSA-44", 1312, 2420, &bad_hex).is_err());

        let bad_pk_len = Vector {
            id: "bad-pk-len".to_string(),
            message_hex: "aa".to_string(),
            context_hex: String::new(),
            signature_hex: "00".repeat(2420),
            public_key_hex: "00".repeat(1311),
            expected_valid: false,
            rationale: "test".to_string(),
        };
        assert!(verify_vector::<MlDsa44>("ML-DSA-44", 1312, 2420, &bad_pk_len).is_err());

        let bad_sig_len = Vector {
            id: "bad-sig-len".to_string(),
            message_hex: "aa".to_string(),
            context_hex: String::new(),
            signature_hex: "00".repeat(2419),
            public_key_hex: "00".repeat(1312),
            expected_valid: false,
            rationale: "test".to_string(),
        };
        assert!(verify_vector::<MlDsa44>("ML-DSA-44", 1312, 2420, &bad_sig_len).is_err());
    }

    #[test]
    fn verifies_committed_corpus_without_seed() {
        let dir = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../tests/vectors/cap-0087");
        if dir.exists() {
            assert_eq!(
                verify_corpus::<MlDsa44>(&dir, "ml-dsa-44.json", "ML-DSA-44", 1312, 2420).unwrap(),
                9
            );
            assert_eq!(
                verify_corpus::<MlDsa65>(&dir, "ml-dsa-65.json", "ML-DSA-65", 1952, 3309).unwrap(),
                9
            );
            assert_eq!(
                verify_corpus::<MlDsa87>(&dir, "ml-dsa-87.json", "ML-DSA-87", 2592, 4627).unwrap(),
                9
            );
        }
    }
}
