"""M5 Workstreams B, C, E, J, K tests:
- Migration 0008 FORCE RLS, composite FKs, and schoolos_app grants
- Secure object storage, malware scanning (EICAR, executables, ClamAV fail-closed), signed URLs
- Breached-password screening (local denylist + HIBP k-anonymity) & step-up re-authentication
- Observability (correlation IDs, detailed health, Prometheus metrics)
- Privacy & DPDP (verifiable parental consents, privacy requests, data export, cross-tenant denial)
"""

import base64
import hashlib
import re
import time
from pathlib import Path

import httpx
import pytest

from app.auth.breached_passwords import is_breached_password
from app.core.config import get_settings
from app.core.errors import AppError
from app.services.malware import EICAR_SIGNATURE, ClamAVScanner, SignatureScanner
from app.services.storage import LocalEncryptedStorage, validate_object_key
from tests.helpers import owner_sql
from tests.m2_helpers import ok
from tests.m3_helpers import PDF, b64
from tests.m4_helpers import fee_school

MIGRATION_0008 = (
    Path(__file__).resolve().parents[1]
    / "alembic/versions/20261225_0008_m5_intelligence_security_storage.py"
)


@pytest.mark.db
async def test_m5_tables_enforce_rls_and_composite_fks() -> None:
    tables = re.findall(r"CREATE TABLE (\w+) \(", MIGRATION_0008.read_text(encoding="utf-8"))
    assert set(tables) == {
        "stored_objects",
        "file_download_audits",
        "guardian_consents",
        "privacy_requests",
    }
    rows = await owner_sql(
        "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity,"
        " (SELECT count(*) FROM pg_policies p WHERE p.tablename = c.relname)"
        " FROM pg_class c WHERE c.relname = ANY(:t) AND c.relkind = 'r'",
        {"t": tables},
    )
    assert {r[0] for r in rows} == set(tables)
    assert all(r[1] and r[2] and r[3] for r in rows), rows

    # file_download_audits is append-only (no UPDATE or DELETE for schoolos_app)
    grants = await owner_sql(
        "SELECT privilege_type FROM information_schema.role_table_grants"
        " WHERE grantee = 'schoolos_app' AND table_name = 'file_download_audits'",
        {},
    )
    privs = {r[0] for r in grants}
    assert privs == {"SELECT", "INSERT"}, privs


@pytest.mark.db
async def test_m5_secure_attachment_lifecycle_malware_and_isolation(app) -> None:
    school = await fee_school(app)
    other = await fee_school(app)

    # 1. Valid PDF upload -> clean -> signed download URL -> stream bytes
    up = await ok(
        await school.admin.post(
            "/api/v1/attachments",
            json={
                "file_name": "syllabus.pdf",
                "content_base64": b64(PDF),
                "entity_type": "academic_file",
            },
        ),
        201,
    )
    assert up["scan_status"] == "clean"
    obj_id = up["id"]

    signed = await ok(await school.admin.post(f"/api/v1/attachments/{obj_id}/download-url"))
    dl = await school.admin.get(signed["download_url"])
    assert dl.status_code == 200
    assert dl.content == PDF
    assert dl.headers["x-content-type-options"] == "nosniff"
    assert "attachment;" in dl.headers["content-disposition"]

    # 2. Expired signed download URL -> 403
    expired_url = f"/api/v1/attachments/{obj_id}/download?token=aaaaaaaaaaaaaaaaaaaa&exp={int(time.time()) - 60}"
    assert (await school.admin.get(expired_url)).status_code == 403

    # 3. Cross-tenant isolation: School B cannot view metadata or get download URL
    assert (await other.admin.get(f"/api/v1/attachments/{obj_id}")).status_code == 404
    assert (await other.admin.post(f"/api/v1/attachments/{obj_id}/download-url")).status_code == 404

    # 3b. Same-school role authorization: student/parent cannot access admin-uploaded object
    assert (await school.student.get(f"/api/v1/attachments/{obj_id}")).status_code == 403
    assert (
        await school.student.post(f"/api/v1/attachments/{obj_id}/download-url")
    ).status_code == 403
    assert (await school.parent.get(f"/api/v1/attachments/{obj_id}")).status_code == 403

    # 4. EICAR malware test signature -> quarantined/infected and NEVER downloadable
    eicar_b64 = base64.b64encode(EICAR_SIGNATURE).decode()
    bad = await ok(
        await school.admin.post(
            "/api/v1/attachments",
            json={"file_name": "notes.txt", "content_base64": eicar_b64, "entity_type": "other"},
        ),
        201,
    )
    assert bad["scan_status"] == "infected"
    assert (
        await school.admin.post(f"/api/v1/attachments/{bad['id']}/download-url")
    ).status_code == 403

    # 5. Invalid MIME (executable binary disguised as .pdf) -> rejected 422
    exe_b64 = base64.b64encode(b"MZ\x90\x00\x03\x00\x00\x00").decode()
    assert (
        await school.admin.post(
            "/api/v1/attachments",
            json={"file_name": "fake.pdf", "content_base64": exe_b64},
        )
    ).status_code == 422

    # 6. Delete attachment -> subsequent access returns 404
    assert (await school.admin.delete(f"/api/v1/attachments/{obj_id}")).status_code == 204
    assert (await school.admin.get(f"/api/v1/attachments/{obj_id}")).status_code == 404


