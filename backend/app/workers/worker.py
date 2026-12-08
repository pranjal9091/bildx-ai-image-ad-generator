"""Async worker task executing the end-to-end ad generation pipeline."""

import asyncio
import logging
import random
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import httpx

from app.ai.services.creative_service import CreativeService
from app.core.config import Settings
from app.core.exceptions import (
    GroundingViolationError,
    ImageDownloadError,
    InvalidImageError,
    ProviderAuthenticationError,
    ProviderPermanentError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    SSRFSecurityError,
)
from app.db.repository import SQLiteJobRepository
from app.models.domain import ErrorCategory, Job
from app.models.schemas import ProductInput
from app.services.image_compositor import CompositionConfig, ImageCompositor
from app.services.image_downloader import ImageDownloader
from app.workers.governor import ConcurrencyGovernor
from app.workers.models import WorkerMetrics, WorkerState

logger = logging.getLogger("bildx.workers.worker")

TRANSIENT_EXCEPTIONS = (
    ProviderTimeoutError,
    ProviderRateLimitError,
    ProviderUnavailableError,
    TimeoutError,
    ConnectionError,
    httpx.TimeoutException,
    httpx.NetworkError,
)


class JobWorker:
    """Independent asynchronous worker task executing claimed generation jobs."""

    def __init__(
        self,
        worker_id: str,
        repository: SQLiteJobRepository,
        creative_service: CreativeService,
        image_downloader: ImageDownloader,
        image_compositor: ImageCompositor,
        governor: ConcurrencyGovernor,
        settings: Settings,
        metrics: WorkerMetrics,
        wakeup_event: asyncio.Event | None = None,
        enable_backoff_sleep: bool = True,
        enable_heartbeat: bool = True,
        queue: asyncio.Queue[str] | None = None,
    ) -> None:
        self.worker_id = worker_id
        self.repository = repository
        self.creative_service = creative_service
        self.image_downloader = image_downloader
        self.image_compositor = image_compositor
        self.governor = governor
        self.settings = settings
        self.metrics = metrics
        self.wakeup_event = wakeup_event or asyncio.Event()
        self.enable_backoff_sleep = enable_backoff_sleep
        self.enable_heartbeat = enable_heartbeat
        self.queue = queue

        self.state = WorkerState.IDLE
        self._stop_requested = False
        self._current_job_id: str | None = None

    def request_stop(self) -> None:
        """Signal worker to cleanly stop after finishing current task."""
        self._stop_requested = True
        self.wakeup_event.set()

    async def extend_current_lease(self, extension_seconds: int | None = None) -> bool:
        """Extend the lease duration of the currently executing job."""
        if not self._current_job_id:
            return False
        secs = extension_seconds or self.settings.job_lease_seconds
        return await self.repository.extend_lease(
            job_id=self._current_job_id,
            worker_id=self.worker_id,
            extension_seconds=secs,
        )

    @asynccontextmanager
    async def _heartbeat_context(self, job_id: str) -> AsyncGenerator[None, None]:
        """Periodically extend the lease if job execution takes a prolonged duration."""
        if not self.enable_heartbeat or self.settings.job_lease_seconds <= 10:
            yield
            return

        stop_event = asyncio.Event()
        heartbeat_interval = max(5.0, self.settings.job_lease_seconds / 3.0)

        async def _heartbeat_loop() -> None:
            while not stop_event.is_set():
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=heartbeat_interval)
                    break
                except TimeoutError:
                    try:
                        extended = await self.repository.extend_lease(
                            job_id=job_id,
                            worker_id=self.worker_id,
                            extension_seconds=self.settings.job_lease_seconds,
                        )
                        if not extended:
                            logger.warning(
                                f"[{job_id}] Heartbeat failed to extend lease "
                                f"for worker '{self.worker_id}'."
                            )
                            break
                    except Exception as err:
                        logger.warning(f"[{job_id}] Lease heartbeat error: {err}")

        hb_task = asyncio.create_task(_heartbeat_loop(), name=f"heartbeat-{job_id}")
        try:
            yield
        finally:
            stop_event.set()
            hb_task.cancel()
            try:
                await hb_task
            except asyncio.CancelledError:
                pass

    async def run(self) -> None:
        """Main worker loop continuously claiming and executing jobs until stopped."""
        logger.info(f"Worker '{self.worker_id}' started.")
        self.state = WorkerState.IDLE

        while not self._stop_requested:
            try:
                # 1. Attempt to claim next eligible pending job from SQLite
                self.state = WorkerState.CLAIMING
                job = await self.repository.claim_pending_job(
                    worker_id=self.worker_id,
                    lease_seconds=self.settings.job_lease_seconds,
                )

                if job is None:
                    # Drain any orphaned or duplicate wakeup token
                    if self.queue is not None and not self.queue.empty():
                        try:
                            self.queue.get_nowait()
                            self.queue.task_done()
                        except (asyncio.QueueEmpty, ValueError):
                            pass

                    # No pending job: wait for wakeup signal or poll interval
                    self.state = WorkerState.IDLE
                    try:
                        await asyncio.wait_for(
                            self.wakeup_event.wait(),
                            timeout=self.settings.worker_poll_interval,
                        )
                        self.wakeup_event.clear()
                    except TimeoutError:
                        pass
                    continue

                # 2. Execute claimed job
                self.state = WorkerState.PROCESSING
                self._current_job_id = job.id
                self.metrics.record_worker_start()

                logger.info(
                    f"Worker '{self.worker_id}' claimed job '{job.id}' "
                    f"(retry_count={job.retry_count}/{job.max_retries})."
                )

                if self.queue is not None and not self.queue.empty():
                    try:
                        self.queue.get_nowait()
                        self.queue.task_done()
                    except (asyncio.QueueEmpty, ValueError):
                        pass

                await self._process_job(job)

            except asyncio.CancelledError:
                logger.info(f"Worker '{self.worker_id}' received cancellation.")
                self.state = WorkerState.STOPPING
                break
            except Exception as e:
                logger.error(f"Unexpected error in worker '{self.worker_id}' loop: {e}")
                await asyncio.sleep(0.5)
            finally:
                if self.state == WorkerState.PROCESSING:
                    self.metrics.record_worker_finish()
                self._current_job_id = None
                self.state = WorkerState.IDLE

        self.state = WorkerState.STOPPED
        logger.info(f"Worker '{self.worker_id}' stopped.")

    async def _process_job(self, job: Job) -> None:
        """Execute the 5-stage ad generation pipeline for a claimed job."""
        download_result: Any = None
        try:
            async with self._heartbeat_context(job.id):
                # Stage 1: Parse input payload
                product_input = ProductInput.model_validate(job.input_payload)

                # Stage 2: Secure image download (outside provider semaphore)
                logger.debug(
                    f"[{job.id}] Downloading product image from '{product_input.image_url}'..."
                )
                download_result = await self.image_downloader.download_image(
                    product_input.image_url
                )

                # Stage 3: AI Creative & optional background generation (strictly guarded)
                logger.debug(f"[{job.id}] Requesting creative copy from AI provider...")
                async with self.governor.guard_provider_call():
                    creative, visual_brief = await self.creative_service.generate_creative(
                        product_input
                    )
                    (
                        bg_image,
                        bg_source,
                    ) = await self.creative_service.generate_background_with_fallback(
                        visual_brief=visual_brief,
                        width=1080,
                        height=1080,
                    )

                # Stage 4: Deterministic Pillow image composition (outside provider semaphore)
                logger.debug(f"[{job.id}] Compositing advertisement PNG...")
                composition_cfg = CompositionConfig(output_dir=self.settings.storage_dir)
                comp_result = self.image_compositor.compose(
                    product_image=download_result.file_path,
                    creative=creative,
                    visual_brief=visual_brief,
                    config=composition_cfg,
                    job_id=job.id,
                    product=product_input,
                    background_image=bg_image,
                    background_source=bg_source,
                )

                # Stage 5: Verify artifact integrity before persisting completion
                if (
                    not comp_result.output_path.exists()
                    or comp_result.output_path.stat().st_size == 0
                ):
                    raise RuntimeError(
                        f"Composited ad artifact '{comp_result.output_path}' "
                        "was not generated or is empty."
                    )

                # Stage 6: Atomically complete job verifying lease ownership
                completed = await self.repository.complete_job_with_lease(
                    job_id=job.id,
                    worker_id=self.worker_id,
                    final_image_path=str(comp_result.output_path),
                    headline=creative.headline,
                    supporting_text=creative.supporting_text,
                    cta=creative.cta,
                    visual_direction=creative.visual_direction,
                    background_source=comp_result.background_source,
                )

                if completed:
                    self.metrics.record_success()
                    logger.info(
                        f"[{job.id}] Successfully completed and persisted "
                        f"by worker '{self.worker_id}'."
                    )
                else:
                    logger.warning(
                        f"[{job.id}] Lease lost by worker '{self.worker_id}' before completion. "
                        "Skipping duplicate completion commit."
                    )

        except Exception as e:
            await self._handle_job_failure(job, e)

        finally:
            # Safe temporary file cleanup
            if download_result and hasattr(download_result, "file_path"):
                try:
                    if download_result.file_path.exists():
                        download_result.file_path.unlink(missing_ok=True)
                except Exception as cleanup_err:
                    logger.debug(f"[{job.id}] Temp file cleanup notice: {cleanup_err}")

    async def _handle_job_failure(self, job: Job, error: Exception) -> None:
        """Triage failures between transient retries and permanent terminal rejections."""
        is_transient = isinstance(error, TRANSIENT_EXCEPTIONS)
        if isinstance(error, ImageDownloadError) and error.status_code in (429, 502, 503, 504):
            is_transient = True

        can_retry = is_transient and (job.retry_count < self.settings.max_retries)

        if can_retry:
            delay = (1.5**job.retry_count) + random.uniform(0.1, 0.4)
            logger.warning(
                f"[{job.id}] Transient error: '{error}'. "
                f"Scheduling retry {job.retry_count + 1}/{self.settings.max_retries} "
                f"in {delay:.2f}s..."
            )
            await self.repository.schedule_job_retry_with_lease(
                job_id=job.id,
                worker_id=self.worker_id,
                retry_count=job.retry_count + 1,
                delay_seconds=delay,
                error_message=str(error),
            )
            self.metrics.record_retry()
            if self.enable_backoff_sleep and delay > 0:
                await asyncio.sleep(delay)
        else:
            # Categorize permanent or exhausted failure
            category = ErrorCategory.SYSTEM_ERROR
            if isinstance(
                error,
                (
                    GroundingViolationError,
                    InvalidImageError,
                    SSRFSecurityError,
                    ProviderAuthenticationError,
                    ProviderPermanentError,
                ),
            ):
                category = ErrorCategory.PERMANENT_VALIDATION

            logger.error(
                f"[{job.id}] Terminal failure on worker '{self.worker_id}' "
                f"({category.value}): {error}"
            )
            await self.repository.fail_job_with_lease(
                job_id=job.id,
                worker_id=self.worker_id,
                error_message=str(error),
                error_category=category,
            )
            self.metrics.record_failure()
