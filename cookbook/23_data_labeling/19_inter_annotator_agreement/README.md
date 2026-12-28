# Compare annotators

Start with the sample votes. Both commands use only Python 3.10 or later and the [shared formulas](_agreement.py). Run from the repository root.

```bash
python cookbook/23_data_labeling/19_inter_annotator_agreement/compare_labels.py
python cookbook/23_data_labeling/19_inter_annotator_agreement/jury_votes.py
```

- [Review sentiment labels](compare_labels.py) prints a table of 12 reviews and three sets of labels. The sample sends three reviews to a person because the labels differ. Try changing one vote on the last review.
- [Compare preference votes](jury_votes.py) counts 23 votes on eight answer pairs. One juror sits out the first question. The sample gives answer A 83% of the votes. Compare raw agreement of 0.792 with an alpha of 0.304. The skew in the votes makes agreement more likely by chance.

## Read the scores

Raw agreement averages the fraction of agreeing pairs per item. Cohen’s kappa compares two raters on their shared items. Fleiss’ kappa uses only the rows where every rater voted. Krippendorff’s nominal alpha uses all rows with at least two votes. If everyone always chooses the same category, the chance-corrected scores are undefined and display as `nan`.

## Collect fresh votes

Install `agno google-genai pydantic` and set `GOOGLE_API_KEY`. Add `--live` to either command to send the examples to Gemini. Expect 36 model requests for sentiment or 23 for the jury. Charges may apply.

The three prompts share one model at temperature zero. They measure how the wording of a guideline influences answers. They do not represent independent people. Results can still vary across runs. Compare this with [pairwise judgments](../05_text_pairwise_preference/) and [quality review](../18_quality_review/).
