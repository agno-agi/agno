"""Inspect tools, functions, schemas, models and PgVector at http://localhost:7777/registry."""

from os import getenv

from agno.db.postgres import PostgresDb
from agno.models.anthropic import Claude
from agno.models.google.gemini import Gemini
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.registry import Registry
from agno.tools.calculator import CalculatorTools
from agno.tools.parallel import ParallelTools
from agno.tools.youtube import YouTubeTools
from agno.vectordb.pgvector import PgVector
from pydantic import BaseModel

db_url = getenv("COMPONENTS_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")
db = PostgresDb(db_url=db_url, id="postgres_db")
pgvector = PgVector(db_url=db_url, table_name="custom_table")


def custom_function(input: str) -> str:
    return input.strip()


class CustomInputSchema(BaseModel):
    input: str
    description: str


class CustomOutputSchema(BaseModel):
    output: str
    description: str


def custom_tool(input: str) -> str:
    """Count words in the supplied text."""
    return str(len(input.split()))


tools = [CalculatorTools(), YouTubeTools(), custom_tool]
if getenv("PARALLEL_API_KEY"):
    tools.append(ParallelTools())

registry = Registry(
    name="Agno Registry",
    tools=tools,
    functions=[custom_function],
    schemas=[CustomInputSchema, CustomOutputSchema],
    models=[
        OpenAIResponses(id="gpt-6.1-terra"),
        OpenAIResponses(id="gpt-5.6-luna"),
        Claude(id="claude-sonnet-4-5"),
        Gemini(id="gemini-3.5-flash"),
    ],
    dbs=[db],
    vector_dbs=[pgvector],
)

agent_os = AgentOS(
    id="demo-agent-os",
    registry=registry,
    db=db,
)

app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1")
