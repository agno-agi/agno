"""Regression cases for the shared agreement calculations used in the labeling cookbook."""

import math
import runpy
from pathlib import Path

import pytest

metrics = runpy.run_path(
    str(
        Path(__file__).resolve().parents[2]
        / "23_data_labeling"
        / "_19_inter_annotator_agreement"
        / "_agreement.py"
    )
)
raw = metrics["raw_agreement"]
fleiss = metrics["fleiss_kappa"]
alpha = metrics["krippendorff_alpha"]
cohen = metrics["cohen_kappa"]


@pytest.mark.parametrize(
    "labels", [("positive", "negative", "neutral"), ("a", "b", "tie")]
)
def test_unanimous_votes(labels):
    rows = [[label] * 3 for label in labels]
    assert raw(rows) == pytest.approx(1)
    assert fleiss(rows) == pytest.approx(1)
    assert alpha(rows) == pytest.approx(1)
    assert cohen(labels, labels) == pytest.approx(1)


def test_balanced_raters_match_at_chance():
    rows = [
        ["positive", "positive"],
        ["positive", "negative"],
        ["negative", "negative"],
        ["negative", "positive"],
    ]
    assert raw(rows) == pytest.approx(0.5)
    assert fleiss(rows) == pytest.approx(0)
    # Four observed disagreements divided by 32/7 expected disagreements.
    assert alpha(rows) == pytest.approx(1 / 8)
    assert cohen([r[0] for r in rows], [r[1] for r in rows]) == pytest.approx(0)


def test_recusal_omits_only_the_missing_vote():
    rows = [["a", "a", None], ["a", "b", "b"], ["b", "b", "b"]]
    assert raw(rows) == pytest.approx(7 / 9)
    # Three a and five b votes give 30/7 expected disagreements, with two observed.
    assert alpha(rows) == pytest.approx(8 / 15)
    assert fleiss(rows[1:]) == pytest.approx(-0.2)
    assert cohen(["a", "a", "b"], [None, "b", "b"]) == pytest.approx(0)
    with pytest.raises(ValueError, match="complete rows"):
        fleiss(rows)


def test_single_category_has_no_chance_corrected_score():
    rows = [["a", "a"], ["a", "a"]]
    assert raw(rows) == 1
    assert math.isnan(fleiss(rows))
    assert math.isnan(alpha(rows))
    assert math.isnan(cohen(["a", "a"], ["a", "a"]))


@pytest.mark.parametrize("score", [raw, fleiss, alpha])
def test_no_pairable_votes(score):
    with pytest.raises(ValueError):
        score([["a"], ["b"]])


def test_cohen_requires_aligned_columns_and_a_shared_item():
    with pytest.raises(ValueError):
        cohen(["a"], ["a", "b"])
    with pytest.raises(ValueError):
        cohen(["a", None], [None, "b"])
