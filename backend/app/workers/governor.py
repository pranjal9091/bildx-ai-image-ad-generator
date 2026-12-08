"""Concurrency governor regulating provider throughput and concurrency semaphores."""

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from app.workers.models import WorkerMetrics

logger = logging.getLogger("bildx.workers.governor")


class ConcurrencyGovernor:
    """Regulates maximum concurrent upstream provider calls using an asyncio.Semaphore.

    Ensures that provider limits are strictly observed while allowing non-provider
    work (such as image downloads, local Pillow compositing, and database transactions)
    to progress in parallel without resource contention.
    """

    def __init__(
        self,
        max_concurrent_provider_calls: int = 3,
        metrics: WorkerMetrics | None = None,
    ) -> None:
        if max_concurrent_provider_calls <= 0:
            raise ValueError("max_concurrent_provider_calls must be a positive integer.")
        self.max_concurrent_provider_calls = max_concurrent_provider_calls
        self.provider_semaphore = asyncio.Semaphore(max_concurrent_provider_calls)
        self.metrics = metrics or WorkerMetrics()

    @asynccontextmanager
    async def guard_provider_call(self) -> AsyncGenerator[None, None]:
        """Async context manager acquiring the provider semaphore only for the LLM turn."""
        await self.provider_semaphore.acquire()
        self.metrics.record_provider_start()
        logger.debug(
            f"Provider call permitted (active: {self.metrics.active_provider_calls}/"
            f"{self.max_concurrent_provider_calls})."
        )
        try:
            yield
        finally:
            self.metrics.record_provider_finish()
            self.provider_semaphore.release()
            logger.debug(
                f"Provider call completed (active: {self.metrics.active_provider_calls}/"
                f"{self.max_concurrent_provider_calls})."
            )
