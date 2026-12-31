"""Preview a fixed research task before sending it to Antigravity."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.tools.antigravity import AntigravityTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", action="store_true", help="Start a billable hosted task"
    )
    args = parser.parse_args()

    task = (
        "Consult the release notes on docs.python.org for Python 3.13. "
        "Summarize two changes and cite the source. Do not run code or write files."
    )
    print(task)
    if args.run:
        delegate = AntigravityTools(include_tools=["run_antigravity_task"])
        agent = Agent(session_state={})
        answer = delegate.run_antigravity_task(agent=agent, task=task)
        if not agent.session_state or not agent.session_state.get("antigravity_env_id"):
            raise RuntimeError("No workspace returned. Check Managed Agents access.")
        if not answer.strip() or answer.lstrip().startswith("{"):
            raise RuntimeError("The hosted agent returned no plain-text summary.")
        print(answer)
    else:
        print(
            "Preview only. Add --run to start a remote workspace and delegate this task."
        )
