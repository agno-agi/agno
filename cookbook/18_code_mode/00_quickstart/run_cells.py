"""Run cells without a model, inspect their variables and recover from a failed cell."""

from agno.tools.code import CodeMode

SESSION_ID = "developer-surface"

if __name__ == "__main__":
    code = CodeMode()
    try:
        first = code.run(
            SESSION_ID,
            "import statistics\nreadings = [3, 1, 4, 1, 5, 9, 2, 6]\nlen(readings)",
        )
        print("cell 1 status:", first.status, "| result:", first.result)

        second = code.run(
            SESSION_ID,
            "mean = statistics.mean(readings)\nprint(f'mean is {mean}')\nmean",
        )
        print("cell 2 stdout:", second.stdout.strip(), "| result:", second.result)

        # State persisted across the two cells, and the host can read it back.
        print("variables:", code.variables(SESSION_ID))
        print("readings pulled into this process:", code.value(SESSION_ID, "readings"))

        # The failed cell returns a traceback. The next cell can still use mean.
        failed = code.run(SESSION_ID, "1 / 0")
        print(
            "cell 3 status:",
            failed.status,
            "| last traceback line:",
            failed.traceback.splitlines()[-1],
        )
        print("kernel still alive:", code.run(SESSION_ID, "mean").result)
    finally:
        code.shutdown()
