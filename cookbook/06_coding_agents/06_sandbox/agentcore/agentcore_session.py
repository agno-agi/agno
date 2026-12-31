"""Two turns of one session on AgentCore microVMs. This creates billable compute.

Deploy a runtime with agentcore_setup.py, then set AGENTCORE_RUNTIME_ARN to the
ARN it printed. The default fixture harness makes no model calls.

--harness codex forwards OPENAI_API_KEY into the sandbox. --harness claude uses
Bedrock through the runtime's execution role, so it needs model access in that
account but no API key. Compare the codeword remembered on turn two.
The real model prompts need no tools.

By default turn 2 looks the sandbox up again with create, as a new request would:
the same session and generation name the same microVM, so the harness resumes
with nothing to restore. --replace checkpoints the computer after turn 1,
destroys it and restores generation 2 on a fresh microVM, the path a session
takes after its microVM ends.
"""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.sandbox.agentcore import AgentCoreCheckpointTransfer, AgentCoreSandbox
from agno.sandbox.base import SandboxHandle
from agno.sandbox.checkpoint import FileCheckpointStore
from agno.sandbox.client import SandboxRuntimeClient


def run_turn(client, computer, number, harness, prompt, config):
    execution = client.start(
        computer,
        execution_id=f"turn-{number}",
        run_id=f"turn-{number}",
        sdk=harness,
        input=prompt,
        config=config,
        execution_timeout=600,
    )
    result = None
    for page in client.pages(execution, timeout=900):
        result = page.result
    if not result or result.get("type") != "execution_finished":
        raise SystemExit(f"Turn {number} ended without a runtime result.")
    if result["run"]["status"] != "COMPLETED":
        raise SystemExit(f"Turn {number} ended with {result['run']['status']}.")
    content = str(result["run"].get("content"))
    print(f"Turn {number}: {result['run']['status']}")
    print(content[:800])
    return content


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--harness", choices=("fixture", "claude", "codex"), default="fixture"
    )
    parser.add_argument(
        "--model", help="Bedrock model for claude, OpenAI model for codex"
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Run turn 2 on a new microVM restored from a checkpoint",
    )
    args = parser.parse_args()

    runtime_arn = os.getenv("AGENTCORE_RUNTIME_ARN")
    if not runtime_arn or len(runtime_arn.split(":")) < 6:
        raise SystemExit("Set AGENTCORE_RUNTIME_ARN to your deployed runtime ARN.")
    config: dict = {}
    if args.harness == "fixture":
        env = {"AGNO_SANDBOX_TEST_RUNTIME": "1"}
        turns = ["Create a file", "Continue in the same session"]
    else:
        if args.harness == "claude":
            env = {
                "CLAUDE_CODE_USE_BEDROCK": "1",
                "AWS_REGION": runtime_arn.split(":")[3],
            }
            config = {
                "model": args.model or "us.anthropic.claude-sonnet-5",
                "tools": [],
                "setting_sources": [],
                "strict_mcp_config": True,
            }
        else:
            key = os.getenv("OPENAI_API_KEY")
            if not key:
                raise SystemExit("Set OPENAI_API_KEY for the Codex harness.")
            env = {"OPENAI_API_KEY": key}
            config = {
                "sandbox_mode": "read-only",
                "approval_mode": "deny_all",
                "model": args.model or "gpt-6.1-terra",
            }
        turns = [
            "Without using tools, remember the codeword BLUE-HERON. Reply OK.",
            "Without using tools, what codeword did I give you? Reply with the codeword.",
        ]

    sandbox = AgentCoreSandbox(
        runtime_arn, namespace="agentcore-example-" + uuid4().hex[:12], lifetime=1800
    )
    client = SandboxRuntimeClient(sandbox)
    computer: SandboxHandle | None
    computer = sandbox.create("example", agent_id="coder", env=env)
    try:
        run_turn(client, computer, 1, args.harness, turns[0], config)
        previous = computer.provider_ref
        if args.replace:
            with TemporaryDirectory() as directory:
                transfer = AgentCoreCheckpointTransfer(
                    sandbox, FileCheckpointStore(Path(directory) / "objects")
                )
                reference = transfer.capture(computer, state={"turn": 1})
                print(f"Checkpoint {reference.sha256[:12]}, {reference.size} bytes")
                sandbox.destroy(computer)
                computer = None
                computer = sandbox.create(
                    "example", agent_id="coder", env=env, generation=2
                )
                state = transfer.restore(computer, reference)
                print("Restored through turn:", state["turn"])
        else:
            # The same session and generation address the same microVM.
            computer = sandbox.create("example", agent_id="coder", env=env)
        print("Same microVM:", computer.provider_ref == previous)
        content = run_turn(client, computer, 2, args.harness, turns[1], config)
        if args.harness == "fixture":
            listing = sandbox.exec(computer, ["cat", "fixture-effects.txt"])
            if listing.exit_code:
                raise SystemExit("Could not read the fixture's workspace file.")
            print("Turn IDs in the workspace:", listing.stdout.split())
        else:
            print("Codeword recalled:", "BLUE-HERON" in content)
    finally:
        if computer is not None:
            sandbox.destroy(computer)
            print("Destroyed", computer.provider_ref)


if __name__ == "__main__":
    main()
