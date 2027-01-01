import json
from decimal import Decimal

from pydantic import BaseModel

from agno.run.workflow import WorkflowRunOutput


class ReportInput(BaseModel):
    amount: Decimal


def test_to_dict_serializes_pydantic_input_as_json():
    run = WorkflowRunOutput(run_id="r1", input=ReportInput(amount=Decimal("12.50")))
    data = run.to_dict()
    assert data["input"] == {"amount": "12.50"}
    json.dumps(data)
