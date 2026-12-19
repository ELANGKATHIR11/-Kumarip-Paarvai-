use argon2::{
    password_hash::{PasswordHash, PasswordHasher, PasswordVerifier, SaltString},
    Algorithm, Argon2, Params, Version,
};
use hmac::{Hmac, Mac};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use rand::rngs::OsRng;
use rand::RngCore;
use regex::RegexSet;
use sha1::Sha1;
use sha2::{Digest, Sha256};
use std::sync::OnceLock;
use std::time::{SystemTime, UNIX_EPOCH};

type HmacSha1 = Hmac<Sha1>;

const WAF_RULE_IDS: &[&str] = &[
    "SQL_INJECTION",
    "XSS_PAYLOAD",
    "PATH_TRAVERSAL",
    "SSRF_METADATA",
];

fn waf_regex_set() -> &'static RegexSet {
    static SET: OnceLock<RegexSet> = OnceLock::new();
    SET.get_or_init(|| {
        RegexSet::new([
            r"(?i)(\bunion\s+(all\s+)?select\b|\bor\s+1\s*=\s*1\b|;\s*drop\s+table\b|--\s*$|/\*.*\*/\s*or\b)",
            r"(?i)(<\s*script\b|javascript\s*:|onerror\s*=|onload\s*=|<\s*iframe\b)",
            r"(?i)(\.\./|\.\.\\|/etc/passwd|c:\\windows\\system32)",
            r"(?i)(169\.254\.169\.254|metadata\.google\.internal)",
        ])
        .expect("valid WAF regex set")
    })
}

fn argon2_instance() -> Argon2<'static> {
    // Matches default Argon2id parameters in backend/config.py (64 MiB, 3 iterations, 1 lane)
    let params = Params::new(65536, 3, 1, Some(32)).expect("valid argon2 params");
    Argon2::new(Algorithm::Argon2id, Version::V0x13, params)
}

/// Inspect raw request path/query/body for WAF signatures with the GIL released.
/// Uses Rust's `regex::RegexSet` (finite-automaton, linear-time, ReDoS-safe).
#[pyfunction]
fn inspect_payload_waf(py: Python<'_>, raw_text: &str) -> Option<&'static str> {
    if raw_text.is_empty() {
        return None;
    }
    py.allow_threads(|| {
        let matches = waf_regex_set().matches(raw_text);
        for idx in matches.iter() {
            if let Some(rule) = WAF_RULE_IDS.get(idx) {
                return Some(*rule);
            }
        }
        None
    })
}

/// Hash a password with Argon2id (GIL released).
#[pyfunction]
fn hash_password(py: Python<'_>, plain_password: &str) -> PyResult<String> {
    if plain_password.len() < 8 {
        return Err(PyValueError::new_err(
            "Password must be at least 8 characters long.",
        ));
    }
    let pw = plain_password.to_owned();
    py.allow_threads(move || {
        let salt = SaltString::generate(&mut OsRng);
        argon2_instance()
            .hash_password(pw.as_bytes(), &salt)
            .map(|h| h.to_string())
            .map_err(|e| PyValueError::new_err(format!("Argon2 hash failed: {e}")))
    })
}

/// Verify a plaintext password against an Argon2id PHC string (GIL released).
#[pyfunction]
fn verify_password(py: Python<'_>, plain_password: &str, password_hash: &str) -> bool {
    let pw = plain_password.to_owned();
    let hash_str = password_hash.to_owned();
    py.allow_threads(move || {
        let Ok(parsed) = PasswordHash::new(&hash_str) else {
            return false;
        };
        Argon2::default()
            .verify_password(pw.as_bytes(), &parsed)
            .is_ok()
    })
}

/// Generate a random 160-bit Base32 TOTP secret (RFC 6238).
#[pyfunction]
fn generate_totp_secret() -> String {
    let mut bytes = [0u8; 20];
    OsRng.fill_bytes(&mut bytes);
    base32::encode(base32::Alphabet::Rfc4648 { padding: false }, &bytes)
}

fn totp_at(secret_bytes: &[u8], counter: u64) -> Option<u32> {
    let mut mac = HmacSha1::new_from_slice(secret_bytes).ok()?;
    mac.update(&counter.to_be_bytes());
    let result = mac.finalize().into_bytes();
    let offset = (result[19] & 0x0f) as usize;
    let code = ((u32::from(result[offset]) & 0x7f) << 24)
        | (u32::from(result[offset + 1]) << 16)
        | (u32::from(result[offset + 2]) << 8)
        | u32::from(result[offset + 3]);
    Some(code % 1_000_000)
}

/// Verify a 6-digit TOTP code with ±1 time-step (30s) drift tolerance.
#[pyfunction]
#[pyo3(signature = (secret_base32, code, skew_steps = 1))]
fn verify_totp_code(secret_base32: &str, code: &str, skew_steps: i64) -> bool {
    let clean = code.trim();
    if clean.len() != 6 || !clean.chars().all(|c| c.is_ascii_digit()) {
        return false;
    }
    let Ok(expected) = clean.parse::<u32>() else {
        return false;
    };
    let Some(secret_bytes) =
        base32::decode(base32::Alphabet::Rfc4648 { padding: false }, &secret_base32.trim().to_uppercase())
    else {
        return false;
    };
    let Ok(now_secs) = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()) else {
        return false;
    };
    let current_step = (now_secs / 30) as i64;
    let mut matched = false;
    for delta in -skew_steps..=skew_steps {
        let step = current_step + delta;
        if step >= 0 {
            if let Some(candidate) = totp_at(&secret_bytes, step as u64) {
                // Constant-time accumulation across the small drift window
                matched |= candidate == expected;
            }
        }
    }
    matched
}

