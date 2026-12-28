# Test Log -- 01_input_output

## 28 December 2026 · Input and output checks

**PASS** All 13 scripts ran with simulated responses in both environments. Both input forms rejected zero sources before a request. Checked typed output, recipe and parser follow-ups, three suggested questions, the photo URL, streamed text and two separate saved guides. A simulated failure left the guides intact. [structured_quote.py](structured_quote.py) accepted a missing price for an unavailable quote, calculated $125.00 for ten shares at $12.50 and rejected both status mismatches, zero and infinity. No live lookups.

## 27 December 2026 · Offline verification

Tests used temporary storage, scripted model replies and local fixtures. Live providers were not exercised.

### structured_quote.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/01_input_output/structured_quote.py` from the repository root.

**Result:** A validated $12.50 fixture produced a $125.00 total for ten shares.

---

### typed_research_request.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/01_input_output/typed_research_request.py` from the repository root.

**Result:** Both valid requests yielded typed reports. Three malformed inputs failed validation before model invocation.

---

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### save_to_file.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/01_input_output/save_to_file.py` from the repository root.

**Result:** Two successful answers produced separate, verified Markdown files. A simulated provider error, empty answer and readback mismatch left both files unchanged and no new guide.

---

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### expected_output.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/01_input_output/expected_output.py` from the repository root.

**Result:** The formatting request reached the model instructions separately from the question. This checks the hint, not compliance by a live model.

---

### input_formats.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/01_input_output/input_formats.py` from the repository root.

**Result:** The Responses request contained `input_text` followed by `input_image` with the original URL. No image was fetched.

---

### response_as_variable.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/01_input_output/response_as_variable.py` from the repository root.

**Result:** A successful response supplied the subject and the unchanged body followed it. No email service was used.

---

### save_to_file.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/01_input_output/save_to_file.py` from the repository root.

**Result:** Two runs produced distinct files. Both matched their replies, including an accented character.

---

### streaming.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/01_input_output/streaming.py` from the repository root.

**Result:** A simulated streaming response reached the terminal. The request enabled streaming.

---

## 25 December 2026 · Agent guide checks

The development and demo interpreters imported the listed scripts without credentials, stdout or working-directory changes. Tests ran in temporary directories with network access blocked and simulated provider replies. Live model behavior and external data remain unverified.

| Script | Status | Offline result |
| --- | --- | --- |
| [followup_suggestions.py](followup_suggestions.py) | PASS (offline) | The second request included the prior answer and asked for three suggestions. The script printed them in order and rejected malformed suggestions. |
| [followup_suggestions_streaming.py](followup_suggestions_streaming.py) | PASS (offline) | Observed the streamed answer, a separate follow-up request using `gpt-5-mini`, and three numbered suggestions from the completion event. Invalid suggestions failed visibly. |
| [input_schema.py](input_schema.py) | PASS (offline) | Dictionary and model inputs sent the same research request. Three fixture titles reached the agent. Out-of-range counts in both modes failed before any requests. |
| [output_schema.py](output_schema.py) | PASS (offline) | Verified the requested schema and parsed the printed news JSON. A malformed reply failed visibly. |
| [output_model.py](output_model.py) | PASS (offline) | The output model received the pantry result and its own prompt. The primary model's final answer was excluded. A skipped pantry call failed visibly. |
| [parser_model.py](parser_model.py) | PASS (offline) | The parser received the primary reply, extraction prompt and trip schema. Checked the park plan and rejection of invalid output. |

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### expected_output.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates expected output. Ran successfully and produced expected output.
**Result:** Completed successfully in 4s.

---

### input_formats.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates input formats. Ran successfully and produced expected output.
**Result:** Completed successfully in 2s.

---

### input_schema.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates input schema. Ran successfully and produced expected output.
**Result:** Completed successfully in 101s.

---

### output_model.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates output model. Ran successfully and produced expected output.
**Result:** Completed successfully in 49s.

---

### output_schema.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates output schema. Ran successfully and produced expected output.
**Result:** Completed successfully in 18s.

---

### parser_model.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates parser model. Ran successfully and produced expected output.
**Result:** Completed successfully in 46s.

---

### response_as_variable.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates response as variable. Ran successfully and produced expected output.
**Result:** Completed successfully in 12s.

---

### save_to_file.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates save to file. Ran successfully and produced expected output.
**Result:** Completed successfully in 10s.

---

### streaming.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates streaming. Ran successfully and produced expected output.
**Result:** Completed successfully in 9s.

---
