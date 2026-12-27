"""Pass a company snapshot from a researcher to an analyst and then an editor."""

from agno.agent import Agent
from agno.tools.yfinance import YFinanceTools
from agno.workflow import HumanReview, OnError, Step, Workflow

researcher = Agent(
    name="Researcher",
    model="openai:gpt-6.1-terra",
    tools=[YFinanceTools(enable_stock_fundamentals=True)],
    instructions="""Look up company fundamentals using Yahoo Finance.
Return the ticker, sector, market cap and forward P/E. Label unavailable fields.""",
)

analyst = Agent(
    name="Analyst",
    model="openai:gpt-6.1-terra",
    instructions="""Use only the researcher's figures.
Explain one metric and identify one question the data leaves open.""",
)

editor = Agent(
    name="Editor",
    model="openai:gpt-6.1-terra",
    instructions="""Turn the analysis into a short research brief.
Keep the supporting number and end with the open question.""",
)

# Stop on a failed step. A missing metric can still be reported as unavailable.
stop_on_error = HumanReview(on_error=OnError.fail)
sequential_workflow = Workflow(
    name="Sequential Workflow",
    steps=[
        Step(name="Data Gathering", agent=researcher, human_review=stop_on_error),
        Step(name="Analysis", agent=analyst, human_review=stop_on_error),
        Step(name="Report Writing", agent=editor, human_review=stop_on_error),
    ],
)

if __name__ == "__main__":
    report = sequential_workflow.run("Prepare a research brief on NVIDIA (NVDA).")
    report.raise_for_status(
        expected_steps=["Data Gathering", "Analysis", "Report Writing"]
    )
    for step in report.step_results:
        if not isinstance(step, list):
            print("Completed", step.step_name)
    print(report.content)
