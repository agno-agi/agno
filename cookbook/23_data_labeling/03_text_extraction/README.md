# Text Extraction

Extract typed structured data from free-form text. The output is a Pydantic
object whose schema you control. The most common labeling shape in
production today.

## Files

- `extract_contact.py` — text → flat typed object (single record).
- `with_confidence.py` — adds per-field confidence using a shared
  `ConfidentField` wrapper.
- `nested.py` — extract a list of nested sub-objects (action items, line
  items, attendees, etc.).

## When to use

- Pull contact info out of an email signature.
- Extract action items from a meeting transcript.
- Lift fields from unstructured user input into a database row.

If you only need a single label, use
[`01_text_classification/`](../01_text_classification/). If you need character
positions of mentioned entities, see
[`04_text_span_labeling/`](../04_text_span_labeling/).

## Run

Install `agno openai` and set `OPENAI_API_KEY`. Run from the repository root. Each script sends one to three example inputs to OpenAI and can incur charges.

Check that absent contact details stay null. In the meeting example, look for named owners and deadlines copied from the transcript.

```bash
python cookbook/23_data_labeling/03_text_extraction/extract_contact.py
python cookbook/23_data_labeling/03_text_extraction/with_confidence.py
python cookbook/23_data_labeling/03_text_extraction/nested.py
```
