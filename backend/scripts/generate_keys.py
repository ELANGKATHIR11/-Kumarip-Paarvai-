"""Generate fresh RS256 JWT keypair and DPDP phone-hash salt for backend/.env.

Prints .env-formatted values to stdout once; never writes secrets into source control.
"""

from __future__ import annotations

import secrets
import shutil
import subprocess
import tempfile
from pathlib import Path


def _generate_rs256_pem_pair() -> tuple[str, str]:
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa

        priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        priv_pem = priv.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("utf-8")
        pub_pem = priv.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("utf-8")
        return priv_pem, pub_pem
    except ImportError:
        openssl_bin = shutil.which("openssl")
        if not openssl_bin:
            raise RuntimeError(
                "Neither Python 'cryptography' nor 'openssl' CLI is installed to generate RS256 keys."
            )
        with tempfile.TemporaryDirectory() as tmp:
            priv_path = Path(tmp) / "priv.pem"
            pub_path = Path(tmp) / "pub.pem"
            subprocess.run(
                [openssl_bin, "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(priv_path)],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                [openssl_bin, "rsa", "-pubout", "-in", str(priv_path), "-out", str(pub_path)],
                check=True,
                capture_output=True,
            )
            return priv_path.read_text(encoding="utf-8"), pub_path.read_text(encoding="utf-8")


def generate_env_block() -> str:
    priv_pem, pub_pem = _generate_rs256_pem_pair()
    salt = secrets.token_hex(32)
    priv_escaped = priv_pem.strip().replace("\n", "\\n")
    pub_escaped = pub_pem.strip().replace("\n", "\\n")
    return (
        f'JWT_PRIVATE_KEY_PEM="{priv_escaped}"\n'
        f'JWT_PUBLIC_KEY_PEM="{pub_escaped}"\n'
        f'PHONE_HASH_SALT="{salt}"\n'
    )


def main() -> int:
    print(generate_env_block(), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
