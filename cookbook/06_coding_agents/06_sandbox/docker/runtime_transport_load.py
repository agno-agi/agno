"""Compare short polling, long polling and loopback HTTP on Docker.

The fixture makes no model calls. Two concurrent containers per round
are enough to compare request counts. See README.md for tuning.
"""

import asyncio
import os
import statistics
import time
from uuid import uuid4

from agno.sandbox.client import RuntimeExecution, SandboxRuntimeClient
from agno.sandbox.docker import DockerSandbox


class MeasuredSandbox(DockerSandbox):
    """Count runtime requests and Docker commands during the measured turns."""

    requests = 0
    daemon_calls = 0

    async def arpc(self, handle, operation, payload):
        self.requests += 1
        return await super().arpc(handle, operation, payload)

    async def _docker(self, *args, **kwargs):
        self.daemon_calls += 1
        return await super()._docker(*args, **kwargs)


async def run_turn(
    client: SandboxRuntimeClient, handle, index: int, wait: float, seconds: float
) -> float:
    started = time.perf_counter()
    execution = await client.astart(
        handle,
        execution_id=f"load-{index}",
        run_id=f"run-{index}",
        sdk="fixture",
        input="ping",
        config={"delay": seconds},
    )
    result = await client.await_result(execution, timeout=120, wait=wait)
    if (
        result.get("type") != "execution_finished"
        or result["run"].get("status") != "COMPLETED"
    ):
        raise RuntimeError(f"Fixture turn {index} did not complete.")
    return time.perf_counter() - started


async def measure(
    label: str, runtime_port: int | None, wait: float, sessions: int, seconds: float
) -> None:
    provider = MeasuredSandbox(
        os.getenv("AGNO_SANDBOX_IMAGE", "agno-sandbox:local"),
        namespace="load-" + uuid4().hex,
        network="isolated",
        subnet=os.getenv("AGNO_SANDBOX_SUBNET", "172.30.0.0/22"),
        memory_mb=256,
        runtime_port=runtime_port,
    )
    client = SandboxRuntimeClient(provider)
    handles = []
    try:
        # Keep each acquired handle for cleanup even if a later creation fails.
        for index in range(sessions):
            handles.append(
                await provider.acreate(
                    f"session-{index}",
                    agent_id="coder",
                    env={"AGNO_SANDBOX_TEST_RUNTIME": "1"},
                )
            )
        provider.requests = provider.daemon_calls = 0
        started = time.perf_counter()
        turns = await asyncio.gather(
            *(run_turn(client, h, i, wait, seconds) for i, h in enumerate(handles)),
            return_exceptions=True,
        )
        wall = time.perf_counter() - started
        durations = []
        for outcome in turns:
            if isinstance(outcome, BaseException):
                raise outcome
            durations.append(outcome)
        requests, daemon_calls = provider.requests, provider.daemon_calls
        probe = []
        for index, handle in enumerate(handles):
            done = RuntimeExecution(handle, f"load-{index}", f"run-{index}")
            for _ in range(5):
                began = time.perf_counter()
                await client.apoll(done, wait=0)
                probe.append(time.perf_counter() - began)
        print(
            f"{label:<16} wall={wall:.2f}s  turn mean={statistics.mean(durations):.2f}s  "
            f"requests/turn={requests / sessions:.1f}  daemon calls/turn={daemon_calls / sessions:.1f}  "
            f"idle poll p50={statistics.median(probe) * 1000:.1f}ms  max={max(probe) * 1000:.1f}ms"
        )
    finally:
        await asyncio.gather(*(provider.adestroy(h) for h in handles))


async def main() -> None:
    sessions = int(os.getenv("AGNO_SANDBOX_LOAD_SESSIONS", "2"))
    seconds = float(os.getenv("AGNO_SANDBOX_LOAD_TURN_SECONDS", "3"))
    if not 1 <= sessions <= 8 or not 0 < seconds <= 60:
        raise SystemExit(
            "Use 1–8 sessions and a turn duration above 0 and at most 60 seconds."
        )
    print(f"Concurrent sessions: {sessions}. Seconds per fixture turn: {seconds}.")
    await measure("exec, poll loop", None, 0, sessions, seconds)
    await measure("exec, long-poll", None, 10, sessions, seconds)
    await measure("http, long-poll", 8765, 10, sessions, seconds)


if __name__ == "__main__":
    asyncio.run(main())
