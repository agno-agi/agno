"""Exercise label validation and checkpoint recovery without provider credentials."""

import asyncio
import json
import runpy
import sys
from pathlib import Path
from shutil import copyfile
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from agno.agent import Agent, RunOutput
from agno.exceptions import RunStatusError
from agno.run.base import RunStatus

ROOT = Path(__file__).resolve().parents[2] / "23_data_labeling"
BATCH = ROOT / "26_scale_out"


def test_review_saved_labels(capsys):
    runpy.run_path(str(ROOT / "00_quickstart/review_labels.py"), run_name="__main__")
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("Accept positive")
    assert lines[1].startswith("Review neutral")
    assert lines[2].startswith("Review negative")
    assert lines[3] == "Accepted 1 of 3. Sent 2 for review."


@pytest.mark.parametrize("file", ["locate_subject", "with_confidence", "multi_object"])
def test_box_must_fit_image(file, monkeypatch):
    def predict(self, *args, **kwargs):
        box = dict(label="boat", x=0.8, y=0.1, width=0.3, height=0.5)
        if file == "multi_object":
            box = {"boxes": [dict(box, x=0), box]}
        elif file == "with_confidence":
            box["confidence"] = "high"
        return RunOutput(content=self.output_schema(**box), status=RunStatus.completed)

    monkeypatch.setattr(Agent, "run", predict)
    with pytest.raises(ValueError, match="beyond the image"):
        runpy.run_path(
            str(ROOT / f"08_image_bounding_boxes/{file}.py"), run_name="__main__"
        )


@pytest.mark.parametrize(
    "status, error",
    [(RunStatus.error, RunStatusError), (RunStatus.completed, ValueError)],
)
def test_document_needs_valid_label(status, error, monkeypatch):
    monkeypatch.setattr(
        Agent, "run", Mock(return_value=RunOutput(status=status, content="unparsed"))
    )
    with pytest.raises(error):
        runpy.run_path(
            str(ROOT / "15_document_classification/classify_document.py"),
            run_name="__main__",
        )


@pytest.fixture
def reviews(monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "agno.models.google",
        SimpleNamespace(Gemini=Mock(return_value=None)),
    )
    shared = SimpleNamespace(**runpy.run_path(str(BATCH / "_reviews.py")))
    monkeypatch.setitem(sys.modules, "_reviews", shared)
    return shared


def test_resume_checks_saved_labels_before_requests(reviews, tmp_path, monkeypatch):
    script = copyfile(BATCH / "resumable.py", tmp_path / "resumable.py")
    run = AsyncMock(
        return_value=RunOutput(
            content=reviews.Classification(label="neutral"), status=RunStatus.completed
        )
    )
    monkeypatch.setattr(Agent, "arun", run)
    runpy.run_path(str(script), run_name="__main__")
    checkpoint = tmp_path / "data/generated/labels.jsonl"
    saved = checkpoint.read_text()
    assert len(saved.splitlines()) == run.await_count == 30

    runpy.run_path(str(script), run_name="__main__")
    assert checkpoint.read_text() == saved
    row = json.loads(saved.splitlines()[0])
    for invalid in (
        saved + json.dumps(row) + "\n",
        json.dumps(dict(row, text="different review")) + "\n",
        json.dumps(dict(row, label="unknown")) + "\n",
        saved[:-1],
    ):
        checkpoint.write_text(invalid)
        with pytest.raises(ValueError):
            runpy.run_path(str(script), run_name="__main__")
        assert checkpoint.read_text() == invalid
    assert run.await_count == 30


def test_retry_rejects_failed_run_even_with_label(reviews, monkeypatch):
    stale = reviews.Classification(label="positive")
    failed = RunOutput(status=RunStatus.error, content=stale)
    run = AsyncMock(return_value=failed)
    monkeypatch.setattr(Agent, "arun", run)
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    with pytest.raises(RuntimeError, match="r01") as error:
        asyncio.run(reviews.classify(reviews.ROWS[0]))
    assert isinstance(error.value.__cause__, RunStatusError)
    assert run.await_count == 3


def test_missing_usage_skips_projection(reviews, monkeypatch, capsys):
    results = [
        {"label": "positive", "metrics": SimpleNamespace(input_tokens=10)},
        {"label": "neutral", "metrics": None},
    ]
    monkeypatch.setitem(
        sys.modules,
        "label_concurrently",
        SimpleNamespace(label_batch=AsyncMock(return_value=results)),
    )
    runpy.run_path(str(BATCH / "with_cost_tracking.py"), run_name="__main__")
    output = capsys.readouterr().out
    assert "Usage available for 1 of 2 rows" in output
    assert "$" not in output


def test_incomplete_review_preserves_previous_dataset(tmp_path, monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "agno.models.google",
        SimpleNamespace(Gemini=Mock(return_value=None)),
    )
    folder = ROOT / "22_dataset_curation"
    script = copyfile(
        folder / "filter_by_quality.py", tmp_path / "filter_by_quality.py"
    )
    data = tmp_path / "data"
    output = data / "generated/curated.jsonl"
    output.parent.mkdir(parents=True)
    output.write_text('{"instruction":"previous batch"}\n')
    sample = {"instruction": "Add one and two", "response": "Three"}
    (data / "sample_rows.jsonl").write_text((json.dumps(sample) + "\n") * 2)
    attempts = []

    def grade(self, *args):
        attempts.append(args)
        status = RunStatus.completed if len(attempts) == 1 else RunStatus.error
        verdict = self.output_schema(score=5, verdict="keep", reason="Correct")
        return RunOutput(status=status, content=verdict)

    monkeypatch.setattr(Agent, "run", grade)
    with pytest.raises(RuntimeError, match="RowVerdict"):
        runpy.run_path(str(script), run_name="__main__")
    assert len(attempts) == 4
    assert output.read_text() == '{"instruction":"previous batch"}\n'
