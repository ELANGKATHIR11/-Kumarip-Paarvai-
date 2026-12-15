"""Phase 4 verification suite: 100% frontend-to-backend route contract parity, RBAC coverage & PDF export."""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
API_CLIENT_PATH = REPO_ROOT / "packages" / "shared-core" / "src" / "services" / "apiClient.ts"
ROUTERS_DIR = REPO_ROOT / "backend" / "routers"
MAIN_PATH = REPO_ROOT / "backend" / "main.py"


def _normalize_route_pattern(path: str) -> str:
    # Strip trailing optional query-string template interpolations like `${qs}` or `${qs ? ...`
    clean = re.sub(r"\$\{qs.*$", "", path)
    clean = clean.split("?", 1)[0]
    clean = re.sub(r"\$\{[^}]+\}", "{*}", clean)
    clean = re.sub(r"\{[^}]+\}", "{*}", clean)
    return clean.rstrip("/")


def _extract_backend_routes() -> dict[str, list[tuple[str, str, str]]]:
    """Parse all FastAPI `@router.<method>(path)` decorators via Python AST."""
    routes: dict[str, list[tuple[str, str, str]]] = {}
    http_methods = {"get", "post", "patch", "put", "delete"}

    for py_file in sorted(ROUTERS_DIR.glob("*.py")):
        if py_file.name == "__init__.py":
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
                continue
            src_seg = ast.unparse(node) if hasattr(ast, "unparse") else ""
            for dec in node.decorator_list:
                if (
                    isinstance(dec, ast.Call)
                    and isinstance(dec.func, ast.Attribute)
                    and dec.func.attr in http_methods
                    and dec.args
                    and isinstance(dec.args[0], ast.Constant)
                    and isinstance(dec.args[0].value, str)
                ):
                    method = dec.func.attr.upper()
                    raw_path = dec.args[0].value
                    norm = _normalize_route_pattern(raw_path)
                    routes.setdefault(norm, []).append((method, py_file.name, src_seg))
    return routes


class TestPhase4ApiContractParity(unittest.TestCase):
    def test_every_frontend_api_client_endpoint_exists_in_backend_routers(self) -> None:
        ts_code = API_CLIENT_PATH.read_text(encoding="utf-8")
        # Extract all `/api/v1/...` endpoints referenced in apiClient.ts
        raw_matches = re.findall(r"['\"`](/api/v1/[^'\"`]+)['\"`]", ts_code)
        frontend_paths = {_normalize_route_pattern(p) for p in raw_matches}
        self.assertGreaterEqual(len(frontend_paths), 22)

        backend_routes = _extract_backend_routes()
        missing = sorted(p for p in frontend_paths if p not in backend_routes)
        self.assertEqual(
            missing,
            [],
            f"Frontend apiClient.ts endpoints missing from backend routers: {missing}",
        )

    def test_non_public_routes_enforce_auth_dependency(self) -> None:
        public_allowlist = {
            "/api/v1/public/tenants",
            "/api/v1/public/asset/{*}",
            "/api/v1/public/asset/{*}/report",
            "/api/v1/public/blockchain/verify/{*}",
            "/api/v1/auth/login",
            "/api/v1/auth/refresh",
        }
        backend_routes = _extract_backend_routes()
        unprotected: list[str] = []

        for norm_path, handlers in backend_routes.items():
            if norm_path in public_allowlist:
                continue
            for method, fname, fn_src in handlers:
                if "get_current_principal" not in fn_src and "require_roles" not in fn_src:
                    unprotected.append(f"{method} {norm_path} ({fname})")

        self.assertEqual(
            unprotected,
            [],
            f"Authenticated endpoints missing RBAC/JWT dependency: {unprotected}",
        )

    def test_main_app_registers_security_middleware_and_no_wildcard_cors(self) -> None:
        main_src = MAIN_PATH.read_text(encoding="utf-8")
        self.assertIn("CORSMiddleware", main_src)
        self.assertIn("RequestIdAndSecurityHeadersMiddleware", main_src)
        self.assertIn("register_exception_handlers", main_src)
        self.assertIn("allowed_origins_list", main_src)
        self.assertNotIn('allow_origins=["*"]', main_src)
        self.assertIn("AsyncIOScheduler", main_src)

    def test_minimal_pdf_generator_emits_valid_pdf_header_and_eof(self) -> None:
        # Parse build_minimal_pdf_bytes directly via AST-isolated exec so test runs without FastAPI installed
        tree = ast.parse((ROUTERS_DIR / "public_interop.py").read_text(encoding="utf-8"))
        fn_node = next(
            n
            for n in tree.body
            if isinstance(n, ast.FunctionDef) and n.name == "build_minimal_pdf_bytes"
        )
        ns: dict = {"io": __import__("io")}
        exec(compile(ast.Module(body=[fn_node], type_ignores=[]), "<pdf_test>", "exec"), ns)
        pdf_bytes = ns["build_minimal_pdf_bytes"](
            "Gram Sabha Brief", ["Line 1: District Assets", "Line 2: DLP Protected"]
        )
        self.assertTrue(pdf_bytes.startswith(b"%PDF-1.4\n"))
        self.assertTrue(pdf_bytes.endswith(b"%%EOF\n"))
        self.assertIn(b"Gram Sabha Brief", pdf_bytes)


if __name__ == "__main__":
    unittest.main()
