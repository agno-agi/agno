"""
A workflow run whose input holds a Decimal must be saved, and must load back without losing digits.

The input of a run is stored in a JSON column. A Decimal left in it made the database reject the
whole run while the workflow still reported COMPLETED, so a fresh workflow could not load the run.

Tests cover:
- to_json_safe_input(): what is converted and what is left alone
- WorkflowRunOutput, StepInput and WorkflowExecutionInput: to_dict() is plain JSON
- SqliteDb and AsyncSqliteDb: a fresh workflow loads the run, with the Decimal digits intact
- Inputs without a Decimal are stored exactly as before
"""

import json
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID

import pytest
from pydantic import BaseModel, ConfigDict

from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.run.base import RunStatus
from agno.run.workflow import WorkflowRunOutput
from agno.utils.serialize import to_json_safe_input
from agno.workflow import HumanReview, Step, StepInput, StepOutput, Workflow
from agno.workflow.types import WorkflowExecutionInput

# Values a float cannot hold: trailing zeros, more digits than a double, and a large exponent.
PRECISE_DECIMALS = [
    "12.50",
    "0.1",
    "0.10000000000000000000000000001",
    "123456789012345678901234567890.123456789012345678901234567890",
    "-0.000000000000000000000000000001",
    "1E+30",
    "0",
]


class ReportInput(BaseModel):
    amount: Decimal


class Currency(str, Enum):
    usd = "USD"
    eur = "EUR"


class LineItem(BaseModel):
    sku: str
    price: Decimal
    note: Optional[str] = None


class InvoiceInput(BaseModel):
    invoice_id: UUID
    issued_on: date
    created_at: datetime
    currency: Currency
    total: Decimal
    items: List[LineItem]
    rates: Dict[str, Decimal]


class PlainInput(BaseModel):
    topic: str
    count: int
    ratio: float
    tags: List[str]
    draft: bool = False
    note: Optional[str] = None


class Opaque:
    pass


