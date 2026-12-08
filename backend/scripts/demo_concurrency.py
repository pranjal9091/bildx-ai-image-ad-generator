"""Deterministic 5-scenario concurrency, resilience, and capacity demonstration script.

Runs cleanly offline against FakeProvider & SQLite without external network dependencies:
  (a) Concurrent success under bounded provider semaphore cap (10 jobs, peak <= cap)
  (b) Partial failure isolation (1 permanent failure among successes without stalling peers)
  (c) Idempotent retry deduplication (same Idempotency-Key sent 5x -> 1 job, 1 provider call)
  (d) Over-capacity burst protection (deterministic HTTP 429 CAPACITY_EXCEEDED responses)
  (e) Transient error retry recovery (timeout on attempt 1 -> retries and succeeds on attempt 2)
"""

import asyncio
import logging
import shutil
import socket
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from httpx import ASGITransport
from PIL import Image, ImageDraw

# Ensure script works regardless of cwd (backend/ or repo root)
BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.ai.providers.fake import FakeProvider, FakeSimulationMode  # noqa: E402
from app.ai.schemas import CreativeOutput  # noqa: E402
from app.ai.services.creative_service import CreativeService  # noqa: E402
from app.api.deps import get_cached_settings  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.exceptions import (  # noqa: E402
    ProviderPermanentError,
    ProviderTimeoutError,
)
from app.db.database import init_db  # noqa: E402
from app.db.repository import SQLiteJobRepository  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models.domain import ErrorCategory, GenerationStatus, Job  # noqa: E402
from app.models.schemas import ProductInput  # noqa: E402
from app.services.image_compositor import ImageCompositor  # noqa: E402
from app.services.image_downloader import DownloadedImage  # noqa: E402
from app.workers.governor import ConcurrencyGovernor  # noqa: E402
from app.workers.manager import WorkerManager  # noqa: E402

logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

DEMO_PRODUCTS = [
    {
        "name": "AeroGlide Elite Runners",
        "desc": "Engineered for marathon runners with breathable mesh.",
        "audience": "Marathon runners and athletes",
        "benefits": ["Ultralight carbon plate", "Breathable mesh upper"],
        "tone": "energetic",
        "color": (239, 68, 68, 255),
    },
    {
        "name": "AeroPulse Chrono Watch",
        "desc": "Titanium smartwatch with sapphire glass and GPS.",
        "audience": "Professionals and fitness enthusiasts",
        "benefits": ["Titanium casing", "Dual-frequency GPS tracking"],
        "tone": "premium",
        "color": (59, 130, 246, 255),
    },
    {
        "name": "Veloce Artisanal Espresso",
        "desc": "15-bar Italian espresso machine with PID temp control.",
        "audience": "Coffee aficionados and home baristas",
        "benefits": ["PID temperature control", "Commercial steam wand"],
        "tone": "warm",
        "color": (217, 119, 6, 255),
    },
    {
        "name": "ZenDesk Ergo Stand",
        "desc": "Solid oak dual-motor electric standing desk.",
        "audience": "Remote workers and creative professionals",
        "benefits": ["Dual-motor smooth lift", "Solid sustainable oak top"],
        "tone": "minimalist",
        "color": (16, 185, 129, 255),
    },
    {
        "name": "NovaSonic Pro ANC Headphones",
        "desc": "Studio-grade wireless over-ear noise-cancelling headphones.",
        "audience": "Audiophiles, travelers, and commuters",
        "benefits": ["Hybrid active noise cancelling", "40mm beryllium drivers"],
        "tone": "modern",
        "color": (139, 92, 246, 255),
    },
    {
        "name": "AuraGlow Smart Lamp",
        "desc": "Circadian smart lighting system with ambient sensor.",
        "audience": "Home designers and biohackers",
        "benefits": ["Natural circadian rhythm support", "16M color palette"],
        "tone": "playful",
        "color": (236, 72, 153, 255),
    },
    {
        "name": "HydroPure Insulated Bottle",
        "desc": "Triple-wall stainless steel vacuum insulated water bottle.",
        "audience": "Outdoor adventurers and gym enthusiasts",
        "benefits": ["Triple-wall vacuum insulation", "Leak-proof chug cap"],
        "tone": "urgent",
        "color": (20, 184, 166, 255),
    },
    {
        "name": "EchoBeam Portable Projector",
        "desc": "Ultra-bright 1080p pocket laser cinema projector.",
        "audience": "Movie lovers, gamers, and travelers",
        "benefits": ["Auto-keystone focus", "Built-in 360 audio speaker"],
        "tone": "bold",
        "color": (245, 158, 11, 255),
    },
    {
        "name": "TerraGrip Trail Hiking Boots",
        "desc": "Waterproof Vibram-sole all-weather mountain trekking boots.",
        "audience": "Hikers, backpackers, and mountaineers",
        "benefits": ["Vibram Megagrip traction", "Gore-Tex breathable barrier"],
        "tone": "energetic",
        "color": (120, 53, 15, 255),
    },
    {
        "name": "PureBreeze HEPA Air Purifier",
        "desc": "Medical-grade H13 True HEPA silent room air purifier.",
        "audience": "Families, allergy sufferers, and pet owners",
        "benefits": ["H13 True HEPA filtration", "Whisper-quiet sleep mode"],
        "tone": "calm",
        "color": (71, 85, 105, 255),
    },
]


