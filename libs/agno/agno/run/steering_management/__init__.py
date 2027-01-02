from typing import TYPE_CHECKING, Any

from agno.run.steering_management.base import BaseRunSteeringManager, RunSteer
from agno.run.steering_management.in_memory_steering_manager import InMemoryRunSteeringManager

if TYPE_CHECKING:
    from agno.run.steering_management.redis_steering_manager import RedisRunSteeringManager

__all__ = [
    "BaseRunSteeringManager",
    "InMemoryRunSteeringManager",
    "RedisRunSteeringManager",
    "RunSteer",
]


def __getattr__(name: str) -> Any:
    # The Redis manager imports the redis client. Nothing that does not ask for it
    # should pay that at import time.
    if name == "RedisRunSteeringManager":
        from agno.run.steering_management.redis_steering_manager import RedisRunSteeringManager

        return RedisRunSteeringManager
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
