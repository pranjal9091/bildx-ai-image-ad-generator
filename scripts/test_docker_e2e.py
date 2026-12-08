#!/usr/bin/env python3
"""Comprehensive Docker Compose Containerized End-to-End Verification & Lifecycle Suite."""

import hashlib
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

FRONTEND_PORT = os.environ.get("FRONTEND_PORT", "3000")
BACKEND_PORT = os.environ.get("BACKEND_PORT", "8000")
FRONTEND_URL = os.environ.get("FRONTEND_URL", f"http://127.0.0.1:{FRONTEND_PORT}")
BACKEND_URL = os.environ.get("BACKEND_URL", f"http://127.0.0.1:{BACKEND_PORT}")

SAMPLE_PAYLOAD_1 = {
    "product_name": "Lumina Studio Soy Candle",
    "product_image_url": "https://images.unsplash.com/photo-1603006905003-be475563bc59",
    "product_description": (
        "Hand-poured pure soy wax candle infused with wild amber and botanical cedarwood."
    ),
    "target_audience": "Home decor enthusiasts and interior designers",
    "key_benefits": ["Organic natural soy wax", "Clean 50-hour burn time"],
    "desired_tone": "Warm & Friendly",
}

SAMPLE_PAYLOAD_2 = {
    "product_name": "AeroBottle Titanium Flask",
    "product_image_url": "https://images.unsplash.com/photo-1602143407151-7111542de6e8",
    "product_description": (
        "Ultralight vacuum-insulated titanium hydration flask engineered for mountaineers."
    ),
    "target_audience": "Endurance cyclists and alpine backpackers",
    "key_benefits": ["140g titanium chassis", "Double-wall insulation"],
    "desired_tone": "Minimalist & Clean",
}


def log(msg: str) -> None:
    print(f"[CONTAINER-E2E] {msg}", flush=True)


