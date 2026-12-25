"""Preview a numeric JavaScript sort before running it in a new Daytona sandbox."""

from argparse import ArgumentParser

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Create a billable sandbox")
    args = parser.parse_args()
    code = """\
const numbers = [17, 4, 82, 2, 16, 7, 42, 10, 30, 9];
console.log(numbers.sort((a, b) => a - b).join(", "));
"""
    print(code)
    if args.run:
        from agno.agent import Agent
        from agno.tools.daytona import DaytonaTools
        from daytona import CodeLanguage

        runner = DaytonaTools(
            sandbox_language=CodeLanguage.JAVASCRIPT,
            sandbox_public=False,
            verify_ssl=True,
            auto_stop_interval=5,
            auto_create_sandbox=False,
            include_tools=["run_code"],
        )
        agent = Agent(session_state={})
        output = runner.run_code(agent=agent, code=code)
        if agent.session_state:
            print(
                "Review this sandbox in Daytona:", agent.session_state.get("sandbox_id")
            )
        if not output or output.strip() != "2, 4, 7, 9, 10, 16, 17, 30, 42, 82":
            raise RuntimeError("Daytona did not return the sorted numbers.")
        print(output)
    else:
        print(
            "Preview only. Add --run to create a sandbox. It can remain after stopping."
        )
