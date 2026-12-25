"""Read a two-file job application or inspect a fictional identity form."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.media import File
from pydantic import BaseModel


class Job(BaseModel):
    employer: str
    title: str
    start_year: int | None
    end_year: int | None


class Education(BaseModel):
    institution: str
    qualification: str
    year: int | None


class Reference(BaseModel):
    name: str
    organization: str
    title: str


class Application(BaseModel):
    name: str | None
    employment: list[Job]
    education: list[Education]
    skills: list[str]
    references: list[Reference]


class Intake(BaseModel):
    name: str | None
    record_number: str | None
    authority: str | None
    expiry_date: str | None


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--identity", action="store_true")
    identity = parser.parse_args().identity
    filenames = ["identity.pdf"] if identity else ["resume.pdf", "references.pdf"]
    schema = Intake if identity else Application
    samples = Path(__file__).with_name("samples")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        output_schema=schema,
        instructions="""\
Transcribe the fictional records from the supplied pages.
Keep leading zeros in identifiers. Use null for blanks and ongoing end dates.
Use empty lists for missing sections. Do not evaluate the applicant.
""",
    )
    result = agent.run(
        "Extract the supplied records.",
        files=[File(filepath=samples / name) for name in filenames],
    )
    result.raise_for_status()
    if not isinstance(result.content, schema):
        raise ValueError("No structured form to review.")
    record = result.content
    if isinstance(record, Intake):
        print("Review record:", record.record_number)
        print("Expiry date:", record.expiry_date or "missing")
    else:
        print(record.model_dump_json(indent=2))
