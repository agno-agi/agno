"""Preview a small calculation and optionally run it in a new Superserve microVM."""

from argparse import ArgumentParser

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Start a billable microVM")
    args = parser.parse_args()
    code = """\
numbers = [0, 1]
while len(numbers) < 10:
    numbers.append(numbers[-2] + numbers[-1])
print("Total", sum(numbers))
print("Mean", sum(numbers) / len(numbers))
"""
    print(code)
    if args.run:
        from agno.agent import Agent
        from agno.tools.superserve import SuperserveTools

        agent = Agent(session_state={})
        runner = SuperserveTools(
            timeout=120,
            auto_delete_seconds=600,
            persistent=False,
            include_tools=["run_python_code"],
        )
        try:
            output = runner.run_python_code(agent=agent, code=code)
            if not output.endswith("Exit code: 0"):
                raise RuntimeError("The Superserve calculation failed.")
            print(output)
        finally:
            status = runner.shutdown_sandbox(agent=agent)
            if not status.endswith("shut down."):
                print("Check that no active sandbox remains in Superserve.")
    else:
        print("Preview only. Add --run to send the calculation to Superserve.")
