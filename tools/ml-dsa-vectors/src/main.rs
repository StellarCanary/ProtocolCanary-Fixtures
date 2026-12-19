//! Generate public CAP-87 ML-DSA test vectors using the RustCrypto
//! implementation pinned by the Stellar Soroban SDK v30.0.0 tests.
//!
//! The 32-byte test seed is supplied through ML_DSA_VECTOR_SEED_HEX and is
//! never written to output. Use a disposable test-only seed, never a wallet
//! seed or any production key material.

use std::{env, fs, path::PathBuf};

use ml_dsa::{MlDsa44, MlDsa65, MlDsa87, MlDsaParams, Signature, SigningKey};
use serde::Serialize;

const MESSAGE: &[u8] = b"Stellar Protocol 30 CAP-87 ML-DSA conformance vector";
const CONTEXT: &[u8] = b"stellar-canary/cap-87";

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Corpus {
    schema_version: u32,
    algorithm: &'static str,
    parameter_set: &'static str,
    public_key_bytes: usize,
    signature_bytes: usize,
    source_reference: &'static str,
    vectors: Vec<Vector>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Vector {
    id: String,
    message_hex: String,
    context_hex: String,
    signature_hex: String,
    public_key_hex: String,
    expected_valid: bool,
    rationale: &'static str,
}

fn seed_from_environment() -> Result<[u8; 32], String> {
    let encoded = env::var("ML_DSA_VECTOR_SEED_HEX").map_err(|_| {
        "ML_DSA_VECTOR_SEED_HEX must contain a 64-character test-only hex seed".to_string()
    })?;
    let decoded = hex::decode(encoded.trim())
        .map_err(|_| "ML_DSA_VECTOR_SEED_HEX is not valid hexadecimal".to_string())?;
    decoded
        .try_into()
        .map_err(|_| "ML_DSA_VECTOR_SEED_HEX must decode to exactly 32 bytes".to_string())
}

fn generate<P: MlDsaParams>(
    seed: &[u8; 32],
    algorithm: &'static str,
    parameter_set: &'static str,
    public_key_bytes: usize,
    signature_bytes: usize,
    out_dir: &PathBuf,
) -> Result<(), String> {
    let seed_array: ml_dsa::Seed = (*seed).into();
    let signing_key = SigningKey::<P>::from_seed(&seed_array);
    let expanded = signing_key.expanded_key();
    let verifying_key = expanded.verifying_key();

    let empty_context_signature = expanded
        .sign_deterministic(MESSAGE, &[])
        .map_err(|_| format!("{algorithm}: empty-context signing failed"))?;
    if !verifying_key.verify_with_context(MESSAGE, &[], &empty_context_signature) {
        return Err(format!(
            "{algorithm}: empty-context self-verification failed"
        ));
    }
    let signature = expanded
        .sign_deterministic(MESSAGE, CONTEXT)
        .map_err(|_| format!("{algorithm}: deterministic signing failed"))?;
    if !verifying_key.verify_with_context(MESSAGE, CONTEXT, &signature) {
        return Err(format!("{algorithm}: self-verification failed"));
    }
    let empty_message_signature = expanded
        .sign_deterministic(&[], CONTEXT)
        .map_err(|_| format!("{algorithm}: empty-message signing failed"))?;
    if !verifying_key.verify_with_context(&[], CONTEXT, &empty_message_signature) {
        return Err(format!(
            "{algorithm}: empty-message self-verification failed"
        ));
    }
    let max_context = vec![0xabu8; 255];
    let max_context_signature = expanded
        .sign_deterministic(MESSAGE, &max_context)
        .map_err(|_| format!("{algorithm}: 255-byte context signing failed"))?;
    if !verifying_key.verify_with_context(MESSAGE, &max_context, &max_context_signature) {
        return Err(format!(
            "{algorithm}: 255-byte context self-verification failed"
        ));
    }

    let public_key = verifying_key.encode();
    let signature_bytes_vec = signature.encode().to_vec();
    if public_key.len() != public_key_bytes || signature_bytes_vec.len() != signature_bytes {
        return Err(format!(
            "{algorithm}: unexpected encoded key/signature length"
        ));
    }

    let mut wrong_message = MESSAGE.to_vec();
    wrong_message[0] ^= 1;

    let mut wrong_context = CONTEXT.to_vec();
    wrong_context[0] ^= 1;

    let mut corrupted_signature = signature_bytes_vec.clone();
    corrupted_signature[0] ^= 1;

    let mut alternate_seed = *seed;
    alternate_seed[0] ^= 0x80;
    let alternate_seed_array = alternate_seed.into();
    let alternate_key = SigningKey::<P>::from_seed(&alternate_seed_array);
    let alternate_verifying_key = alternate_key.expanded_key().verifying_key();
    let alternate_public_key = alternate_verifying_key.encode();

    let overlong_context = vec![0xabu8; 256];
    let corrupted_signature_object = Signature::<P>::try_from(corrupted_signature.as_slice()).ok();
    if verifying_key.verify_with_context(MESSAGE, CONTEXT, &empty_message_signature)
        || verifying_key.verify_with_context(&wrong_message, CONTEXT, &signature)
        || verifying_key.verify_with_context(MESSAGE, &wrong_context, &signature)
        || alternate_verifying_key.verify_with_context(MESSAGE, CONTEXT, &signature)
        || corrupted_signature_object
            .as_ref()
            .is_some_and(|value| verifying_key.verify_with_context(MESSAGE, CONTEXT, value))
        || verifying_key.verify_with_context(MESSAGE, &overlong_context, &signature)
    {
        return Err(format!(
            "{algorithm}: one or more negative controls unexpectedly verified"
        ));
    }

    let vectors = vec![
        Vector {
            id: format!("{}-valid-empty-context", parameter_set.to_lowercase()),
            message_hex: hex::encode(MESSAGE),
            context_hex: String::new(),
            signature_hex: hex::encode(empty_context_signature.encode()),
            public_key_hex: hex::encode(&public_key),
            expected_valid: true,
            rationale: "Valid deterministic signature with an empty context.",
        },
        Vector {
            id: format!("{}-valid-context", parameter_set.to_lowercase()),
            message_hex: hex::encode(MESSAGE),
            context_hex: hex::encode(CONTEXT),
            signature_hex: hex::encode(&signature_bytes_vec),
            public_key_hex: hex::encode(&public_key),
            expected_valid: true,
            rationale: "Valid deterministic signature for the exact message and context.",
        },
        Vector {
            id: format!("{}-valid-empty-message", parameter_set.to_lowercase()),
            message_hex: String::new(),
            context_hex: hex::encode(CONTEXT),
            signature_hex: hex::encode(empty_message_signature.encode()),
            public_key_hex: hex::encode(&public_key),
            expected_valid: true,
            rationale: "Valid deterministic signature over an empty message.",
        },
        Vector {
            id: format!("{}-valid-max-context", parameter_set.to_lowercase()),
            message_hex: hex::encode(MESSAGE),
            context_hex: hex::encode(&max_context),
            signature_hex: hex::encode(max_context_signature.encode()),
            public_key_hex: hex::encode(&public_key),
            expected_valid: true,
            rationale: "Valid signature at the 255-byte maximum context length.",
        },
        Vector {
            id: format!("{}-wrong-message", parameter_set.to_lowercase()),
            message_hex: hex::encode(&wrong_message),
            context_hex: hex::encode(CONTEXT),
            signature_hex: hex::encode(&signature_bytes_vec),
            public_key_hex: hex::encode(&public_key),
            expected_valid: false,
            rationale: "The message differs by one bit from the signed message.",
        },
        Vector {
            id: format!("{}-wrong-context", parameter_set.to_lowercase()),
            message_hex: hex::encode(MESSAGE),
            context_hex: hex::encode(&wrong_context),
            signature_hex: hex::encode(&signature_bytes_vec),
            public_key_hex: hex::encode(&public_key),
            expected_valid: false,
            rationale: "The context differs by one bit from the signed context.",
        },
        Vector {
            id: format!("{}-wrong-public-key", parameter_set.to_lowercase()),
            message_hex: hex::encode(MESSAGE),
            context_hex: hex::encode(CONTEXT),
            signature_hex: hex::encode(&signature_bytes_vec),
            public_key_hex: hex::encode(&alternate_public_key),
            expected_valid: false,
            rationale: "Signature is checked against a different public key.",
        },
        Vector {
            id: format!("{}-corrupted-signature", parameter_set.to_lowercase()),
            message_hex: hex::encode(MESSAGE),
            context_hex: hex::encode(CONTEXT),
            signature_hex: hex::encode(&corrupted_signature),
            public_key_hex: hex::encode(&public_key),
            expected_valid: false,
            rationale: "The first signature byte is flipped.",
        },
        Vector {
            id: format!("{}-context-too-long", parameter_set.to_lowercase()),
            message_hex: hex::encode(MESSAGE),
            context_hex: hex::encode(&overlong_context),
            signature_hex: hex::encode(&signature_bytes_vec),
            public_key_hex: hex::encode(&public_key),
            expected_valid: false,
            rationale: "FIPS 204 context length exceeds the 255-byte maximum.",
        },
    ];

    let corpus = Corpus {
        schema_version: 1,
        algorithm,
        parameter_set,
        public_key_bytes,
        signature_bytes,
        source_reference: "https://github.com/stellar/rs-soroban-sdk/blob/v30.0.0/soroban-sdk/src/tests/crypto_ml_dsa.rs",
        vectors,
    };

    fs::create_dir_all(out_dir).map_err(|e| format!("cannot create output directory: {e}"))?;
    let path = out_dir.join(format!("{}.json", parameter_set.to_lowercase()));
    let json = serde_json::to_string_pretty(&corpus)
        .map_err(|e| format!("cannot serialize {algorithm} corpus: {e}"))?;
    fs::write(&path, format!("{json}\n"))
        .map_err(|e| format!("cannot write {}: {e}", path.display()))?;
    println!("wrote {}", path.display());
    Ok(())
}

fn run() -> Result<(), String> {
    let mut seed = seed_from_environment()?;
    let out_dir = env::args_os()
        .nth(1)
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("tests/vectors/cap-0087"));

    let result = generate::<MlDsa44>(&seed, "ML-DSA-44", "ML-DSA-44", 1312, 2420, &out_dir)
        .and_then(|_| generate::<MlDsa65>(&seed, "ML-DSA-65", "ML-DSA-65", 1952, 3309, &out_dir))
        .and_then(|_| generate::<MlDsa87>(&seed, "ML-DSA-87", "ML-DSA-87", 2592, 4627, &out_dir));

    seed.fill(0);
    result
}

fn main() {
    if let Err(error) = run() {
        eprintln!("error: {error}");
        std::process::exit(1);
    }
}
