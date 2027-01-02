"""Submit a managed refresh to a running AgentOS and wait for the final report.

Run with AGENTOS_URL set to the server you intend to refresh. The server owns
the source and embedding settings. New and changed pages may incur costs.
"""

import argparse
import asyncio
from os import environ

from agno.client import AgentOSClient, Wait
from agno.run.base import RunStatus


async def main(dry_run: bool) -> None:
    token = environ.get("AGNO_ADMIN_TOKEN") or environ.get("OS_SECURITY_KEY")
    client = AgentOSClient(
        base_url=environ["AGENTOS_URL"],
        headers={"Authorization": f"Bearer {token}"} if token else None,
    )
    knowledge_id = environ.get("KNOWLEDGE_ID")
    if dry_run:
        preview = await client.preview_knowledge_refresh(knowledge_id)
        print(preview.model_dump_json(indent=2))
        if not preview.complete or preview.shrink_blocked:
            raise SystemExit("Check discovery before refreshing.")
        return

    receipt = await client.refresh_knowledge(
        knowledge_id=knowledge_id,
        reason="Publish documentation",
        idempotency_key=environ.get("DEPLOYMENT_ID"),
    )
    print(f"Refreshing {receipt.knowledge_id} in run {receipt.run_id}", flush=True)
    result = await client.wait_for_knowledge_refresh(
        receipt.run_id, wait=Wait(timeout=2400)
    )
    if result.report:
        print(result.report.model_dump_json(indent=2))
    if (
        result.status != RunStatus.completed
        or not result.report
        or result.report.status == "partial"
    ):
        raise SystemExit(result.error or f"Refresh ended with {result.status.value}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect index links without publishing pages.",
    )
    asyncio.run(main(parser.parse_args().dry_run))
