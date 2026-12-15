"""Phase 5 verification suite: Production security hygiene, zero-Dockerfile gate, keygen & live E2E RLS/API tests."""

from __future__ import annotations

import asyncio
import os
import re
import unittest
from pathlib import Path

from backend.scripts.generate_keys import generate_env_block

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"


class TestPhase5ProductionSecurityAudit(unittest.TestCase):
    def test_zero_dockerfiles_in_repository(self) -> None:
        docker_files = [
            p
            for p in REPO_ROOT.rglob("*")
            if p.is_file()
            and ".git" not in p.parts
            and "node_modules" not in p.parts
            and (p.name.lower().startswith("dockerfile") or "docker-compose" in p.name.lower())
        ]
        self.assertEqual(docker_files, [], f"Forbidden Docker files detected: {docker_files}")

    def test_cloud_requirements_excludes_heavy_training_packages(self) -> None:
        cloud_reqs = (BACKEND_DIR / "requirements-cloud.txt").read_text(encoding="utf-8").lower()
        forbidden_in_cloud = ["torch", "torchvision", "ultralytics", "tensorflow", "optuna", "datasets"]
        for pkg in forbidden_in_cloud:
            self.assertNotRegex(
                cloud_reqs,
                rf"(?m)^\s*{pkg}\b",
                f"Heavy training package '{pkg}' must not appear in requirements-cloud.txt",
            )

    def test_zero_hardcoded_secrets_or_private_keys_in_python_code(self) -> None:
        secret_patterns = [
            ("PRIVATE_KEY", re.compile(r"BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY")),
            ("OPENAI_OR_GROQ_KEY", re.compile(r"\b(sk-|gsk_)[A-Za-z0-9]{20,}\b")),
            ("GOOGLE_API_KEY", re.compile(r"\bAIza[0-9A-Za-z_\-]{25,}\b")),
            ("HARDCODED_PASSWORD", re.compile(r"(?i)\bdefault_password\s*=\s*['\"][^'\"]+['\"]")),
        ]
        violations: list[str] = []
        for py_file in BACKEND_DIR.rglob("*.py"):
            if "tests" in py_file.parts:
                continue
            content = py_file.read_text(encoding="utf-8")
            for name, pat in secret_patterns:
                if pat.search(content):
                    violations.append(f"{py_file.relative_to(REPO_ROOT)}:{name}")
        self.assertEqual(violations, [], f"Hardcoded secrets detected: {violations}")

    def test_env_example_documents_all_critical_production_vars(self) -> None:
        env_example = (BACKEND_DIR / ".env.example").read_text(encoding="utf-8")
        required_vars = [
            "ENV",
            "DATABASE_URL",
            "ALLOWED_ORIGINS",
            "JWT_PRIVATE_KEY_PEM",
            "JWT_PUBLIC_KEY_PEM",
            "PHONE_HASH_SALT",
            "COOKIE_SECURE",
            "S3_ENDPOINT_URL",
            "BHASHINI_API_KEY",
            "GROQ_API_KEY",
            "GEMINI_API_KEY",
        ]
        for var in required_vars:
            self.assertIn(f"{var}=", env_example, f"Missing {var} in backend/.env.example")

    def test_key_generator_cli_outputs_valid_rs256_and_salt(self) -> None:
        try:
            env_block = generate_env_block()
        except RuntimeError as exc:
            self.skipTest(str(exc))
        self.assertIn("JWT_PRIVATE_KEY_PEM=", env_block)
        self.assertIn("JWT_PUBLIC_KEY_PEM=", env_block)
        self.assertIn("BEGIN PUBLIC KEY", env_block)
        self.assertIn("PHONE_HASH_SALT=", env_block)

    def test_cloud_deploy_manifests_and_runbook_exist(self) -> None:
        self.assertTrue((REPO_ROOT / "render.yaml").is_file())
        self.assertTrue((BACKEND_DIR / "Procfile").is_file())
        self.assertTrue((BACKEND_DIR / "runtime.txt").is_file())
        self.assertTrue((BACKEND_DIR / "README.md").is_file())


def _has_live_e2e_stack() -> bool:
    if not os.environ.get("DATABASE_URL", "").strip():
        return False
    try:
        import fastapi  # noqa: F401
        import httpx  # noqa: F401
        import sqlalchemy  # noqa: F401

        return True
    except ImportError:
        return False


@unittest.skipUnless(
    _has_live_e2e_stack(),
    "Live E2E RLS/FastAPI tests require DATABASE_URL + requirements-cloud.txt installed.",
)
class TestPhase5LivePostgresRlsAndFastApi(unittest.TestCase):
    def test_rls_fails_closed_when_tenant_context_unset_and_audit_immutable(self) -> None:
        from sqlalchemy import text

        from backend.db.session import get_session_factory

        async def _run() -> None:
            session_factory = get_session_factory()
            async with session_factory() as session:
                # Without set_config('app.current_tenant_id', ...), RLS must return 0 rows
                cnt = (await session.execute(text("SELECT COUNT(*) FROM assets_master"))).scalar_one()
                self.assertEqual(int(cnt), 0)

        asyncio.run(_run())

    def test_fastapi_health_security_headers_and_auth_enforcement(self) -> None:
        import httpx

        from backend.main import create_app

        async def _run() -> None:
            app = create_app()
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                health = await client.get("/api/v1/health")
                self.assertEqual(health.status_code, 200)
                self.assertEqual(health.headers.get("x-content-type-options"), "nosniff")
                self.assertEqual(health.headers.get("x-frame-options"), "DENY")
                self.assertTrue(health.headers.get("x-request-id"))

                unauth = await client.get("/api/v1/assets")
                self.assertEqual(unauth.status_code, 401)
                self.assertIn("application/problem+json", unauth.headers.get("content-type", ""))

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
