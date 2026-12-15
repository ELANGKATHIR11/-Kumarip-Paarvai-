# KKH-25 Security Audit

| Control Area | Status | Details |
| :--- | :--- | :--- |
| **Auth & JWT** | **FIXED AND TESTED** | Argon2id password hashing, RS256 JWT (`15m`), rotating `HttpOnly; SameSite=Strict` refresh cookies with family replay revocation. |
| **Block Scope & RBAC** | **FIXED AND TESTED** | `enforce_block_scope()` fails closed (`403`) on missing `assignedBlockCode`; `/api/v1/assets` & `/api/v1/tiles/...` block `PUBLIC_CITIZEN`. |
| **PostgreSQL RLS** | **IMPLEMENTED BUT NOT FULLY VERIFIED** | RLS enabled in `backend/db/schema.sql`; non-superuser DB role testing requires dedicated non-superuser role provisioning. |
| **Native WAF & Headers** | **FIXED AND TESTED** | `NativeWafMiddleware` blocks SQLi, XSS, path traversal, and SSRF (`403 WAF_BLOCKED`); `RequestIdAndSecurityHeadersMiddleware` sets HSTS/CSP/X-Frame-Options. |
| **Audit Ledger & Merkle** | **FIXED AND TESTED** | Append-only SHA-256 hash chain + RS256-signed Merkle roots & inclusion proofs (`GET /api/v1/security/blockchain/status`). |
| **Secrets & Rotation** | **REQUIRES HUMAN OR GOVERNMENT VERIFICATION** | Local `backend/.env` is gitignored; any credentials used in dev/hackathon must be rotated before TN SDC production. |
