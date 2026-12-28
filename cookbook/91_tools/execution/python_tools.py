"""Preview a fixed Fibonacci loop and optionally retrieve its result with PythonTools."""

from argparse import ArgumentParser

from agno.tools.python import PythonTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", action="store_true", help="Run this source in the current process"
    )
    args = parser.parse_args()

    code = """\
numbers = [0, 1]
while len(numbers) < 10:
    numbers.append(numbers[-2] + numbers[-1])
"""
    print(code)
    if args.run:
        # Only run trusted source. PythonTools has the permissions of this process.
        runner = PythonTools(include_tools=["run_python_code"])
        result = runner.run_python_code(code, variable_to_return="numbers")
        if not result.startswith("["):
            raise RuntimeError("The loop did not return the numbers list.")
        print(result)
    else:
        print("Preview only. Review the code before adding --run.")
