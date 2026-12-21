"""Redis-based run steering management."""

import json
from dataclasses import replace
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Tuple, Union

from agno.run.steering_management.base import BaseRunSteeringManager, RunSteer
from agno.utils.log import log_warning

# Defer import error until class instantiation
_redis_available = True
_redis_import_error: Optional[str] = None

try:
    from redis import Redis, RedisCluster
    from redis.asyncio import Redis as AsyncRedis
    from redis.asyncio import RedisCluster as AsyncRedisCluster
except ImportError:
    _redis_available = False
    _redis_import_error = "`redis` not installed. Please install it using `pip install redis`"
    # Type hints for when redis is not installed
    if TYPE_CHECKING:
        from redis import Redis, RedisCluster
        from redis.asyncio import Redis as AsyncRedis
        from redis.asyncio import RedisCluster as AsyncRedisCluster
    else:
        Redis = Any
        RedisCluster = Any
        AsyncRedis = Any
        AsyncRedisCluster = Any


class RedisRunSteeringManager(BaseRunSteeringManager):
    """Redis-based steering manager: reaches a run executing in any process.

    Each run's steers are one list, in the order Redis received them: no clock of the
    process that accepted a steer decides where it stands.

    To use: call the set_steering_manager function to set the steering manager.
    Args:
        redis_client: Sync Redis client for sync methods. Can be Redis or RedisCluster.
        async_redis_client: Async Redis client for async methods. Can be AsyncRedis or AsyncRedisCluster.
        key_prefix: Prefix for Redis keys. Defaults to "agno:run:steering:".
        ttl_seconds: How long a run's steers wait after the last one was added. Defaults to 3600 (1 hour).
            Set to None to disable expiration.
        interrupt_poll_seconds: How often a run that is executing looks for a steer that asks it to
            stop now. Defaults to 0.5.
    """

    DEFAULT_TTL_SECONDS = 60 * 60  # 1 hour

    def __init__(
        self,
        redis_client: Optional[Union[Redis, RedisCluster]] = None,
        async_redis_client: Optional[Union[AsyncRedis, AsyncRedisCluster]] = None,
        key_prefix: str = "agno:run:steering:",
        ttl_seconds: Optional[int] = DEFAULT_TTL_SECONDS,
        interrupt_poll_seconds: float = 0.5,
    ):
        if not _redis_available:
            raise ImportError(_redis_import_error)

        super().__init__()
        self.redis_client = redis_client
        self.async_redis_client = async_redis_client
        self.key_prefix = key_prefix
        self.ttl_seconds = ttl_seconds
        self.interrupt_poll_seconds = interrupt_poll_seconds

        if redis_client is None and async_redis_client is None:
            raise ValueError("At least one of redis_client or async_redis_client must be provided")

    def _get_key(self, run_id: str) -> str:
        return f"{self.key_prefix}{run_id}"

    def _ensure_sync_client(self) -> Union[Redis, RedisCluster]:
        if self.redis_client is None:
            raise RuntimeError("Sync Redis client not provided. Use async methods or provide a sync client.")
        return self.redis_client

    def _ensure_async_client(self) -> Union[AsyncRedis, AsyncRedisCluster]:
        if self.async_redis_client is None:
            raise RuntimeError("Async Redis client not provided. Use sync methods or provide an async client.")
        return self.async_redis_client

    @staticmethod
    def _encode(steer: RunSteer) -> str:
        return json.dumps(
            {"id": steer.id, "content": steer.content, "created_at": steer.created_at, "interrupt": steer.interrupt}
        )

    @staticmethod
    def _decode(stored: Iterable[Any]) -> List[Tuple[Any, RunSteer]]:
        """Each stored entry with the steer it holds, oldest first."""
        steers = []
        for raw in stored:
            try:
                data = json.loads(raw)
                steers.append(
                    (
                        raw,
                        RunSteer(
                            id=str(data["id"]),
                            content=data["content"],
                            created_at=float(data["created_at"]),
                            interrupt=bool(data.get("interrupt", False)),
                        ),
                    )
                )
            except Exception as e:
                log_warning(f"Skipping a steer that could not be read: {e}")
        return steers

    @classmethod
    def _held(cls, stored: Iterable[Any]) -> List[RunSteer]:
        """The steers the stored entries hold, oldest first.

        An entry added under the id of an earlier one replaces it, where that one stood: a steer
        sent again (to be taken in at once, say) is held once. Adding stays one append, with no
        read of the list that another process could change in between.
        """
        held: Dict[str, RunSteer] = {}
        for _, steer in cls._decode(stored):
            held[steer.id] = steer
        return list(held.values())

    # Adding raises: the caller told a person their steer was accepted.

    def add_steer(self, run_id: str, steer: RunSteer) -> None:
        """Hold a steer for a run. Raises when it cannot be held."""
        pipe = self._ensure_sync_client().pipeline()
        pipe.rpush(self._get_key(run_id), self._encode(steer))
        if self.ttl_seconds and self.ttl_seconds > 0:
            pipe.expire(self._get_key(run_id), self.ttl_seconds)
        pipe.execute()

    async def aadd_steer(self, run_id: str, steer: RunSteer) -> None:
        """Hold a steer for a run (async version)."""
        pipe = self._ensure_async_client().pipeline()
        pipe.rpush(self._get_key(run_id), self._encode(steer))
        if self.ttl_seconds and self.ttl_seconds > 0:
            pipe.expire(self._get_key(run_id), self.ttl_seconds)
        await pipe.execute()

    async def ainterrupt_steer(self, run_id: str, steer_id: str) -> bool:
        """Replace the exact pending entry, preserving order and expiry."""
        client = self._ensure_async_client()
        key = self._get_key(run_id)
        for raw, steer in self._decode(await client.lrange(key, 0, -1)):  # type: ignore[misc]
            if steer.id == steer_id:
                if steer.interrupt:
                    return True
                # An acknowledgement may have removed this entry or shifted its index since LRANGE.
                script = """
                    local i = redis.call('LPOS', KEYS[1], ARGV[1])
                    if i then redis.call('LSET', KEYS[1], i, ARGV[2]) end
                    return i or redis.call('LPOS', KEYS[1], ARGV[2])
                """
                updated = self._encode(replace(steer, interrupt=True))
                return await client.eval(script, 1, key, raw, updated) is not None  # type: ignore[misc]
        return False

    # Reading, acknowledging and dropping fail open: they run inside a run, and a Redis fault
    # there must not raise into execution. An unread steer waits for the run's next read; an
    # unacknowledged one is skipped by its id next time; an undropped one expires.

    def get_pending_steers(self, run_id: str) -> List[RunSteer]:
        """The steers a run has not acknowledged, oldest first."""
        try:
            stored = self._ensure_sync_client().lrange(self._get_key(run_id), 0, -1)
            return self._held(stored)  # type: ignore[arg-type]
        except Exception as e:
            log_warning(f"Steering unavailable (Redis fault, failing open): {e}")
            return []

    async def aget_pending_steers(self, run_id: str) -> List[RunSteer]:
        """The steers a run has not acknowledged, oldest first (async version)."""
        try:
            stored = await self._ensure_async_client().lrange(self._get_key(run_id), 0, -1)  # type: ignore[misc]
            return self._held(stored)
        except Exception as e:
            log_warning(f"Steering unavailable (Redis fault, failing open): {e}")
            return []

    def ack_steers(self, run_id: str, steer_ids: Iterable[str]) -> None:
        """Drop the steers a run has stored."""
        try:
            self.withdraw_steers(run_id, steer_ids)
        except Exception as e:
            log_warning(f"Steering acknowledgement unavailable (Redis fault, failing open): {e}")

    async def aack_steers(self, run_id: str, steer_ids: Iterable[str]) -> None:
        """Drop the steers a run has stored (async version)."""
        try:
            await self.awithdraw_steers(run_id, steer_ids)
        except Exception as e:
            log_warning(f"Steering acknowledgement unavailable (Redis fault, failing open): {e}")

    # Withdrawing does not fail open: its caller runs the steer's message elsewhere once it is gone.

    def withdraw_steers(self, run_id: str, steer_ids: Iterable[str]) -> None:
        """Drop steers a run must not take in any more. Raises on a Redis fault."""
        ids = set(steer_ids)
        if not ids:
            return
        client = self._ensure_sync_client()
        key = self._get_key(run_id)
        # An entry is removed by its value, so the list is read to find the entries of these steers.
        pipe = client.pipeline()
        for raw, steer in self._decode(client.lrange(key, 0, -1)):  # type: ignore[arg-type]
            if steer.id in ids:
                pipe.lrem(key, 1, raw)
                if not steer.interrupt:
                    # The pending entry may have changed since LRANGE.
                    pipe.lrem(key, 1, self._encode(replace(steer, interrupt=True)))
        pipe.execute()

    async def awithdraw_steers(self, run_id: str, steer_ids: Iterable[str]) -> None:
        """Drop steers a run must not take in any more (async version). Raises on a Redis fault."""
        ids = set(steer_ids)
        if not ids:
            return
        client = self._ensure_async_client()
        key = self._get_key(run_id)
        pipe = client.pipeline()
        for raw, steer in self._decode(await client.lrange(key, 0, -1)):  # type: ignore[misc]
            if steer.id in ids:
                pipe.lrem(key, 1, raw)
                if not steer.interrupt:
                    # The pending entry may have changed since LRANGE.
                    pipe.lrem(key, 1, self._encode(replace(steer, interrupt=True)))
        await pipe.execute()

    def drop_steers(self, run_id: str) -> int:
        """Drop every steer held for a run. Returns how many."""
        try:
            pipe = self._ensure_sync_client().pipeline()
            pipe.llen(self._get_key(run_id))
            pipe.delete(self._get_key(run_id))
            return int(pipe.execute()[0] or 0)
        except Exception as e:
            log_warning(f"Could not drop the steers of run {run_id} (Redis fault, failing open): {e}")
            return 0

    async def adrop_steers(self, run_id: str) -> int:
        """Drop every steer held for a run (async version). Returns how many."""
        try:
            pipe = self._ensure_async_client().pipeline()
            pipe.llen(self._get_key(run_id))
            pipe.delete(self._get_key(run_id))
            return int((await pipe.execute())[0] or 0)
        except Exception as e:
            log_warning(f"Could not drop the steers of run {run_id} (Redis fault, failing open): {e}")
            return 0
