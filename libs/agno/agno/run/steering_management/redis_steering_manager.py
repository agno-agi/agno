"""Redis-based run steering management."""

import json
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Union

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

    Each run's steers are one hash, steer id to steer.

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
        return json.dumps({"content": steer.content, "created_at": steer.created_at, "interrupt": steer.interrupt})

    @staticmethod
    def _decode(stored: Dict[Any, Any]) -> List[RunSteer]:
        steers = []
        for steer_id, raw in stored.items():
            try:
                data = json.loads(raw)
                steers.append(
                    RunSteer(
                        id=steer_id.decode() if isinstance(steer_id, bytes) else str(steer_id),
                        content=data["content"],
                        created_at=float(data["created_at"]),
                        interrupt=bool(data.get("interrupt", False)),
                    )
                )
            except Exception as e:
                log_warning(f"Skipping a steer that could not be read: {e}")
        return sorted(steers, key=lambda steer: (steer.created_at, steer.id))

    # Adding raises: the caller told a person their steer was accepted.

    def add_steer(self, run_id: str, steer: RunSteer) -> None:
        pipe = self._ensure_sync_client().pipeline()
        pipe.hset(self._get_key(run_id), steer.id, self._encode(steer))
        if self.ttl_seconds and self.ttl_seconds > 0:
            pipe.expire(self._get_key(run_id), self.ttl_seconds)
        pipe.execute()

    async def aadd_steer(self, run_id: str, steer: RunSteer) -> None:
        pipe = self._ensure_async_client().pipeline()
        pipe.hset(self._get_key(run_id), steer.id, self._encode(steer))
        if self.ttl_seconds and self.ttl_seconds > 0:
            pipe.expire(self._get_key(run_id), self.ttl_seconds)
        await pipe.execute()

    # Reading and acknowledging fail open: they run inside a run, at every tool batch,
    # and a Redis fault there must not raise into execution. An unread steer waits for
    # the next tool batch; an unacknowledged one is skipped by its id next time.

    def get_pending_steers(self, run_id: str) -> List[RunSteer]:
        try:
            return self._decode(self._ensure_sync_client().hgetall(self._get_key(run_id)))  # type: ignore[arg-type]
        except Exception as e:
            log_warning(f"Steering unavailable (Redis fault, failing open): {e}")
            return []

    async def aget_pending_steers(self, run_id: str) -> List[RunSteer]:
        try:
            return self._decode(await self._ensure_async_client().hgetall(self._get_key(run_id)))  # type: ignore[misc]
        except Exception as e:
            log_warning(f"Steering unavailable (Redis fault, failing open): {e}")
            return []

    def ack_steers(self, run_id: str, steer_ids: Iterable[str]) -> None:
        ids = list(steer_ids)
        if not ids:
            return
        try:
            self._ensure_sync_client().hdel(self._get_key(run_id), *ids)
        except Exception as e:
            log_warning(f"Steering acknowledgement unavailable (Redis fault, failing open): {e}")

    async def aack_steers(self, run_id: str, steer_ids: Iterable[str]) -> None:
        ids = list(steer_ids)
        if not ids:
            return
        try:
            await self._ensure_async_client().hdel(self._get_key(run_id), *ids)  # type: ignore[misc]
        except Exception as e:
            log_warning(f"Steering acknowledgement unavailable (Redis fault, failing open): {e}")