/// Generate single-use backup recovery codes (default 10).
#[pyfunction]
#[pyo3(signature = (count = 10))]
fn generate_recovery_codes(count: usize) -> Vec<String> {
    let n = count.min(20);
    let mut out = Vec::with_capacity(n);
    for _ in 0..n {
        let mut buf = [0u8; 5];
        OsRng.fill_bytes(&mut buf);
        let h = hex::encode_upper(buf);
        out.push(format!("{}-{}", &h[0..5], &h[5..10]));
    }
    out
}

/// Fail-closed RBAC + block-scope (BOLA/IDOR) check matching backend/security/tenant.py.
/// Returns `Ok(())` if authorized, or `Err(reason_code)` if denied.
#[pyfunction]
#[pyo3(signature = (role, allowed_roles, assigned_block = None, target_block = None))]
fn check_rbac_and_block_scope(
    role: &str,
    allowed_roles: Vec<String>,
    assigned_block: Option<&str>,
    target_block: Option<&str>,
) -> PyResult<bool> {
    let role_up = role.trim().to_uppercase();
    if role_up == "SAAS_SUPER_ADMIN" {
        return Ok(true);
    }
    if !allowed_roles
        .iter()
        .any(|r| r.trim().eq_ignore_ascii_case(&role_up))
    {
        return Ok(false);
    }
    if role_up == "DRDA_ADMIN" {
        return Ok(true);
    }
    if role_up == "PUBLIC_CITIZEN" {
        return Ok(false);
    }
    if matches!(role_up.as_str(), "BLOCK_ENGINEER" | "FIELD_STAFF") {
        let assigned = assigned_block.unwrap_or("").trim();
        let target = target_block.unwrap_or("").trim();
        if target.is_empty() {
            return Ok(true);
        }
        if assigned.is_empty() || !assigned.eq_ignore_ascii_case(target) {
            return Ok(false);
        }
    }
    Ok(true)
}

/// Fast SHA-256 hex digest for refresh tokens and audit log hash-chaining.
#[pyfunction]
fn sha256_hex(data: &str) -> String {
    let mut hasher = Sha256::new();
    hasher.update(data.as_bytes());
    hex::encode(hasher.finalize())
}

#[pymodule]
fn kkh25_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(inspect_payload_waf, m)?)?;
    m.add_function(wrap_pyfunction!(hash_password, m)?)?;
    m.add_function(wrap_pyfunction!(verify_password, m)?)?;
    m.add_function(wrap_pyfunction!(generate_totp_secret, m)?)?;
    m.add_function(wrap_pyfunction!(verify_totp_code, m)?)?;
    m.add_function(wrap_pyfunction!(generate_recovery_codes, m)?)?;
    m.add_function(wrap_pyfunction!(check_rbac_and_block_scope, m)?)?;
    m.add_function(wrap_pyfunction!(sha256_hex, m)?)?;
    Ok(())
}
