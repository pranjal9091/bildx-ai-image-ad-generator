"""Worker manager coordinating worker pool, in-memory queue, and crash recovery."""

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

from app.ai.services.creative_service import CreativeService
from app.core.config import Settings, get_settings
from app.db.repository import SQLiteJobRepository
from app.models.domain import GenerationStatus, Job
from app.services.image_compositor import ImageCompositor
from app.services.image_downloader import ImageDownloader
from app.workers.governor import ConcurrencyGovernor
from app.workers.models import WorkerMetrics, WorkerState
from app.workers.worker import JobWorker

logger = logging.getLogger("bildx.workers.manager")


class WorkerManager:
    """Orchestrates the background worker pool, in-memory queue, and SQLite persistence.

    Core Architectural Guarantees:
    1. SQLite is the authoritative durable store.
    2. asyncio.Queue serves as an in-process scheduling/wakeup buffer.
    3. If the in-memory queue is saturated, incoming jobs remain durably stored in SQLite
       and are picked up by workers on the next poll cycle without data loss.
    4. At startup, orphaned jobs with expired leases are recovered before worker dispatch.
    5. Clean, graceful shutdown prevents resource leaks and in-flight job corruption.
    """

    def __init__(
        self,
        repository: SQLiteJobRepository,
        creative_service: CreativeService,
        image_downloader: ImageDownloader,
        image_compositor: ImageCompositor,
        governor: ConcurrencyGovernor | None = None,
        settings: Settings | None = None,
        metrics: WorkerMetrics | None = None,
        enable_backoff_sleep: bool = True,
        enable_heartbeat: bool = True,
    ) -> None:
        self.repository = repository
        self.creative_service = creative_service
        self.image_downloader = image_downloader
        self.image_compositor = image_compositor
        self.settings = settings or get_settings()
        self.metrics = metrics or WorkerMetrics()
        self.governor = governor or ConcurrencyGovernor(
            max_concurrent_provider_calls=self.settings.max_concurrent_provider_calls,
            metrics=self.metrics,
        )
        self.enable_backoff_sleep = enable_backoff_sleep
        self.enable_heartbeat = enable_heartbeat

        # In-memory scheduling buffer
        self.queue: asyncio.Queue[str] = asyncio.Queue(maxsize=self.settings.queue_capacity)

        # Worker tasks and control state
        self.workers: list[JobWorker] = []
        self.worker_tasks: list[asyncio.Task[None]] = []
        self.dispatcher_task: asyncio.Task[None] | None = None
        self._is_running = False

    @property
    def is_running(self) -> bool:
        """Return True if worker manager pool is actively running."""
        return self._is_running

    def get_queue_depth(self) -> int:
        """Return current in-memory queue depth."""
        return self.queue.qsize()

    def get_metrics(self) -> dict[str, Any]:
        """Return full telemetry snapshot including queue depth and active worker states."""
        metrics_dict = self.metrics.to_dict()
        metrics_dict.update(
            {
                "queue_depth": self.queue.qsize(),
                "queue_capacity": self.settings.queue_capacity,
                "configured_workers": self.settings.max_workers,
                "max_concurrent_provider_calls": self.governor.max_concurrent_provider_calls,
                "is_running": self._is_running,
                "worker_states": {w.worker_id: w.state.value for w in self.workers},
            }
        )
        return metrics_dict

    def notify_workers(self) -> None:
        """Signal all idle workers that new claimable jobs may be available."""
        for worker in self.workers:
            worker.wakeup_event.set()

    async def recover_leases(self) -> int:
        """Manually trigger expired lease recovery against SQLite."""
        recovered = await self.repository.recover_expired_leases()
        if recovered > 0:
            self.metrics.record_lease_recovery(recovered)
            logger.info(f"Reclaimed {recovered} expired job lease(s).")
        return recovered

    async def start(self) -> None:
        """Initialize worker subsystem, execute crash recovery, and spawn worker tasks."""
        if self._is_running:
            logger.warning("WorkerManager is already running.")
            return

        self._is_running = True
        logger.info(
            f"Starting WorkerManager (workers={self.settings.max_workers}, "
            f"queue_capacity={self.settings.queue_capacity}, "
            f"max_provider_concurrency={self.governor.max_concurrent_provider_calls})."
        )

        # 1. Startup Crash Recovery: reclaim orphaned jobs from prior unexpected crashes
        try:
            recovered_count = await self.repository.recover_expired_leases()
            if recovered_count > 0:
                self.metrics.record_lease_recovery(recovered_count)
                logger.info(
                    f"Startup Crash Recovery: successfully reclaimed "
                    f"{recovered_count} orphaned job(s)."
                )
        except Exception as e:
            logger.error(f"Startup crash recovery encountered an error: {e}")

        # 2. Spawn worker tasks
        self.workers.clear()
        self.worker_tasks.clear()
        for i in range(self.settings.max_workers):
            worker = JobWorker(
                worker_id=f"worker-{i + 1}",
                repository=self.repository,
                creative_service=self.creative_service,
                image_downloader=self.image_downloader,
                image_compositor=self.image_compositor,
                governor=self.governor,
                settings=self.settings,
                metrics=self.metrics,
                queue=self.queue,
                enable_backoff_sleep=self.enable_backoff_sleep,
                enable_heartbeat=self.enable_heartbeat,
            )
            self.workers.append(worker)
            task = asyncio.create_task(worker.run(), name=f"worker-{i + 1}")
            self.worker_tasks.append(task)

        # 3. Start background dispatcher loop
        self.dispatcher_task = asyncio.create_task(
            self._dispatcher_loop(), name="worker-dispatcher"
        )

        # 4. Notify workers to check for existing pending jobs
        self.notify_workers()

    async def stop(self, timeout: float = 5.0) -> None:
        """Gracefully stop all worker tasks and the dispatcher loop."""
        if not self._is_running:
            return

        logger.info("Stopping WorkerManager...")
        self._is_running = False

        # 1. Stop background dispatcher loop
        if self.dispatcher_task and not self.dispatcher_task.done():
            self.dispatcher_task.cancel()
            try:
                await self.dispatcher_task
            except asyncio.CancelledError:
                pass
            self.dispatcher_task = None

        # 2. Request clean stop on all workers
        for worker in self.workers:
            worker.request_stop()

        # 3. Await worker task completion with timeout
        if self.worker_tasks:
            done, pending = await asyncio.wait(self.worker_tasks, timeout=timeout)
            for task in pending:
                logger.warning(
                    f"Task '{task.get_name()}' did not finish within timeout; cancelling."
                )
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        self.worker_tasks.clear()
        self.workers.clear()
        # Brief yield to let pending threadsafe callbacks drain
        await asyncio.sleep(0.02)
        logger.info("WorkerManager stopped cleanly.")

    async def submit_job(self, job: Job) -> Job:
        """Submit a job for asynchronous execution.

        Persists job to SQLite if not already stored, records submission telemetry,
        and signals worker wakeup. Handles in-memory queue saturation safely without job loss.
        """
        # Ensure job is persisted in SQLite
        existing = await self.repository.get_job(job.id)
        if existing is None:
            await self.repository.create_job(job)
            self.metrics.record_job_submitted()
            try:
                self.queue.put_nowait(job.id)
            except asyncio.QueueFull:
                logger.warning(
                    f"In-memory queue is full (capacity={self.settings.queue_capacity}). "
                    f"Job '{job.id}' remains safely persisted in SQLite and will be dispatched."
                )
        elif existing.status == GenerationStatus.PENDING and self.queue.empty():
            try:
                self.queue.put_nowait(job.id)
            except asyncio.QueueFull:
                pass

        # Wake idle workers immediately
        self.notify_workers()
        return job

    async def wait_until_idle(self, timeout: float = 30.0, poll_interval: float = 0.05) -> None:
        """Wait until all workers are idle, in-memory queue is empty, and no claimable jobs remain.

        Useful for test synchronization and deterministic verification scripts.
        """
        deadline = datetime.now(UTC).timestamp() + timeout
        while datetime.now(UTC).timestamp() < deadline:
            # Check worker states
            all_idle = all(w.state in (WorkerState.IDLE, WorkerState.STOPPED) for w in self.workers)
            no_active_provider = self.metrics.active_provider_calls == 0
            no_active_workers = self.metrics.active_workers == 0

            queue_empty = self.queue.empty()

            # Check SQLite claimable jobs
            claimable = await self.repository.get_claimable_jobs(limit=1)
            no_pending_jobs = len(claimable) == 0

            if (
                all_idle
                and no_active_provider
                and no_active_workers
                and no_pending_jobs
                and queue_empty
            ):
                return

            await asyncio.sleep(poll_interval)

        raise TimeoutError(
            f"WorkerManager failed to reach idle state within {timeout}s. "
            f"Active workers: {self.metrics.active_workers}, "
            f"Active provider calls: {self.metrics.active_provider_calls}, "
            f"Queue depth: {self.queue.qsize()}."
        )

    async def _dispatcher_loop(self) -> None:
        """Background loop periodically reclaiming expired leases and feeding idle workers."""
        logger.debug("Worker dispatcher loop started.")
        while self._is_running:
            try:
                # 1. Recover any expired leases from crashing/stalled workers
                recovered = await self.repository.recover_expired_leases()
                if recovered > 0:
                    self.metrics.record_lease_recovery(recovered)
                    logger.info(f"Dispatcher recovered {recovered} expired lease(s).")

                # 2. Query SQLite for claimable jobs (pending or due retries)
                if self.queue.empty():
                    claimable = await self.repository.get_claimable_jobs(
                        limit=self.settings.queue_capacity
                    )
                    if claimable:
                        for c_job in claimable:
                            try:
                                self.queue.put_nowait(c_job.id)
                            except asyncio.QueueFull:
                                break
                        self.notify_workers()

                # Sleep until next poll interval
                await asyncio.sleep(self.settings.worker_poll_interval)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in dispatcher loop: {e}")
                await asyncio.sleep(self.settings.worker_poll_interval)

        logger.debug("Worker dispatcher loop exited.")