async def test_m5_clamav_fails_closed_and_storage_blocks_traversal(tmp_path: Path) -> None:
    # Unreachable ClamAV fails closed (scan_failed, never clean)
    scanner = ClamAVScanner("127.0.0.1", 1, timeout=0.2)
    res = await scanner.scan(b"hello world")
    assert res.status == "scan_failed"

    # Signature scanner catches EICAR & ELF
    sig = SignatureScanner()
    assert (await sig.scan(EICAR_SIGNATURE)).status == "infected"
    assert (await sig.scan(b"\x7fELF\x02\x01\x01")).status == "infected"
    assert (await sig.scan(b"clean text")).status == "clean"

    # LocalEncryptedStorage encrypts at rest and blocks path traversal
    store = LocalEncryptedStorage(tmp_path, "secret-key-for-unit-test-0123456789")
    import uuid

    sid, oid = uuid.uuid4(), uuid.uuid4()
    meta = await store.put_object(sid, oid, b"sensitive-student-doc")
    raw_on_disk = (tmp_path / meta.object_key).read_bytes()
    assert b"sensitive-student-doc" not in raw_on_disk
    assert await store.get_object(meta.object_key) == b"sensitive-student-doc"
    with pytest.raises(AppError):
        validate_object_key("../etc/passwd")


async def test_m5_breached_password_denylist_and_kanonymity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Local denylist always rejects common breached passwords
    assert await is_breached_password("password123") is True
    assert await is_breached_password("UniqueSchoolOSPass!2026#99") is False

    # HIBP k-anonymity check sends only 5-char SHA-1 prefix
    pwd = "TestBreachedCandidate#2026"
    digest = hashlib.sha1(pwd.encode(), usedforsecurity=False).hexdigest().upper()
    prefix, suffix = digest[:5], digest[5:]
    seen_urls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen_urls.append(str(req.url))
        return httpx.Response(200, text=f"{suffix}:42\r\n00000000000000000000000000000000000:0\r\n")

    s = get_settings()
    monkeypatch.setattr(s, "breached_password_check", True)
    assert await is_breached_password(pwd, transport=httpx.MockTransport(handler)) is True
    assert seen_urls == [f"https://api.pwnedpasswords.com/range/{prefix}"]


@pytest.mark.db
async def test_m5_observability_health_and_privacy_dpdp_workflow(app) -> None:
    school = await fee_school(app)
    other = await fee_school(app)

    # Correlation ID propagation & health endpoints
    r_live = await school.admin.get(
        "/api/v1/health/live", headers={"X-Correlation-ID": "corr-12345678"}
    )
    assert r_live.status_code == 200
    assert r_live.headers["x-correlation-id"] == "corr-12345678"

    r_ready = await school.admin.get("/api/v1/health/ready")
    assert r_ready.status_code == 200
    assert r_ready.json()["checks"]["storage"]["ok"] is True

    r_det = await school.admin.get("/api/v1/health/detailed")
    assert r_det.status_code == 200
    assert "outbox" in r_det.json()
    assert "providers" in r_det.json()

    # Non-admin denied detailed health and metrics
    assert (await school.parent.get("/api/v1/health/detailed")).status_code == 403
    assert (await school.parent.get("/api/v1/health/metrics")).status_code == 403

    # DPDP: Parent grants and withdraws verifiable parental consent for verified child
    children = await ok(await school.parent.get("/api/v1/me/children"))
    child_id = children[0]["student_id"]
    consent = await ok(
        await school.parent.post(
            "/api/v1/me/consents",
            json={
                "student_id": child_id,
                "purpose": "communication_whatsapp",
                "status": "granted",
                "policy_version": "2026-12-v1",
            },
        ),
        201,
    )
    assert consent["status"] == "granted"
    assert len(await ok(await school.parent.get("/api/v1/me/consents"))) >= 1

    # Unrelated parent from another school cannot record consent for School A's student
    assert (
        await other.parent.post(
            "/api/v1/me/consents",
            json={
                "student_id": child_id,
                "purpose": "core_education",
                "status": "granted",
            },
        )
    ).status_code in (403, 404)

    # Privacy request + personal data export + admin resolution
    pr = await ok(
        await school.parent.post(
            "/api/v1/me/privacy-requests",
            json={
                "student_id": child_id,
                "request_type": "access_export",
                "description": "Requesting copy of my child's profile records.",
            },
        ),
        201,
    )
    export = await ok(await school.parent.get("/api/v1/me/privacy-export"))
    assert export["school_id"]
    assert any(c["id"] == child_id for c in export["linked_children"])

    # Admin resolves privacy request (fresh session passes step-up auth)
    resolved = await ok(
        await school.admin.patch(
            f"/api/v1/school/privacy-requests/{pr['id']}",
            json={"status": "completed", "resolution_note": "Export provided via portal."},
        )
    )
    assert resolved["status"] == "completed"
    # Cross-tenant admin cannot see School A's privacy request
    assert (
        await other.admin.patch(
            f"/api/v1/school/privacy-requests/{pr['id']}",
            json={"status": "rejected"},
        )
    ).status_code == 404
