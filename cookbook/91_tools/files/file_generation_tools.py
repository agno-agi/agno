"""Generate a workshop agenda as a PDF and optionally save a local copy."""

from argparse import ArgumentParser
from tempfile import mkdtemp

from agno.agent import Agent
from agno.tools.file import PDF_AVAILABLE, FileGenerationTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--save", action="store_true", help="Keep a copy in a new workshop directory."
    )
    args = parser.parse_args()
    if not PDF_AVAILABLE:
        raise SystemExit("Install reportlab to generate a PDF.")

    output = mkdtemp(prefix="workshop-", dir=".") if args.save else None
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            FileGenerationTools(
                output_directory=output,
                enable_docx_generation=False,
                include_tools=["generate_pdf_file"],
            )
        ],
        instructions="""\
Use the PDF tool to turn the supplied timetable into a one-page agenda.
Keep the times as written and use the filename agenda.pdf.
""",
    )
    response = agent.run(
        "Workshop schedule: 10:00 Welcome, 10:15 Practice, 11:00 Questions."
    )
    if not response.files:
        raise SystemExit(f"No PDF was generated. {response.content}")
    for pdf in response.files:
        print(f"{pdf.filename} ({pdf.size} bytes)")
        if args.save and not pdf.filepath:
            raise SystemExit("The PDF is available in memory, but saving it failed.")
        print(pdf.filepath or "In memory only. Run with --save to keep a copy.")
