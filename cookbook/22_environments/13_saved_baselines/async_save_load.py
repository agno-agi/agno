"""Run, save and reload the packing tasks from one event loop."""

import asyncio
from pathlib import Path
from tempfile import mkdtemp

from agno.environments import EnvironmentRunResult, arun_rollouts


async def main() -> None:
    if __package__:
        from ._packing import packing_environment
    else:
        from _packing import packing_environment

    result = await arun_rollouts(packing_environment(), k=2)
    path = Path(mkdtemp(prefix="agno-baseline-")) / "baseline.json"
    await result.asave(path)
    loaded = await EnvironmentRunResult.aload(path)
    print("Saved baseline:", path)
    print("Reloaded attempts:", loaded.n_attempts)
    print("Same summary:", loaded.summary() == result.summary())
    print(loaded)


if __name__ == "__main__":
    asyncio.run(main())
