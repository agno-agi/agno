"""Preview a Fibonacci calculation and optionally evaluate it in a new E2B sandbox."""

import json
from argparse import ArgumentParser

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", action="store_true", help="Start a billable E2B sandbox"
    )
    args = parser.parse_args()
    code = """\
numbers = [0, 1]
while len(numbers) < 10:
    numbers.append(numbers[-2] + numbers[-1])
numbers, sum(numbers), sum(numbers) / len(numbers)
"""
    print(code)
    if args.run:
        from agno.tools.e2b import E2BTools

        runner = E2BTools(timeout=120, include_tools=["run_python_code"])
        try:
            output = runner.run_python_code(code)
            if not output.startswith("["):
                raise RuntimeError("E2B did not return a calculation result.")
            for item in json.loads(output):
                print(item)
        finally:
            if json.loads(runner.shutdown_sandbox())["status"] != "success":
                print("Check the sandbox in E2B. Shutdown failed.")
    else:
        print("Preview only. Add --run to send this calculation to E2B.")
