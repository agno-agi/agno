# Review sentiment labels

Start with three saved predictions. Decide which ones to accept and which reviews a person should read.

Run this from the repository root with Python 3.10 or later. It uses only the standard library.

```bash
python cookbook/23_data_labeling/00_quickstart/review_labels.py
```

One review is accepted. The other two go to a reviewer. In [review_labels.py](review_labels.py), change the condition to `confidence in {"high", "medium"}` and run it again. Which sentence leaves the review queue?

A model can be confident and wrong. Before automating this decision, compare the accepted labels with a sample checked by a person.

To generate fresh predictions for the same three reviews, try [classification with confidence](../01_text_classification/with_confidence.py). See [setup and costs](../01_text_classification/README.md#run) before running it.
