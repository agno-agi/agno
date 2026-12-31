"""Read two fields from a package installation message."""

from agno.agent import Agent
from pydantic import BaseModel


class Package(BaseModel):
    name: str
    version: str


extractor = Agent(
    id="package-extractor",
    model="openai:gpt-6.1-terra",
    instructions="Extract the package name and version from the input.",
    output_schema=Package,
)

if __name__ == "__main__":
    result = extractor.run("Installed agno==3.3.3")
    result.raise_for_status()
    if not isinstance(result.content, Package):
        raise ValueError("Expected a package name and version.")
    print(result.content.name, result.content.version)
