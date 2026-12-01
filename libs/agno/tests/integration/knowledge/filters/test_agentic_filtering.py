import os
import tempfile
import uuid
from pathlib import Path

import pytest
from pydantic import BaseModel

from agno.agent import Agent
from agno.agent._default_tools import create_knowledge_search_tool
from agno.knowledge.knowledge import Knowledge
from agno.knowledge.reader.csv_reader import CSVReader
from agno.knowledge.types import KnowledgeFilter
from agno.models.anthropic.claude import Claude
from agno.models.google.gemini import Gemini
from agno.models.openai.chat import OpenAIChat
from agno.vectordb.lancedb import LanceDb

# Sample CSV data to use in tests
EMPLOYEE_CSV_DATA = """id,name,department,salary,years_experience
1,John Smith,Engineering,75000,5
2,Sarah Johnson,Marketing,65000,3
3,Michael Brown,Finance,85000,8
4,Jessica Lee,Engineering,80000,6
5,David Wilson,HR,55000,2
6,Emily Chen,Product,70000,4
7,Robert Miller,Engineering,90000,10
8,Amanda White,Marketing,60000,3
9,Thomas Garcia,Finance,82000,7
10,Lisa Thompson,Engineering,78000,5
"""

# Updated CSV data to match the test expectations better
SALES_CSV_DATA = """quarter,region,product,revenue,units_sold,data_type
Q1,north_america,Laptop,128500,85,sales
Q1,south_america,Laptop,95000,65,sales  
Q1,europe,Laptop,110200,75,sales
Q1,asia,Laptop,142300,95,sales
Q2,north_america,Laptop,138600,90,sales
Q2,south_america,Laptop,105800,70,sales
Q2,europe,Laptop,115000,78,sales
Q2,asia,Laptop,155000,100,sales
"""


class CSVDataOutput(BaseModel):
    """Output schema for CSV data analysis."""

    data_type: str
    region: str
    summary: str  # More flexible field instead of specific quarter/year/currency


@pytest.fixture
def setup_csv_files():
    """Create temporary CSV files for testing."""
    with tempfile.TemporaryDirectory() as temp_dir:
        # Create the directory for CSV files
        data_dir = Path(temp_dir) / "csvs"
        data_dir.mkdir(parents=True, exist_ok=True)

        # Create employees.csv
        employee_path = data_dir / "employees.csv"
        with open(employee_path, "w") as f:
            f.write(EMPLOYEE_CSV_DATA)

        # Create sales.csv
        sales_path = data_dir / "sales.csv"
        with open(sales_path, "w") as f:
            f.write(SALES_CSV_DATA)

        yield temp_dir


@pytest.fixture
async def knowledge_base(setup_csv_files):
    # Use LanceDB instead of ChromaDB to avoid multiple filter issues
    vector_db = LanceDb(table_name="test_vectors", uri="tmp/lancedb")

    # Use the temporary directory with CSV files
    csv_dir = Path(setup_csv_files) / "csvs"
    print(f"Testing with CSV directory: {csv_dir}")

    # Create a knowledge base with the test CSV files
    knowledge = Knowledge(
        vector_db=vector_db,
    )

    reader = CSVReader(
        chunk=False,
    )

    await knowledge.ainsert(
        path=str(csv_dir),
        reader=reader,
        metadata={"data_type": "sales", "region": "north_america", "currency": "USD"},
    )
    return knowledge


@pytest.fixture
async def tagged_knowledge_base(setup_csv_files):
    """Each CSV under its own region, so a filter has something to exclude."""
    knowledge = Knowledge(vector_db=LanceDb(table_name=f"test_vectors_{uuid.uuid4().hex[:8]}", uri="tmp/lancedb"))
    csv_dir = Path(setup_csv_files) / "csvs"
    reader = CSVReader(chunk=False)
    await knowledge.ainsert(
        path=str(csv_dir / "sales.csv"), reader=reader, metadata={"data_type": "sales", "region": "north_america"}
    )
    await knowledge.ainsert(
        path=str(csv_dir / "employees.csv"), reader=reader, metadata={"data_type": "employees", "region": "europe"}
    )
    return knowledge


@pytest.mark.skipif(not os.environ.get("OPENAI_API_KEY"), reason="OPENAI_API_KEY not set")
@pytest.mark.parametrize(
    "region, expected, excluded",
    [("north_america", "Laptop", "John Smith"), ("europe", "John Smith", "Laptop")],
)
async def test_agentic_filters_exclude_nonmatching_documents(tagged_knowledge_base, region, expected, excluded):
    """The filters a model passes to the search tool reach the vector search."""
    agent = Agent(knowledge=tagged_knowledge_base, enable_agentic_knowledge_filters=True)
    tool = create_knowledge_search_tool(agent, enable_agentic_filters=True, async_mode=True)

    result = await tool.entrypoint(
        query="revenue, products and employees", filters=[KnowledgeFilter(key="region", value=region)]
    )

    assert expected in result
    assert excluded not in result


