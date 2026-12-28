"""
限流器和节流机制模块

提供LLM调用限流、数据存储节流等功能，优化性能和资源使用。
"""

import asyncio
from collections import deque
from collections.abc import Callable, Coroutine
from datetime import datetime, timedelta
from typing import Any, TypeVar

from astrbot.api import logger

T = TypeVar("T")


class RateLimiter:
    """
    限流器 - 限制单位时间内的调用次数

    使用令牌桶算法实现平滑限流。
    """

    def __init__(self, max_calls: int = 10, time_window: float = 60.0):
        """
        初始化限流器

        Args:
            max_calls: 时间窗口内最大调用次数
            time_window: 时间窗口（秒）
        """
        self.max_calls = max_calls
        self.time_window = time_window
        self._call_times: deque[datetime] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self) -> bool:
        """
        尝试获取调用许可

        Returns:
            是否获得许可
        """
        async with self._lock:
            now = datetime.now()

            # 清理过期的调用记录
            cutoff = now - timedelta(seconds=self.time_window)
            while self._call_times and self._call_times[0] < cutoff:
                self._call_times.popleft()

            # 检查是否超过限制
            if len(self._call_times) >= self.max_calls:
                logger.debug(
                    f"[RateLimiter] 限流触发: {len(self._call_times)}/{self.max_calls}"
                )
                return False

            # 记录本次调用
            self._call_times.append(now)
            return True

    async def wait_for_acquire(self, timeout: float | None = None) -> bool:
        """
        等待获取调用许可

        Args:
            timeout: 超时时间（秒），None表示无限等待

        Returns:
            是否获得许可
        """
        start_time = datetime.now()

        while True:
            if await self.acquire():
                return True

            if timeout is not None:
                elapsed = (datetime.now() - start_time).total_seconds()
                if elapsed >= timeout:
                    return False

            # 等待一小段时间后重试
            await asyncio.sleep(0.5)


class Debouncer:
    """
    节流器 - 延迟执行，合并短时间内多次调用

    用于优化频繁的数据存储操作。
    """

    def __init__(self, delay: float = 5.0):
        """
        初始化节流器

        Args:
            delay: 延迟时间（秒），在这段时间内的多次调用会被合并
        """
        self.delay = delay
        self._pending_task: asyncio.Task | None = None
        self._last_call_time: datetime | None = None
        self._lock = asyncio.Lock()

    async def call(self, func: Callable[[], Coroutine[Any, Any, T]]) -> T | None:
        """
        调用函数，可能会被节流

        Args:
            func: 要执行的异步函数

        Returns:
            函数返回值，如果被节流则返回None
        """
        async with self._lock:
            now = datetime.now()

            # 取消之前的待执行任务
            if self._pending_task is not None and not self._pending_task.done():
                self._pending_task.cancel()
                try:
                    await self._pending_task
                except asyncio.CancelledError:
                    pass

            self._last_call_time = now

            # 创建新的延迟任务
            async def delayed_call():
                await asyncio.sleep(self.delay)
                return await func()

            self._pending_task = asyncio.create_task(delayed_call())
            return None  # 立即返回，不等待结果

    async def flush(self) -> Any | None:
        """
        立即执行待处理的任务

        Returns:
            如果有待处理任务，返回其结果
        """
        async with self._lock:
            if self._pending_task is not None and not self._pending_task.done():
                self._pending_task.cancel()
                try:
                    return await self._pending_task
                except asyncio.CancelledError:
                    pass
            self._pending_task = None
            return None


class LLMCallQueue:
    """
    LLM调用队列 - 管理并发的LLM调用

    限制同时进行的LLM调用数量，避免资源耗尽。
    """

    def __init__(self, max_concurrent: int = 3, max_queue_size: int = 20):
        """
        初始化LLM调用队列

        Args:
            max_concurrent: 最大并发调用数
            max_queue_size: 队列最大长度
        """
        self.max_concurrent = max_concurrent
        self.max_queue_size = max_queue_size
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._queue: deque[
            tuple[Callable[..., Coroutine[Any, Any, T]], tuple, dict]
        ] = deque()
        self._results: dict[str, Any] = {}
        self._lock = asyncio.Lock()

    async def enqueue(
        self, call_id: str, func: Callable[..., Coroutine[Any, Any, T]], *args, **kwargs
    ) -> T | None:
        """
        将LLM调用加入队列

        Args:
            call_id: 调用唯一标识（用于去重）
            func: 要执行的异步函数
            *args: 位置参数
            **kwargs: 关键字参数

        Returns:
            函数执行结果，如果队列已满则返回None
        """
        async with self._lock:
            # 检查队列是否已满
            if len(self._queue) >= self.max_queue_size:
                logger.warning(f"[LLMCallQueue] 队列已满，丢弃调用: {call_id}")
                return None

            # 添加到队列
            self._queue.append((func, args, kwargs, call_id))

        # 使用信号量限制并发
        async with self._semaphore:
            async with self._lock:
                if not self._queue:
                    return None
                f, a, kw, cid = self._queue.popleft()

            try:
                result = await f(*a, **kw)
                self._results[cid] = result
                return result
            except Exception as e:
                logger.error(f"[LLMCallQueue] 调用失败 {cid}: {e}")
                return None

    def get_result(self, call_id: str) -> Any | None:
        """
        获取之前调用的结果

        Args:
            call_id: 调用唯一标识

        Returns:
            调用结果，如果不存在则返回None
        """
        return self._results.get(call_id)

    def clear_old_results(self, max_age_seconds: float = 300.0):
        """
        清理旧的结果缓存

        Args:
            max_age_seconds: 最大保留时间（秒）
        """
        # 简化实现：直接清空，实际应该记录时间戳
        if len(self._results) > 100:  # 限制缓存大小
            self._results.clear()


class BatchProcessor:
    """
    批处理器 - 批量处理操作

    将短时间内多次操作合并为一次批量操作。
    """

    def __init__(self, batch_delay: float = 3.0, max_batch_size: int = 50):
        """
        初始化批处理器

        Args:
            batch_delay: 批处理延迟（秒）
            max_batch_size: 最大批次大小
        """
        self.batch_delay = batch_delay
        self.max_batch_size = max_batch_size
        self._items: list[Any] = []
        self._last_batch_time: datetime = datetime.now()
        self._lock = asyncio.Lock()
        self._batch_task: asyncio.Task | None = None

    async def add(self, item: Any) -> bool:
        """
        添加项目到批次

        Args:
            item: 要添加的项目

        Returns:
            是否触发了批量处理
        """
        async with self._lock:
            self._items.append(item)

            # 如果达到最大批次大小，立即处理
            if len(self._items) >= self.max_batch_size:
                return True

            # 启动延迟处理任务
            if self._batch_task is None or self._batch_task.done():
                self._batch_task = asyncio.create_task(self._delayed_process())

            return False

    async def _delayed_process(self):
        """延迟处理批次"""
        await asyncio.sleep(self.batch_delay)
        await self.process()

    async def process(self) -> list[Any]:
        """
        立即处理当前批次

        Returns:
            处理的项目列表
        """
        async with self._lock:
            if not self._items:
                return []

            batch = self._items.copy()
            self._items.clear()
            self._last_batch_time = datetime.now()
            return batch

    async def get_batch(self) -> list[Any] | None:
        """
        获取当前批次（非阻塞）

        Returns:
            批次项目列表，如果没有项目则返回None
        """
        async with self._lock:
            if not self._items:
                return None

            batch = self._items.copy()
            self._items.clear()
            self._last_batch_time = datetime.now()
            return batch
