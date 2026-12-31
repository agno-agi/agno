"""Pass an in-memory PDF from a Python step to an agent for analysis."""

from agno.agent import Agent
from agno.tools.file import FileGenerationTools
from agno.workflow import Step, StepInput, StepOutput, Workflow


def create_report(step_input: StepInput) -> StepOutput:
    tools = FileGenerationTools(enable_docx_generation=False)
    report = tools.generate_pdf_file(
        title="Quarterly sales",
        filename="sales.pdf",
        content=str(step_input.input),
    )
    if not report.files:
        raise RuntimeError(f"Could not create the PDF. {report.content}")

    # The workflow passes these files to the next step along with the message.
    return StepOutput(
        content="Compare the regional sales in the attached PDF.", files=report.files
    )


if __name__ == "__main__":
    analyst = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Read the regional sales figures in the attached PDF.
Name the strongest and weakest regions and calculate the gap in units.
""",
    )
    workflow = Workflow(
        name="Quarterly sales",
        steps=[
            Step(name="Create report", executor=create_report),
            Step(name="Analyze report", agent=analyst),
        ],
    )
    result = workflow.run(
        input="Units sold in Q4. North 240, South 180, East 310, West 150."
    )
    result.raise_for_status()
    for report in result.files or []:
        print(report.filename, report.mime_type, report.size, "bytes")
    print(result.content)