def create_synthetic_product_image(dest_path: Path, color: tuple[int, int, int, int]) -> Path:
    """Generate a clean synthetic hero asset PNG."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", (450, 450), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([(30, 30), (420, 420)], radius=40, fill=color)
    draw.rounded_rectangle(
        [(60, 60), (390, 390)],
        radius=30,
        fill=(255, 255, 255, 40),
        outline=(255, 255, 255, 120),
        width=3,
    )
    draw.ellipse([(150, 150), (300, 300)], fill=(255, 255, 255, 60))
    img.save(dest_path, format="PNG")
    return dest_path


class DemoMockDownloader:
    """Offline downloader returning isolated working copies of synthetic hero PNGs."""

    def __init__(self, asset_map: dict[str, Path], default_asset: Path | None = None) -> None:
        self.asset_map = asset_map
        self.default_asset = default_asset

    async def download_image(self, url: str) -> DownloadedImage:
        source_path = self.asset_map.get(url) or self.default_asset
        if not source_path or not source_path.exists():
            raise FileNotFoundError(f"Demo image for URL '{url}' not found.")

        temp_path = source_path.parent / f"work_{uuid4().hex[:8]}.png"
        shutil.copy(source_path, temp_path)
        return DownloadedImage(
            file_path=temp_path,
            format="PNG",
            width=450,
            height=450,
            size_bytes=temp_path.stat().st_size,
        )


@contextmanager
def offline_demo_dns() -> Iterator[None]:
    """Resolve example.com deterministically offline for API pre-flight URL validation."""
    orig_getaddrinfo = socket.getaddrinfo

    def _stub_getaddrinfo(
        host: Any,
        port: Any,
        family: int = 0,
        type: int = 0,
        proto: int = 0,
        flags: int = 0,
    ) -> list[Any]:
        host_str = host.decode("utf-8") if isinstance(host, bytes) else str(host or "")
        normalized = host_str.strip().lower().rstrip(".")
        if normalized == "example.com" or normalized.endswith(".example.com"):
            resolved_port = int(port) if port else 443
            return [
                (
                    socket.AF_INET,
                    socket.SOCK_STREAM,
                    socket.IPPROTO_TCP,
                    "",
                    ("93.184.216.34", resolved_port),
                )
            ]
        return orig_getaddrinfo(host, port, family, type, proto, flags)

    socket.getaddrinfo = _stub_getaddrinfo  # type: ignore[assignment]
    try:
        yield
    finally:
        socket.getaddrinfo = orig_getaddrinfo  # type: ignore[assignment]


def _make_job(job_id: str, prod: dict[str, Any], url: str, max_retries: int = 2) -> Job:
    return Job(
        id=job_id,
        status=GenerationStatus.PENDING,
        max_retries=max_retries,
        input_payload={
            "image_url": url,
            "product_name": prod["name"],
            "product_description": prod["desc"],
            "target_audience": prod["audience"],
            "key_benefits": prod["benefits"],
            "desired_tone": prod["tone"],
        },
    )


async def scenario_a_concurrent_success(demo_root: Path) -> dict[str, str]:
    """(a) 10+ concurrent jobs succeed while strictly respecting provider semaphore cap."""
    work_dir = demo_root / "scenario_a"
    db_path = work_dir / "scenario_a.db"
    storage_dir = work_dir / "ads"
    images_dir = work_dir / "inputs"
    storage_dir.mkdir(parents=True, exist_ok=True)
    await init_db(db_path)

    repo = SQLiteJobRepository(db_path=db_path)
    url_map: dict[str, Path] = {}
    for i, prod in enumerate(DEMO_PRODUCTS):
        url = f"https://example.com/products/prod_{i + 1}.png"
        img_dest = images_dir / f"prod_{i + 1}.png"
        url_map[url] = create_synthetic_product_image(img_dest, prod["color"])

    provider = FakeProvider(mode=FakeSimulationMode.SUCCESS, delay_seconds=0.10)
    service = CreativeService(provider=provider, max_retries=1, enable_backoff_sleep=False)
    downloader = DemoMockDownloader(url_map)
    compositor = ImageCompositor()

    max_workers = 4
    max_cap = 2
    settings = Settings(
        app_env="testing",
        debug=False,
        db_path=db_path,
        storage_dir=storage_dir,
        max_workers=max_workers,
        max_concurrent_provider_calls=max_cap,
        queue_capacity=20,
        worker_poll_interval=0.02,
        job_lease_seconds=30,
        max_retries=2,
    )
    gov = ConcurrencyGovernor(max_concurrent_provider_calls=max_cap)
    mgr = WorkerManager(
        repository=repo,
        creative_service=service,
        image_downloader=downloader,  # type: ignore[arg-type]
        image_compositor=compositor,
        governor=gov,
        settings=settings,
        metrics=gov.metrics,
        enable_backoff_sleep=False,
    )

    t0 = time.perf_counter()
    await mgr.start()
    job_ids: list[str] = []
    for i, prod in enumerate(DEMO_PRODUCTS):
        jid = f"scena-job-{i + 1:02d}"
        await mgr.submit_job(_make_job(jid, prod, f"https://example.com/products/prod_{i + 1}.png"))
        job_ids.append(jid)

    await mgr.wait_until_idle(timeout=20.0)
    elapsed = time.perf_counter() - t0
    await mgr.stop(timeout=2.0)

    metrics = mgr.get_metrics()
    assert metrics["total_jobs_succeeded"] == 10, f"Expected 10 successes, got {metrics}"
    assert metrics["total_jobs_failed"] == 0, f"Unexpected failure in scenario (a): {metrics}"
    assert metrics["peak_concurrent_provider_calls"] <= max_cap, (
        f"Semaphore cap exceeded: {metrics['peak_concurrent_provider_calls']} > {max_cap}"
    )
    for jid in job_ids:
        rec = await repo.get_job(jid)
        assert rec is not None and rec.status == GenerationStatus.COMPLETED
        assert rec.final_image_path and Path(rec.final_image_path).exists()

    peak_p = metrics["peak_concurrent_provider_calls"]
    return {
        "scenario": "(a) Concurrent Success",
        "status": "PASS",
        "detail": f"10/10 done in {elapsed:.2f}s | peak provider {peak_p}/{max_cap}",
    }


async def scenario_b_failure_isolation(demo_root: Path) -> dict[str, str]:
    """(b) One permanent provider failure fails fast while peer jobs complete intact."""
    work_dir = demo_root / "scenario_b"
    db_path = work_dir / "scenario_b.db"
    storage_dir = work_dir / "ads"
    images_dir = work_dir / "inputs"
    storage_dir.mkdir(parents=True, exist_ok=True)
    await init_db(db_path)

    repo = SQLiteJobRepository(db_path=db_path)
    default_img = create_synthetic_product_image(images_dir / "shared.png", (59, 130, 246, 255))
    downloader = DemoMockDownloader({}, default_asset=default_img)

    provider = FakeProvider(mode=FakeSimulationMode.SUCCESS, delay_seconds=0.05)
    doomed_calls = 0
    orig_generate = provider.generate_ad_copy

    async def targeted_failure_copy(product: ProductInput) -> CreativeOutput:
        nonlocal doomed_calls
        if "DOOMED" in product.product_name:
            doomed_calls += 1
            raise ProviderPermanentError("Simulated permanent upstream policy rejection.")
        return await orig_generate(product)

    provider.generate_ad_copy = targeted_failure_copy  # type: ignore[method-assign]
    service = CreativeService(
        provider=provider, max_retries=2, base_delay=0.0, enable_backoff_sleep=False
    )

    settings = Settings(
        app_env="testing",
        debug=False,
        db_path=db_path,
        storage_dir=storage_dir,
        max_workers=3,
        max_concurrent_provider_calls=2,
        queue_capacity=10,
        worker_poll_interval=0.02,
        max_retries=2,
    )
    gov = ConcurrencyGovernor(max_concurrent_provider_calls=2)
    mgr = WorkerManager(
        repository=repo,
        creative_service=service,
        image_downloader=downloader,  # type: ignore[arg-type]
        image_compositor=ImageCompositor(),
        governor=gov,
        settings=settings,
        metrics=gov.metrics,
        enable_backoff_sleep=False,
    )

    await mgr.start()
    specs = [
        ("scenb-ok-1", DEMO_PRODUCTS[0]),
        ("scenb-fail", {**DEMO_PRODUCTS[1], "name": "DOOMED Bad Request Product"}),
        ("scenb-ok-2", DEMO_PRODUCTS[2]),
        ("scenb-ok-3", DEMO_PRODUCTS[3]),
    ]
    for jid, prod in specs:
        await mgr.submit_job(_make_job(jid, prod, f"https://example.com/{jid}.png"))

    await mgr.wait_until_idle(timeout=15.0)
    await mgr.stop(timeout=2.0)

    failed_rec = await repo.get_job("scenb-fail")
    assert failed_rec is not None
    assert failed_rec.status == GenerationStatus.FAILED
    assert failed_rec.error_category in (
        ErrorCategory.PERMANENT_VALIDATION,
        ErrorCategory.PROVIDER_FAULT,
    )
    assert doomed_calls == 1, f"Expected 1 provider call before fail-fast, got {doomed_calls}"
    assert failed_rec.retry_count == 0

    ok_count = 0
    for ok_id in ("scenb-ok-1", "scenb-ok-2", "scenb-ok-3"):
        rec = await repo.get_job(ok_id)
        assert rec is not None and rec.status == GenerationStatus.COMPLETED
        assert rec.final_image_path and Path(rec.final_image_path).exists()
        ok_count += 1

    return {
        "scenario": "(b) Failure Isolation",
        "status": "PASS",
        "detail": (f"{ok_count}/3 peers completed | 1 failed fast (provider calls={doomed_calls})"),
    }


async def scenario_c_idempotency_dedup(demo_root: Path) -> dict[str, str]:
    """(c) Submitting identical Idempotency-Key 5x creates 1 job and calls provider once."""
    work_dir = demo_root / "scenario_c"
    db_path = work_dir / "scenario_c.db"
    storage_dir = work_dir / "ads"
    images_dir = work_dir / "inputs"
    storage_dir.mkdir(parents=True, exist_ok=True)
    await init_db(db_path)

    repo = SQLiteJobRepository(db_path=db_path)
    default_img = create_synthetic_product_image(images_dir / "idem.png", (16, 185, 129, 255))
    downloader = DemoMockDownloader({}, default_asset=default_img)

    provider = FakeProvider(mode=FakeSimulationMode.SUCCESS, delay_seconds=0.05)
    provider_calls = 0
    orig_generate = provider.generate_ad_copy

    async def counted_generate(product: ProductInput) -> CreativeOutput:
        nonlocal provider_calls
        provider_calls += 1
        return await orig_generate(product)

    provider.generate_ad_copy = counted_generate  # type: ignore[method-assign]
    service = CreativeService(provider=provider, max_retries=1, enable_backoff_sleep=False)

    settings = Settings(
        app_env="testing",
        debug=False,
        db_path=db_path,
        storage_dir=storage_dir,
        max_workers=2,
        max_concurrent_provider_calls=2,
        queue_capacity=10,
        worker_poll_interval=0.02,
    )
    gov = ConcurrencyGovernor(max_concurrent_provider_calls=2)
    mgr = WorkerManager(
        repository=repo,
        creative_service=service,
        image_downloader=downloader,  # type: ignore[arg-type]
        image_compositor=ImageCompositor(),
        governor=gov,
        settings=settings,
        metrics=gov.metrics,
        enable_backoff_sleep=False,
    )

    app = create_app(settings=settings)
    app.dependency_overrides[get_cached_settings] = lambda: settings
    app.state.repository = repo
    app.state.worker_manager = mgr

    payload = {
        "product_image_url": "https://example.com/idem.png",
        "product_name": "ZenDesk Ergo Stand",
        "product_description": "Solid oak dual-motor electric standing desk.",
        "target_audience": "Remote workers and designers",
        "key_benefits": ["Dual-motor smooth lift", "Solid oak desktop"],
        "desired_tone": "minimalist",
    }
    headers = {"Idempotency-Key": "demo-idem-key-5x"}

    with offline_demo_dns():
        async with app.router.lifespan_context(app):
            transport = ASGITransport(app=app, raise_app_exceptions=False)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                responses = await asyncio.gather(
                    *[
                        client.post("/api/v1/generate", json=payload, headers=headers)
                        for _ in range(5)
                    ]
                )
                assert all(r.status_code == 202 for r in responses)
                unique_ids = {r.json()["job_id"] for r in responses}
                assert len(unique_ids) == 1, f"Expected 1 deduplicated job ID, got {unique_ids}"

                await mgr.wait_until_idle(timeout=15.0)
                only_id = next(iter(unique_ids))
                rec = await repo.get_job(only_id)
                assert rec is not None and rec.status == GenerationStatus.COMPLETED

    assert provider_calls == 1, f"Expected provider called once, got {provider_calls}"
    return {
        "scenario": "(c) Idempotency (5x)",
        "status": "PASS",
        "detail": f"5 HTTP 202s -> 1 unique job_id | provider calls={provider_calls}",
    }


async def scenario_d_capacity_rejection(demo_root: Path) -> dict[str, str]:
    """(d) Over-capacity burst cleanly returns HTTP 429 CAPACITY_EXCEEDED without drops."""
    work_dir = demo_root / "scenario_d"
    db_path = work_dir / "scenario_d.db"
    storage_dir = work_dir / "ads"
    images_dir = work_dir / "inputs"
    storage_dir.mkdir(parents=True, exist_ok=True)
    await init_db(db_path)

    repo = SQLiteJobRepository(db_path=db_path)
    default_img = create_synthetic_product_image(images_dir / "cap.png", (139, 92, 246, 255))
    downloader = DemoMockDownloader({}, default_asset=default_img)
    provider = FakeProvider(mode=FakeSimulationMode.SUCCESS, delay_seconds=0.25)
    service = CreativeService(provider=provider, max_retries=1, enable_backoff_sleep=False)

    max_active = 2
    settings = Settings(
        app_env="testing",
        debug=False,
        db_path=db_path,
        storage_dir=storage_dir,
        max_workers=1,
        max_concurrent_provider_calls=1,
        queue_capacity=20,
        max_active_jobs=max_active,
        worker_poll_interval=0.02,
    )
    gov = ConcurrencyGovernor(max_concurrent_provider_calls=1)
    mgr = WorkerManager(
        repository=repo,
        creative_service=service,
        image_downloader=downloader,  # type: ignore[arg-type]
        image_compositor=ImageCompositor(),
        governor=gov,
        settings=settings,
        metrics=gov.metrics,
        enable_backoff_sleep=False,
    )

    app = create_app(settings=settings)
    app.dependency_overrides[get_cached_settings] = lambda: settings
    app.state.repository = repo
    app.state.worker_manager = mgr

    with offline_demo_dns():
        async with app.router.lifespan_context(app):
            transport = ASGITransport(app=app, raise_app_exceptions=False)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                responses = await asyncio.gather(
                    *[
                        client.post(
                            "/api/v1/generate",
                            json={
                                "product_image_url": f"https://example.com/cap_{i}.png",
                                "product_name": f"NovaSonic Model {i}",
                                "product_description": "Wireless ANC studio monitor headphones.",
                                "target_audience": "Audio engineers",
                                "key_benefits": ["Hybrid ANC", "Lossless monitoring"],
                                "desired_tone": "modern",
                            },
                        )
                        for i in range(5)
                    ]
                )
                codes = [r.status_code for r in responses]
                accepted = sum(1 for c in codes if c == 202)
                rejected_429 = [r for r in responses if r.status_code == 429]
                assert accepted == max_active, f"Expected {max_active} accepted, got {codes}"
                assert len(rejected_429) == 3, f"Expected 3 HTTP 429 responses, got {codes}"
                assert all(r.json()["error_code"] == "CAPACITY_EXCEEDED" for r in rejected_429)

                await mgr.wait_until_idle(timeout=15.0)
                active_left = await repo.count_active_jobs()
                assert active_left == 0

    return {
        "scenario": "(d) Capacity Guard (429)",
        "status": "PASS",
        "detail": "Burst of 5 -> 2 accepted (202), 3 rejected (429 CAPACITY_EXCEEDED)",
    }


async def scenario_e_transient_retry_recovery(demo_root: Path) -> dict[str, str]:
    """(e) Transient ProviderTimeoutError on attempt 1 retries and recovers cleanly."""
    work_dir = demo_root / "scenario_e"
    db_path = work_dir / "scenario_e.db"
    storage_dir = work_dir / "ads"
    images_dir = work_dir / "inputs"
    storage_dir.mkdir(parents=True, exist_ok=True)
    await init_db(db_path)

    repo = SQLiteJobRepository(db_path=db_path)
    default_img = create_synthetic_product_image(images_dir / "retry.png", (245, 158, 11, 255))
    downloader = DemoMockDownloader({}, default_asset=default_img)

    provider = FakeProvider(mode=FakeSimulationMode.SUCCESS, delay_seconds=0.04)
    attempts = 0
    orig_generate = provider.generate_ad_copy

    async def flaky_once(product: ProductInput) -> CreativeOutput:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise ProviderTimeoutError("Simulated transient gateway timeout on attempt 1.")
        return await orig_generate(product)

    provider.generate_ad_copy = flaky_once  # type: ignore[method-assign]
    service = CreativeService(
        provider=provider, max_retries=2, base_delay=0.0, enable_backoff_sleep=False
    )

    settings = Settings(
        app_env="testing",
        debug=False,
        db_path=db_path,
        storage_dir=storage_dir,
        max_workers=1,
        max_concurrent_provider_calls=1,
        queue_capacity=10,
        worker_poll_interval=0.02,
        max_retries=2,
    )
    gov = ConcurrencyGovernor(max_concurrent_provider_calls=1)
    mgr = WorkerManager(
        repository=repo,
        creative_service=service,
        image_downloader=downloader,  # type: ignore[arg-type]
        image_compositor=ImageCompositor(),
        governor=gov,
        settings=settings,
        metrics=gov.metrics,
        enable_backoff_sleep=False,
    )

    await mgr.start()
    jid = "scene-retry-01"
    await mgr.submit_job(_make_job(jid, DEMO_PRODUCTS[7], "https://example.com/retry.png"))
    await mgr.wait_until_idle(timeout=15.0)
    await mgr.stop(timeout=2.0)

    rec = await repo.get_job(jid)
    assert rec is not None and rec.status == GenerationStatus.COMPLETED
    assert rec.final_image_path and Path(rec.final_image_path).exists()
    assert attempts == 2, f"Expected 2 attempts (1 fail + 1 retry), got {attempts}"

    return {
        "scenario": "(e) Transient Retry",
        "status": "PASS",
        "detail": f"Recovered after timeout (provider attempts={attempts}) -> COMPLETED",
    }


async def run_all_scenarios() -> int:
    """Execute all 5 resilience & concurrency scenarios and print summary table."""
    print("\n" + "=" * 92)
    print(" BILDX AI — 5-SCENARIO CONCURRENCY, FAILURE ISOLATION & CAPACITY DEMONSTRATION")
    print("=" * 92)

    demo_root = BACKEND_ROOT / "data" / "demo_concurrency"
    if demo_root.exists():
        shutil.rmtree(demo_root)
    demo_root.mkdir(parents=True, exist_ok=True)

    runners = [
        scenario_a_concurrent_success,
        scenario_b_failure_isolation,
        scenario_c_idempotency_dedup,
        scenario_d_capacity_rejection,
        scenario_e_transient_retry_recovery,
    ]

    results: list[dict[str, str]] = []
    any_failed = False

    for runner in runners:
        name = runner.__name__
        try:
            res = await runner(demo_root)
            results.append(res)
            print(f"  [PASS] {res['scenario']:<26} -> {res['detail']}")
        except Exception as exc:
            any_failed = True
            results.append({"scenario": name, "status": "FAIL", "detail": str(exc)})
            print(f"  [FAIL] {name:<26} -> {exc}")

    print("\n" + "-" * 92)
    header = f"{'Scenario':<28} | {'Status':<6} | {'Observed Verification Detail'}"
    print(header)
    print("-" * 92)
    for row in results:
        print(f"{row['scenario']:<28} | {row['status']:<6} | {row['detail']}")
    print("=" * 92 + "\n")

    return 1 if any_failed else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_all_scenarios()))