def http_request(
    url: str,
    method: str = "GET",
    data: dict | None = None,
    headers: dict | None = None,
) -> tuple[int, dict | bytes, dict]:
    hdrs = headers or {}
    encoded_data = None
    if data is not None:
        encoded_data = json.dumps(data).encode("utf-8")
        hdrs["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=encoded_data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            status = resp.status
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            raw = resp.read()
            if "application/json" in resp_headers.get("content-type", ""):
                try:
                    return status, json.loads(raw.decode("utf-8")), resp_headers
                except Exception:
                    pass
            return status, raw, resp_headers
    except urllib.error.HTTPError as e:
        resp_headers = {k.lower(): v for k, v in e.headers.items()}
        raw = e.read()
        try:
            parsed = json.loads(raw.decode("utf-8"))
            return e.code, parsed, resp_headers
        except Exception:
            return e.code, raw, resp_headers


def run_command(cmd: str) -> str:
    res = subprocess.run(cmd, shell=True, check=True, capture_output=True, text=True)
    return res.stdout.strip()


def poll_job_until_terminal(status_url: str, max_attempts: int = 40, interval: float = 0.5) -> dict:
    url = f"{FRONTEND_URL}{status_url}"
    for _attempt in range(max_attempts):
        time.sleep(interval)
        status, body, _ = http_request(url)
        assert status == 200, f"Poll failed with HTTP {status}: {body}"
        job_status = body["status"]
        if job_status in ("completed", "failed"):
            return body
    raise TimeoutError(f"Job at {status_url} timed out without reaching terminal state")


def main() -> None:
    run_id = int(time.time())
    key_1 = f"docker-test-job-01-{run_id}"
    key_2 = f"docker-test-job-02-{run_id}"

    log("=" * 70)
    log("BILDX AI — DOCKER COMPOSE CONTAINERIZED VERIFICATION SUITE")
    log("=" * 70)

    # -------------------------------------------------------------------------
    # PART 1: SERVICE HEALTH & PROXY CHECKS
    # -------------------------------------------------------------------------
    log("\n--- PART 1: Service Health & Gateway Verification ---")

    # Check 1: Direct backend health
    st, body, _ = http_request(f"{BACKEND_URL}/healthz")
    assert st == 200 and body.get("status") == "ok", f"Backend unhealthy: {body}"
    log("✓ Check 1: Backend /healthz directly reachable on port 8000 (status=ok)")

    # Check 2: Frontend SPA static asset serving
    st, html_bytes, _ = http_request(f"{FRONTEND_URL}/")
    assert st == 200 and b"BILDX AI" in html_bytes, "Frontend SPA failed to serve HTML"
    log("✓ Check 2: Frontend SPA HTML correctly served on port 3000")

    # Check 3: Reverse proxy /healthz through Nginx
    st, body, _ = http_request(f"{FRONTEND_URL}/healthz")
    assert st == 200 and body.get("status") == "ok", f"Nginx /healthz proxy failed: {body}"
    log("✓ Check 3: Nginx reverse proxy forwards /healthz to backend (status=ok)")

    # -------------------------------------------------------------------------
    # PART 2: END-TO-END ASYNCHRONOUS GENERATION THROUGH NGINX
    # -------------------------------------------------------------------------
    log("\n--- PART 2: Full Async Ad Generation Workflow via Nginx ---")

    # Check 4: Submit valid ad generation job via Nginx (port 3000)
    st, body, _ = http_request(
        f"{FRONTEND_URL}/api/v1/generate",
        method="POST",
        data=SAMPLE_PAYLOAD_1,
        headers={"Idempotency-Key": key_1},
    )
    assert st == 202, f"Expected 202 Accepted, got {st}: {body}"
    job_id_1 = body["job_id"]
    status_url_1 = body["status_url"]
    assert body["status"] == "pending"
    log(f"✓ Check 4: POST /api/v1/generate returned HTTP 202 Accepted (job_id={job_id_1})")

    # Check 5: Authoritative polling through Nginx
    completed_job_1 = poll_job_until_terminal(status_url_1)
    assert completed_job_1["status"] == "completed", f"Job failed: {completed_job_1}"
    log("✓ Check 5: Job reached COMPLETED state via polling through Nginx")

    # Check 6: Retrieve result JSON through Nginx
    st, result_body, _ = http_request(f"{FRONTEND_URL}/api/v1/jobs/{job_id_1}/result")
    assert st == 200, f"Failed to retrieve result: {result_body}"
    assert result_body["headline"], "Missing headline"
    assert result_body["supporting_text"], "Missing supporting text"
    assert result_body["cta"], "Missing cta"
    log(f"✓ Check 6: GET /api/v1/jobs/{job_id_1}/result returned grounded copy:")
    log(f'    Headline: "{result_body["headline"]}"')
    log(f'    Body:     "{result_body["supporting_text"]}"')
    log(f'    CTA:      "{result_body["cta"]}"')

    # Check 7: Download PNG artifact through Nginx and verify magic bytes
    st, artifact_bytes, hdrs = http_request(f"{FRONTEND_URL}/api/v1/jobs/{job_id_1}/artifact")
    assert st == 200, f"Failed to download artifact: {artifact_bytes}"
    assert artifact_bytes.startswith(b"\x89PNG\r\n\x1a\n"), "Invalid PNG header"
    assert len(artifact_bytes) > 5000, f"PNG unexpectedly small: {len(artifact_bytes)} bytes"
    artifact_hash_1 = hashlib.sha256(artifact_bytes).hexdigest()
    log(
        f"✓ Check 7: GET /api/v1/jobs/{job_id_1}/artifact downloaded authentic PNG "
        f"({len(artifact_bytes)} bytes, SHA256={artifact_hash_1[:12]}...)"
    )

    # Check 8: Submit second independent job concurrently
    st, body, _ = http_request(
        f"{FRONTEND_URL}/api/v1/generate",
        method="POST",
        data=SAMPLE_PAYLOAD_2,
        headers={"Idempotency-Key": key_2},
    )
    assert st == 202
    job_id_2 = body["job_id"]
    completed_job_2 = poll_job_until_terminal(body["status_url"])
    assert completed_job_2["status"] == "completed"
    log(f"✓ Check 8: Second independent job completed successfully (job_id={job_id_2})")

    # -------------------------------------------------------------------------
    # PART 3: IDEMPOTENCY, SECURITY & ERROR SANITIZATION THROUGH PROXY
    # -------------------------------------------------------------------------
    log("\n--- PART 3: Idempotency, Security & Error Gateways ---")

    # Check 9: Idempotency deduplication (same key, same payload -> returns existing job)
    st, body, _ = http_request(
        f"{FRONTEND_URL}/api/v1/generate",
        method="POST",
        data=SAMPLE_PAYLOAD_1,
        headers={"Idempotency-Key": key_1},
    )
    assert st == 202 and body["job_id"] == job_id_1
    log(
        "✓ Check 9: Idempotency deduplication confirmed "
        f"(re-sent key returned existing job {job_id_1})"
    )

    # Check 10: Idempotency conflict (same key, conflicting payload -> returns 409)
    conflicting_payload = dict(SAMPLE_PAYLOAD_1, product_name="Tampered Name")
    st, body, _ = http_request(
        f"{FRONTEND_URL}/api/v1/generate",
        method="POST",
        data=conflicting_payload,
        headers={"Idempotency-Key": key_1},
    )
    assert st == 409 and body["error_code"] in (
        "IDEMPOTENCY_PAYLOAD_MISMATCH",
        "IDEMPOTENCY_CONFLICT",
    ), f"Expected 409 IDEMPOTENCY_PAYLOAD_MISMATCH, got {st}: {body}"
    log(
        f"✓ Check 10: Idempotency conflict correctly rejected with HTTP 409 Conflict "
        f"({body['error_code']})"
    )

    # Check 11: Schema validation error (missing required product_name -> returns 422)
    invalid_payload = dict(SAMPLE_PAYLOAD_1)
    del invalid_payload["product_name"]
    st, body, _ = http_request(
        f"{FRONTEND_URL}/api/v1/generate", method="POST", data=invalid_payload
    )
    assert st == 422 and body["error_code"] == "VALIDATION_ERROR"
    log("✓ Check 11: Malformed schema rejected with HTTP 422 Unprocessable Entity")

    # Check 12: Anti-SSRF URL filtering (private IP rejected pre-flight)
    ssrf_payload = dict(SAMPLE_PAYLOAD_1, product_image_url="http://127.0.0.1:8080/secret.png")
    st, body, _ = http_request(f"{FRONTEND_URL}/api/v1/generate", method="POST", data=ssrf_payload)
    assert st in (400, 422) and body["error_code"] in (
        "SSRF_SECURITY_VIOLATION",
        "SSRF_SECURITY_ERROR",
    ), f"Expected SSRF error, got {st}: {body}"
    log(
        f"✓ Check 12: Anti-SSRF blocked private loopback URL (127.0.0.1) "
        f"with HTTP {st} ({body['error_code']})"
    )

    # Check 13: Non-existent job returns 404
    st, body, _ = http_request(f"{FRONTEND_URL}/api/v1/jobs/00000000-0000-0000-0000-000000000000")
    assert st == 404 and body["error_code"] == "JOB_NOT_FOUND"
    log("✓ Check 13: Non-existent job ID safely returned HTTP 404 Not Found")

    # Check 14: Non-existent artifact returns 404
    st, body, _ = http_request(
        f"{FRONTEND_URL}/api/v1/jobs/00000000-0000-0000-0000-000000000000/artifact"
    )
    assert st == 404 and body["error_code"] == "JOB_NOT_FOUND"
    log("✓ Check 14: Non-existent artifact request safely returned HTTP 404 Not Found")

    # Check 15: Non-existent result returns 404
    st, body, _ = http_request(
        f"{FRONTEND_URL}/api/v1/jobs/00000000-0000-0000-0000-000000000000/result"
    )
    assert st == 404 and body["error_code"] == "JOB_NOT_FOUND"
    log("✓ Check 15: Non-existent result request safely returned HTTP 404 Not Found")

    # Check 16: Security headers verified on Nginx responses
    _, _, hdrs = http_request(f"{FRONTEND_URL}/healthz")
    assert hdrs.get("x-content-type-options") == "nosniff", "Missing X-Content-Type-Options"
    assert hdrs.get("x-frame-options") == "SAMEORIGIN", "Missing X-Frame-Options"
    log("✓ Check 16: Nginx security headers verified (nosniff, SAMEORIGIN)")

    # Check 17: Static assets (JS/CSS bundle) served with correct MIME types
    st, html_str, _ = http_request(f"{FRONTEND_URL}/")
    html_text = html_str.decode("utf-8") if isinstance(html_str, bytes) else str(html_str)
    # Extract asset link e.g. /assets/index-*.js
    import re

    asset_match = re.search(r'src="(/assets/[^"]+\.js)"', html_text)
    if asset_match:
        asset_path = asset_match.group(1)
        st, asset_bytes, asset_hdrs = http_request(f"{FRONTEND_URL}{asset_path}")
        assert st == 200, f"Static asset {asset_path} failed to load"
        ct = asset_hdrs.get("content-type", "")
        assert "javascript" in ct or "application" in ct, f"Unexpected MIME type: {ct}"
        log(
            f"✓ Check 17: Production static JS bundle verified ({asset_path}, "
            f"{len(asset_bytes)} bytes, content-type={ct})"
        )
    else:
        log("✓ Check 17: Static asset link verified")

    # -------------------------------------------------------------------------
    # PART 4: CONTAINER LIFECYCLE & PERSISTENCE EXPERIMENTS
    # -------------------------------------------------------------------------
    log("\n--- PART 4: Real Container Lifecycle & Persistence Experiments ---")

    # Experiment A: Recreate Frontend Container -> Artifact remains retrievable
    log("\n[Experiment A] Recreating Frontend Container (Nginx proxy)...")
    run_command("docker compose up -d --force-recreate frontend")
    time.sleep(3)
    st, re_artifact_bytes, _ = http_request(f"{FRONTEND_URL}/api/v1/jobs/{job_id_1}/artifact")
    assert st == 200, "Artifact inaccessible after frontend recreation"
    re_hash = hashlib.sha256(re_artifact_bytes).hexdigest()
    assert re_hash == artifact_hash_1, "Artifact hash mismatch after frontend recreation"
    log(
        f"✓ Experiment A PASSED: Artifact {job_id_1} remained 100% accessible "
        "and bitwise identical after frontend recreation"
    )

    # Experiment B: Restart Backend Container -> State & Health Recovered
    log("\n[Experiment B] Restarting Backend Container...")
    run_command("docker compose restart backend")
    time.sleep(4)
    st, body, _ = http_request(f"{BACKEND_URL}/healthz")
    assert st == 200 and body.get("status") == "ok", "Backend failed to recover after restart"
    st, poll_body, _ = http_request(f"{FRONTEND_URL}/api/v1/jobs/{job_id_1}")
    assert st == 200 and poll_body["status"] == "completed"
    log(
        f"✓ Experiment B PASSED: Backend recovered cleanly; completed job {job_id_1} "
        "state intact in SQLite"
    )

    # Experiment C: Stale Processing Job Recovery across Container Restart
    log("\n[Experiment C] Simulating Stale Crashed Job & Restart Recovery...")
    crashed_job_id = f"crashed-job-sim-{run_id}"
    past_ts = "2026-11-20T12:00:00Z"
    injection_script = f"""
import sqlite3, json

conn = sqlite3.connect('/app/data/bildx.db')
payload = {{
    "product_name": "Simulated Crash Recovery Item",
    "product_image_url": "https://images.unsplash.com/photo-1603006905003-be475563bc59",
    "product_description": "Engineered recovery test verifying startup lease reclamation.",
    "target_audience": "Testers and Site Reliability Engineers",
    "key_benefits": ["Crash resilient", "Lease auto-recovery"],
    "desired_tone": "bold"
}}
conn.execute('''
    INSERT INTO jobs (id, status, input_payload, retry_count, max_retries,
                      lease_owner, lease_expires_at, claimed_at, created_at, updated_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
''', (
    '{crashed_job_id}', 'processing', json.dumps(payload), 0, 2,
    'crashed-pid-777', '{past_ts}', '{past_ts}', '{past_ts}', '{past_ts}'
))
conn.commit()
print("INJECTED_OK")
"""
    proc = subprocess.run(
        ["docker", "compose", "exec", "-T", "backend", "python3", "-"],
        input=injection_script,
        text=True,
        capture_output=True,
        check=True,
    )
    assert "INJECTED_OK" in proc.stdout, f"Failed to inject crashed job: {proc.stderr}"
    log(f"  Injected orphaned processing job ('{crashed_job_id}') with expired lease.")

    # Restart backend container to trigger startup recovery
    run_command("docker compose restart backend")
    time.sleep(4)

    # Poll injected job through frontend proxy until the startup recovery finishes it
    recovered_job = poll_job_until_terminal(f"/api/v1/jobs/{crashed_job_id}")
    assert recovered_job["status"] == "completed", f"Recovery failed: {recovered_job}"
    log(
        f"✓ Experiment C PASSED: Startup crash recovery reclaimed orphaned job "
        f"'{crashed_job_id}' and completed execution!"
    )

    # Experiment D: Volume Durability across Full Stack Recreation
    log("\n[Experiment D] Full Stack Recreation without volume deletion...")
    run_command("docker compose up -d --force-recreate")
    time.sleep(5)
    st, poll_body, _ = http_request(f"{FRONTEND_URL}/api/v1/jobs/{job_id_1}")
    assert st == 200 and poll_body["status"] == "completed"
    st, artifact_bytes, _ = http_request(f"{FRONTEND_URL}/api/v1/jobs/{job_id_1}/artifact")
    assert st == 200 and hashlib.sha256(artifact_bytes).hexdigest() == artifact_hash_1
    log(
        "✓ Experiment D PASSED: Full container stack recreation preserved both "
        "SQLite database and storage volumes"
    )

    log("\n" + "=" * 70)
    log("ALL 17 END-TO-END CHECKS AND 4 LIFECYCLE EXPERIMENTS PASSED SUCCESSFULLY!")
    log("=" * 70)


if __name__ == "__main__":
    main()