@pytest.mark.flaky(reruns=2)
@pytest.mark.skipif(not os.environ.get("OPENAI_API_KEY"), reason="OPENAI_API_KEY not set")
async def test_agentic_filtering_openai(knowledge_base):
    agent = Agent(model=OpenAIChat("gpt-5.2"), knowledge=knowledge_base, enable_agentic_knowledge_filters=True)
    response = await agent.arun(
        "Tell me about revenue performance and top selling products in the region north_america and data_type sales",
        markdown=True,
    )
    found_tool = False
    assert response.tools is not None, "Response tools should not be None"
    for tool in response.tools:
        # Tool name may be search_knowledge_base or search_knowledge_base_with_filters
        if "search_knowledge_base" in tool.tool_name:
            if "filters" in tool.tool_args:
                filters = tool.tool_args["filters"]
                assert filters, "Expected the model to pass filters"
                # Extract filter values for validation
                filter_dict = {}
                for f in filters:
                    if isinstance(f, dict) and "key" in f and "value" in f:
                        filter_dict[f["key"]] = f["value"]
                    elif isinstance(f, dict):
                        filter_dict.update(f)
                # Model should pass at least one of the requested filters
                has_region = filter_dict.get("region") == "north_america"
                has_data_type = filter_dict.get("data_type") == "sales"
                assert has_region or has_data_type, (
                    f"Expected at least one filter (region=north_america or data_type=sales), got: {filter_dict}"
                )
            found_tool = True
            break
    assert found_tool, "search_knowledge_base tool was not called"


@pytest.mark.flaky(reruns=2)
@pytest.mark.skipif(not os.environ.get("OPENAI_API_KEY"), reason="OPENAI_API_KEY not set")
async def test_agentic_filtering_openai_with_output_schema(knowledge_base):
    """Test agentic filtering with structured output schema - this was the original issue."""
    agent = Agent(
        model=OpenAIChat("gpt-5.2"),
        knowledge=knowledge_base,
        enable_agentic_knowledge_filters=True,
        output_schema=CSVDataOutput,
    )

    response = await agent.arun(
        "Tell me about revenue performance and top selling products in the region north_america and data_type sales",
        markdown=True,
    )
    found_tool = False
    assert response.tools is not None, "Response tools should not be None"
    for tool in response.tools:
        # Tool name may be search_knowledge_base or search_knowledge_base_with_filters
        if "search_knowledge_base" in tool.tool_name:
            # Strict tools keep filters nullable, so the model may search without them
            if tool.tool_args.get("filters"):
                filters = tool.tool_args["filters"]
                # Extract filter values for validation
                filter_dict = {}
                for f in filters:
                    if isinstance(f, dict) and "key" in f and "value" in f:
                        filter_dict[f["key"]] = f["value"]
                    elif isinstance(f, dict):
                        filter_dict.update(f)
                assert filter_dict.get("region") == "north_america"
                assert filter_dict.get("data_type") == "sales"
            found_tool = True
            break
    assert found_tool, "search_knowledge_base tool was not called"

    assert response.content is not None, "Response content should not be None"
    assert isinstance(response.content, CSVDataOutput), f"Expected CSVDataOutput, got {type(response.content)}"

    assert response.content.data_type == "sales"
    assert "north" in response.content.region.lower() or "america" in response.content.region.lower()
    assert response.content.summary is not None


@pytest.mark.skipif(not os.environ.get("GOOGLE_API_KEY"), reason="GOOGLE_API_KEY not set")
async def test_agentic_filtering_gemini(knowledge_base):
    agent = Agent(model=Gemini("gemini-flash-latest"), knowledge=knowledge_base, enable_agentic_knowledge_filters=True)
    response = await agent.arun(
        "Tell me about revenue performance and top selling products in the region north_america and data_type sales",
        markdown=True,
    )
    found_tool = False
    assert response.tools is not None, "Response tools should not be None"
    for tool in response.tools:
        # Tool name may be search_knowledge_base or search_knowledge_base_with_filters
        if "search_knowledge_base" in tool.tool_name:
            if "filters" in tool.tool_args:
                filters = tool.tool_args["filters"]
                assert filters, "Expected the model to pass filters"
                # Extract filter values for validation
                filter_dict = {}
                for f in filters:
                    if isinstance(f, dict) and "key" in f and "value" in f:
                        filter_dict[f["key"]] = f["value"]
                    elif isinstance(f, dict):
                        filter_dict.update(f)
                assert filter_dict.get("region") == "north_america"
                assert filter_dict.get("data_type") == "sales"
            found_tool = True
            break
    assert found_tool, "search_knowledge_base tool was not called"


@pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="ANTHROPIC_API_KEY not set")
async def test_agentic_filtering_claude(knowledge_base):
    agent = Agent(model=Claude("claude-sonnet-5-5"), knowledge=knowledge_base, enable_agentic_knowledge_filters=True)
    response = await agent.arun(
        "Tell me about revenue performance and top selling products in the region north_america and data_type sales",
        markdown=True,
    )
    found_tool = False
    assert response.tools is not None, "Response tools should not be None"
    for tool in response.tools:
        # Tool name may be search_knowledge_base or search_knowledge_base_with_filters
        if "search_knowledge_base" in tool.tool_name:
            if "filters" in tool.tool_args:
                filters = tool.tool_args["filters"]
                assert filters, "Expected the model to pass filters"
                # Extract filter values for validation
                filter_dict = {}
                for f in filters:
                    if isinstance(f, dict) and "key" in f and "value" in f:
                        filter_dict[f["key"]] = f["value"]
                    elif isinstance(f, dict):
                        filter_dict.update(f)
                assert filter_dict.get("region") == "north_america"
                assert filter_dict.get("data_type") == "sales"
            found_tool = True
            break
    assert found_tool, "search_knowledge_base tool was not called"
