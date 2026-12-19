//! Generator determinism, input handling and seed hygiene (#694).
//! Every seed here is disposable test data; all output goes to temp directories.

use std::{
    fs,
    path::{Path, PathBuf},
    process::{Command, Output},
};

const GENERATOR: &str = env!("CARGO_BIN_EXE_canary-ml-dsa-vector-generator");
const VERIFIER: &str = env!("CARGO_BIN_EXE_verify");
const SEED_VAR: &str = "ML_DSA_VECTOR_SEED_HEX";
const SEED: &str = "5ea1c0dedbadf00d5ea1c0dedbadf00d5ea1c0dedbadf00d5ea1c0dedbadf00d";
// (file stem, parameter set, public key bytes, signature bytes)
const SETS: [(&str, &str, usize, usize); 3] = [
    ("ml-dsa-44", "ML-DSA-44", 1312, 2420),
    ("ml-dsa-65", "ML-DSA-65", 1952, 3309),
    ("ml-dsa-87", "ML-DSA-87", 2592, 4627),
];

struct TempDir(PathBuf);

impl TempDir {
    fn new(name: &str) -> Self {
        let path = std::env::temp_dir().join(format!("ml-dsa-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&path);
        fs::create_dir_all(&path).unwrap();
        Self(path)
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn generate(seed: Option<&str>, out: &Path) -> Output {
    let mut command = Command::new(GENERATOR);
    command.arg(out).env_remove(SEED_VAR);
    if let Some(seed) = seed {
        command.env(SEED_VAR, seed);
    }
    command.output().unwrap()
}

fn assert_no_seed(text: &str) {
    let lower = text.to_lowercase();
    assert!(!lower.contains(SEED), "seed value leaked");
    assert!(!lower.contains("seed"), "seed-related name leaked");
}

#[test]
fn rejects_missing_and_malformed_seeds_without_writing() {
    let long = "11".repeat(33);
    let short = "11".repeat(31);
    let not_hex = "zz".repeat(32);
    for (name, seed, message) in [
        ("missing", None, "must contain"),
        ("not-hex", Some(not_hex.as_str()), "not valid hexadecimal"),
        ("short", Some(short.as_str()), "exactly 32 bytes"),
        ("long", Some(long.as_str()), "exactly 32 bytes"),
    ] {
        let dir = TempDir::new(name);
        let output = generate(seed, &dir.0);
        assert!(!output.status.success(), "{name}");
        let stderr = String::from_utf8_lossy(&output.stderr);
        assert!(stderr.contains(message), "{name}: {stderr}");
        assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 0, "{name}");
    }
}

#[test]
fn output_is_deterministic_complete_verifiable_and_seed_free() {
    let first = TempDir::new("first");
    let second = TempDir::new("second");
    for dir in [&first, &second] {
        let output = generate(Some(SEED), &dir.0);
        assert!(output.status.success());
        assert_no_seed(
            &String::from_utf8_lossy(&output.stdout).replace(&dir.0.display().to_string(), ""),
        );
        assert_no_seed(&String::from_utf8_lossy(&output.stderr));
    }

    for (stem, parameter_set, public_key_bytes, signature_bytes) in SETS {
        let file = format!("{stem}.json");
        let text = fs::read_to_string(first.0.join(&file)).unwrap();
        assert_eq!(text, fs::read_to_string(second.0.join(&file)).unwrap());
        assert_no_seed(&text);

        let corpus: serde_json::Value = serde_json::from_str(&text).unwrap();
        assert_eq!(corpus["algorithm"], parameter_set);
        assert_eq!(corpus["parameterSet"], parameter_set);
        assert_eq!(corpus["publicKeyBytes"], public_key_bytes);
        assert_eq!(corpus["signatureBytes"], signature_bytes);
        let vectors = corpus["vectors"].as_array().unwrap();
        assert_eq!(vectors.len(), 8);
        let valid = vectors
            .iter()
            .filter(|v| v["expectedValid"] == true)
            .count();
        assert_eq!(valid, 3);
        for vector in vectors {
            let hex_len = |key: &str| vector[key].as_str().unwrap().len();
            assert_eq!(hex_len("publicKeyHex"), 2 * public_key_bytes);
            assert_eq!(hex_len("signatureHex"), 2 * signature_bytes);
        }
    }

    let verified = Command::new(VERIFIER)
        .arg(&first.0)
        .env_remove(SEED_VAR)
        .output()
        .unwrap();
    assert!(
        verified.status.success(),
        "{}",
        String::from_utf8_lossy(&verified.stderr)
    );
}

#[test]
fn a_failed_parameter_set_ends_the_run_nonzero() {
    let dir = TempDir::new("partial");
    // A directory where the second file belongs makes that write fail.
    fs::create_dir(dir.0.join("ml-dsa-65.json")).unwrap();
    let output = generate(Some(SEED), &dir.0);
    assert!(!output.status.success());
    let stderr = String::from_utf8_lossy(&output.stderr);
    assert!(stderr.contains("cannot write"), "{stderr}");
    assert!(dir.0.join("ml-dsa-44.json").is_file());
    assert!(!dir.0.join("ml-dsa-87.json").exists());
}