class OpaqueInput(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    amount: Decimal
    thing: Opaque


def _invoice() -> InvoiceInput:
    return InvoiceInput(
        invoice_id=UUID("12345678-1234-5678-1234-567812345678"),
        issued_on=date(2026, 1, 31),
        created_at=datetime(2026, 1, 31, 12, 30, 45, tzinfo=timezone.utc),
        currency=Currency.eur,
        total=Decimal("1234567890.123456789012345678"),
        items=[
            LineItem(sku="A-1", price=Decimal("0.10")),
            LineItem(sku="B-2", price=Decimal("19.990"), note="discounted"),
        ],
        rates={"vat": Decimal("0.1900")},
    )


def _make_report(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Report ready")


def _report_workflow(db: Any, **kwargs: Any) -> Workflow:
    return Workflow(id="report", steps=[_make_report], db=db, telemetry=False, **kwargs)


@pytest.fixture
def db_file(tmp_path) -> str:
    return str(tmp_path / "workflow.db")


# ---------------------------------------------------------------------------
# to_json_safe_input
# ---------------------------------------------------------------------------


class TestToJsonSafeInput:
    @pytest.mark.parametrize("digits", PRECISE_DECIMALS)
    def test_decimal_becomes_its_exact_string(self, digits):
        result = to_json_safe_input(Decimal(digits))

        assert isinstance(result, str)
        assert Decimal(result) == Decimal(digits)
        # The exponent is kept too, so trailing zeros survive.
        assert Decimal(result).as_tuple() == Decimal(digits).as_tuple()

    def test_decimal_is_never_turned_into_a_float(self):
        digits = "0.10000000000000000000000000001"

        result = to_json_safe_input({"amount": Decimal(digits)})

        assert result == {"amount": digits}
        assert Decimal(digits) != Decimal(float(Decimal(digits)))

    def test_model_fields_become_json_types(self):
        result = to_json_safe_input(_invoice())

        assert result == {
            "invoice_id": "12345678-1234-5678-1234-567812345678",
            "issued_on": "2026-01-31",
            "created_at": "2026-01-31T12:30:45Z",
            "currency": "EUR",
            "total": "1234567890.123456789012345678",
            "items": [{"sku": "A-1", "price": "0.10"}, {"sku": "B-2", "price": "19.990", "note": "discounted"}],
            "rates": {"vat": "0.1900"},
        }
        assert json.loads(json.dumps(result)) == result

    def test_models_and_decimals_nested_in_containers(self):
        value = {
            "items": [ReportInput(amount=Decimal("1.10")), {"deep": (Decimal("2.20"), "text")}],
            "total": Decimal("3.30"),
        }

        result = to_json_safe_input(value)

        assert result == {"items": [{"amount": "1.10"}, {"deep": ["2.20", "text"]}], "total": "3.30"}

    @pytest.mark.parametrize(
        "value",
        [
            None,
            "a plain message",
            "",
            0,
            42,
            1.5,
            True,
            False,
            {},
            [],
            {"topic": "AI", "count": 3, "ratio": 0.25, "tags": ["a", "b"], "nested": {"ok": True, "none": None}},
            ["a", 1, 2.5, None, {"k": "v"}],
        ],
    )
    def test_plain_json_values_come_back_equal(self, value):
        result = to_json_safe_input(value)

        assert result == value
        assert type(result) is type(value)

    def test_float_is_left_as_a_float(self):
        result = to_json_safe_input({"ratio": 0.1})

        assert isinstance(result["ratio"], float)

    def test_the_input_is_not_mutated(self):
        amount = Decimal("12.50")
        value = {"amount": amount, "items": [amount]}

        to_json_safe_input(value)

        assert value == {"amount": amount, "items": [amount]}
        assert value["amount"] is amount

    def test_unknown_objects_are_left_as_is(self):
        thing = Opaque()

        assert to_json_safe_input(thing) is thing
        assert to_json_safe_input({"thing": thing})["thing"] is thing

    def test_model_pydantic_cannot_dump_to_json_still_returns_a_dict(self):
        thing = Opaque()

        result = to_json_safe_input(OpaqueInput(amount=Decimal("12.50"), thing=thing))

        assert result["thing"] is thing


# ---------------------------------------------------------------------------
# to_dict() of the classes that carry the workflow input
# ---------------------------------------------------------------------------


class TestWorkflowRunOutputToDict:
    def test_schema_input_with_decimal_is_plain_json(self):
        run = WorkflowRunOutput(run_id="r1", input=ReportInput(amount=Decimal("12.50")))

        data = run.to_dict()

        assert data["input"] == {"amount": "12.50"}
        # The standard encoder must accept it: not every database has a custom one.
        json.dumps(data)

    def test_to_dict_leaves_the_input_on_the_run_untouched(self):
        run_input = ReportInput(amount=Decimal("12.50"))
        run = WorkflowRunOutput(run_id="r1", input=run_input)

        run.to_dict()

        assert run.input is run_input
        assert run.input.amount == Decimal("12.50")

    @pytest.mark.parametrize("digits", PRECISE_DECIMALS)
    def test_decimal_survives_to_dict_json_and_from_dict(self, digits):
        run = WorkflowRunOutput(run_id="r1", input=ReportInput(amount=Decimal(digits)))

        restored = WorkflowRunOutput.from_dict(json.loads(json.dumps(run.to_dict())))

        assert isinstance(restored.input, dict)
        assert isinstance(restored.input["amount"], str)
        revalidated = ReportInput.model_validate(restored.input)
        assert revalidated.amount.as_tuple() == Decimal(digits).as_tuple()

    def test_dict_input_with_decimal_is_plain_json(self):
        run = WorkflowRunOutput(run_id="r1", input={"amount": Decimal("12.50"), "label": "Q1"})

        data = run.to_dict()

        assert data["input"] == {"amount": "12.50", "label": "Q1"}
        json.dumps(data)

    def test_list_of_models_input_is_plain_json(self):
        run = WorkflowRunOutput(run_id="r1", input=[ReportInput(amount=Decimal("1.10")), "text"])

        data = run.to_dict()

        assert data["input"] == [{"amount": "1.10"}, "text"]
        json.dumps(data)

    def test_none_fields_of_a_model_are_still_excluded(self):
        run = WorkflowRunOutput(run_id="r1", input=LineItem(sku="A-1", price=Decimal("0.10")))

        assert run.to_dict()["input"] == {"sku": "A-1", "price": "0.10"}

    @pytest.mark.parametrize(
        "value",
        [
            "a plain message",
            {"topic": "AI", "count": 3, "ratio": 0.25, "tags": ["a", "b"], "nested": {"ok": True}},
            ["a", 1, 2.5, None, {"k": "v"}],
        ],
    )
    def test_plain_inputs_are_stored_unchanged(self, value):
        run = WorkflowRunOutput(run_id="r1", input=value)

        data = run.to_dict()

        assert data["input"] == value
        assert WorkflowRunOutput.from_dict(json.loads(json.dumps(data))).input == value

    def test_plain_model_input_matches_its_python_dump(self):
        model = PlainInput(topic="AI", count=3, ratio=0.25, tags=["a", "b"])
        run = WorkflowRunOutput(run_id="r1", input=model)

        # No field needs converting, so the stored form is what it was before JSON mode.
        assert run.to_dict()["input"] == model.model_dump(exclude_none=True)

    def test_no_input_key_without_an_input(self):
        assert "input" not in WorkflowRunOutput(run_id="r1").to_dict()


class TestStepInputToDict:
    def test_model_input_with_decimal_is_plain_json(self):
        data = StepInput(input=ReportInput(amount=Decimal("12.50"))).to_dict()

        assert data["input"] == {"amount": "12.50"}
        json.dumps(data)

    def test_dict_and_list_inputs_with_decimal_are_plain_json(self):
        assert StepInput(input={"amount": Decimal("12.50")}).to_dict()["input"] == {"amount": "12.50"}
        assert StepInput(input=[Decimal("12.50"), "x"]).to_dict()["input"] == ["12.50", "x"]

    def test_plain_inputs_are_unchanged(self):
        assert StepInput(input="hello").to_dict()["input"] == "hello"
        assert StepInput(input={"k": [1, 2.5, None]}).to_dict()["input"] == {"k": [1, 2.5, None]}
        assert StepInput().to_dict()["input"] is None

    def test_roundtrip_keeps_the_decimal_digits(self):
        step_input = StepInput(input=ReportInput(amount=Decimal("0.10000000000000000000000000001")))

        restored = StepInput.from_dict(json.loads(json.dumps(step_input.to_dict())))

        assert restored.input == {"amount": "0.10000000000000000000000000001"}


class TestWorkflowExecutionInputToDict:
    def test_model_input_with_decimal_is_plain_json(self):
        data = WorkflowExecutionInput(input=ReportInput(amount=Decimal("12.50"))).to_dict()

        assert data["input"] == {"amount": "12.50"}
        json.dumps(data)

    def test_dict_input_with_decimal_is_plain_json(self):
        data = WorkflowExecutionInput(input={"amount": Decimal("12.50")}).to_dict()

        assert data["input"] == {"amount": "12.50"}

    def test_plain_inputs_are_unchanged(self):
        assert WorkflowExecutionInput(input="hello").to_dict()["input"] == "hello"
        assert WorkflowExecutionInput(input={"k": [1, 2]}).to_dict()["input"] == {"k": [1, 2]}


# ---------------------------------------------------------------------------
# SqliteDb: a fresh workflow loads the run
# ---------------------------------------------------------------------------


class TestSqliteRoundTrip:
    def test_fresh_workflow_loads_run_with_decimal_schema_input(self, db_file):
        """The reproduction from the bug report."""
        workflow = _report_workflow(SqliteDb(db_file=db_file), input_schema=ReportInput)

        result = workflow.run(input={"amount": "12.50"}, session_id="reports")

        assert result.status == RunStatus.completed
        reader = Workflow(id="report", db=SqliteDb(db_file=db_file), telemetry=False)
        saved = reader.get_run(result.run_id, session_id="reports")
        assert saved is not None
        assert saved.status == RunStatus.completed
        assert saved.content == "Report ready"
        assert saved.input == {"amount": "12.50"}
        assert ReportInput.model_validate(saved.input).amount.as_tuple() == Decimal("12.50").as_tuple()

    @pytest.mark.parametrize("digits", PRECISE_DECIMALS)
    def test_decimal_digits_survive_the_database(self, db_file, digits):
        workflow = _report_workflow(SqliteDb(db_file=db_file), input_schema=ReportInput)

        result = workflow.run(input=ReportInput(amount=Decimal(digits)), session_id="reports")

        reader = Workflow(id="report", db=SqliteDb(db_file=db_file), telemetry=False)
        saved = reader.get_run(result.run_id, session_id="reports")
        assert saved is not None
        assert isinstance(saved.input["amount"], str)
        assert ReportInput.model_validate(saved.input).amount.as_tuple() == Decimal(digits).as_tuple()

    def test_step_still_receives_the_decimal(self, db_file):
        seen: List[Any] = []

        def capture(step_input: StepInput) -> StepOutput:
            seen.append(step_input.input)
            return StepOutput(content="done")

        workflow = Workflow(
            id="report", steps=[capture], input_schema=ReportInput, db=SqliteDb(db_file=db_file), telemetry=False
        )

        result = workflow.run(input={"amount": "12.50"}, session_id="reports")

        assert isinstance(seen[0], ReportInput)
        assert seen[0].amount == Decimal("12.50")
        # The run handed back to the caller keeps the validated model as well.
        assert isinstance(result.input, ReportInput)

    def test_nested_schema_input_round_trips(self, db_file):
        invoice = _invoice()
        workflow = _report_workflow(SqliteDb(db_file=db_file), input_schema=InvoiceInput)

        result = workflow.run(input=invoice, session_id="invoices")

        reader = Workflow(id="report", db=SqliteDb(db_file=db_file), telemetry=False)
        saved = reader.get_run(result.run_id, session_id="invoices")
        assert saved is not None
        restored = InvoiceInput.model_validate(saved.input)
        assert restored == invoice
        assert restored.total.as_tuple() == invoice.total.as_tuple()
        assert [item.price.as_tuple() for item in restored.items] == [item.price.as_tuple() for item in invoice.items]
        assert restored.rates["vat"].as_tuple() == invoice.rates["vat"].as_tuple()

    @pytest.mark.parametrize(
        "run_input, stored",
        [
            ({"amount": Decimal("12.50"), "label": "Q1"}, {"amount": "12.50", "label": "Q1"}),
            ([Decimal("12.50"), {"fee": Decimal("0.05")}], ["12.50", {"fee": "0.05"}]),
            ([ReportInput(amount=Decimal("12.50"))], [{"amount": "12.50"}]),
            (ReportInput(amount=Decimal("12.50")), {"amount": "12.50"}),
        ],
        ids=["dict", "list", "list_of_models", "model_without_schema"],
    )
    def test_decimal_input_without_a_schema_is_saved(self, db_file, run_input, stored):
        workflow = _report_workflow(SqliteDb(db_file=db_file))

        result = workflow.run(input=run_input, session_id="reports")

        reader = Workflow(id="report", db=SqliteDb(db_file=db_file), telemetry=False)
        saved = reader.get_run(result.run_id, session_id="reports")
        assert saved is not None
        assert saved.input == stored

    @pytest.mark.parametrize(
        "run_input",
        [
            "Summarize the quarter",
            {"topic": "AI", "count": 3, "ratio": 0.25, "tags": ["a", "b"], "nested": {"ok": True}},
            ["first", "second", 3],
        ],
        ids=["str", "dict", "list"],
    )
    def test_plain_inputs_round_trip_unchanged(self, db_file, run_input):
        workflow = _report_workflow(SqliteDb(db_file=db_file))

        result = workflow.run(input=run_input, session_id="plain")

        reader = Workflow(id="report", db=SqliteDb(db_file=db_file), telemetry=False)
        saved = reader.get_run(result.run_id, session_id="plain")
        assert saved is not None
        assert saved.status == RunStatus.completed
        assert saved.input == run_input

    def test_plain_schema_input_round_trips_unchanged(self, db_file):
        workflow = _report_workflow(SqliteDb(db_file=db_file), input_schema=PlainInput)
        payload = {"topic": "AI", "count": 3, "ratio": 0.25, "tags": ["a", "b"]}

        result = workflow.run(input=payload, session_id="plain")

        reader = Workflow(id="report", db=SqliteDb(db_file=db_file), telemetry=False)
        saved = reader.get_run(result.run_id, session_id="plain")
        assert saved is not None
        assert saved.input == {**payload, "draft": False}
        assert isinstance(saved.input["ratio"], float)
        assert PlainInput.model_validate(saved.input) == PlainInput(**payload)

    def test_every_run_of_a_session_is_saved(self, db_file):
        workflow = _report_workflow(SqliteDb(db_file=db_file), input_schema=ReportInput)

        first = workflow.run(input={"amount": "1.10"}, session_id="reports")
        second = workflow.run(input={"amount": "2.20"}, session_id="reports")

        reader = Workflow(id="report", db=SqliteDb(db_file=db_file), telemetry=False)
        assert reader.get_run(first.run_id, session_id="reports").input == {"amount": "1.10"}
        assert reader.get_run(second.run_id, session_id="reports").input == {"amount": "2.20"}

    def test_streamed_run_is_saved(self, db_file):
        workflow = _report_workflow(SqliteDb(db_file=db_file), input_schema=ReportInput)

        events = list(workflow.run(input={"amount": "12.50"}, session_id="reports", stream=True, stream_events=True))

        run_id = next(event.run_id for event in events if getattr(event, "run_id", None))
        reader = Workflow(id="report", db=SqliteDb(db_file=db_file), telemetry=False)
        saved = reader.get_run(run_id, session_id="reports")
        assert saved is not None
        assert saved.input == {"amount": "12.50"}

    def test_paused_run_is_saved_and_a_fresh_workflow_continues_it(self, db_file):
        seen: List[Any] = []

        def capture(step_input: StepInput) -> StepOutput:
            seen.append(step_input.input)
            return StepOutput(content="approved report")

        def build() -> Workflow:
            return Workflow(
                id="report",
                steps=[Step(name="report", executor=capture, human_review=HumanReview(requires_confirmation=True))],
                input_schema=ReportInput,
                db=SqliteDb(db_file=db_file),
                telemetry=False,
            )

        paused = build().run(input={"amount": "12.50"}, session_id="reports")
        assert paused.is_paused

        reader = build()
        saved = reader.get_run(paused.run_id, session_id="reports")
        assert saved is not None
        assert saved.is_paused
        assert saved.input == {"amount": "12.50"}

        for requirement in saved.step_requirements or []:
            requirement.confirm()
        finished = reader.continue_run(saved)

        assert finished.status == RunStatus.completed
        assert finished.content == "approved report"
        assert len(seen) == 1
        amount = seen[0]["amount"] if isinstance(seen[0], dict) else seen[0].amount
        assert Decimal(amount).as_tuple() == Decimal("12.50").as_tuple()
        final = build().get_run(paused.run_id, session_id="reports")
        assert final is not None
        assert final.status == RunStatus.completed
        assert final.input == {"amount": "12.50"}


# ---------------------------------------------------------------------------
# AsyncSqliteDb
# ---------------------------------------------------------------------------


class TestAsyncSqliteRoundTrip:
    async def test_fresh_workflow_loads_run_with_decimal_schema_input(self, db_file):
        workflow = _report_workflow(AsyncSqliteDb(db_file=db_file), input_schema=ReportInput)

        result = await workflow.arun(input={"amount": "12.50"}, session_id="reports")

        assert result.status == RunStatus.completed
        reader = Workflow(id="report", db=AsyncSqliteDb(db_file=db_file), telemetry=False)
        saved = await reader.aget_run(result.run_id, session_id="reports")
        assert saved is not None
        assert saved.status == RunStatus.completed
        assert saved.input == {"amount": "12.50"}

    @pytest.mark.parametrize("digits", PRECISE_DECIMALS)
    async def test_decimal_digits_survive_the_database(self, db_file, digits):
        workflow = _report_workflow(AsyncSqliteDb(db_file=db_file), input_schema=ReportInput)

        result = await workflow.arun(input=ReportInput(amount=Decimal(digits)), session_id="reports")

        reader = Workflow(id="report", db=AsyncSqliteDb(db_file=db_file), telemetry=False)
        saved = await reader.aget_run(result.run_id, session_id="reports")
        assert saved is not None
        assert ReportInput.model_validate(saved.input).amount.as_tuple() == Decimal(digits).as_tuple()

    async def test_dict_input_with_decimal_is_saved(self, db_file):
        workflow = _report_workflow(AsyncSqliteDb(db_file=db_file))

        result = await workflow.arun(input={"amount": Decimal("12.50")}, session_id="reports")

        reader = Workflow(id="report", db=AsyncSqliteDb(db_file=db_file), telemetry=False)
        saved = await reader.aget_run(result.run_id, session_id="reports")
        assert saved is not None
        assert saved.input == {"amount": "12.50"}

    async def test_plain_input_round_trips_unchanged(self, db_file):
        workflow = _report_workflow(AsyncSqliteDb(db_file=db_file))

        result = await workflow.arun(input={"topic": "AI", "ratio": 0.25}, session_id="plain")

        reader = Workflow(id="report", db=AsyncSqliteDb(db_file=db_file), telemetry=False)
        saved = await reader.aget_run(result.run_id, session_id="plain")
        assert saved is not None
        assert saved.input == {"topic": "AI", "ratio": 0.25}
