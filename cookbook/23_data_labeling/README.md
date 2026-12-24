# Data labeling

Explore 75 scripts in 27 topic folders, from assigning labels to curating training data. The [Image Search app](image_search/) combines image descriptions and vector search in a browser.

## Start locally

These examples use Python's standard library and sample data. Run them from the repository root without credentials.

```bash
python cookbook/23_data_labeling/_22_dataset_curation/dedup.py
python cookbook/23_data_labeling/_22_dataset_curation/decontamination.py
```

The first groups three duplicates into two clusters. The second flags one training row that repeats text from the sample benchmark.

[Compare sentiment votes](_19_inter_annotator_agreement/) for another offline example.

## Label your first review

Set `OPENAI_API_KEY` in your shell. This example sends three reviews to OpenAI and can incur charges. Look for a label next to each of three short reviews.

```bash
uv venv .venvs/labeling --python 3.12
source .venvs/labeling/bin/activate
uv pip install -e libs/agno openai
python cookbook/23_data_labeling/_01_text_classification/basic.py
```

Provider requirements vary. Several media examples need `google-genai` and `GOOGLE_API_KEY`. Image, audio, video and document scripts use remote samples. Review the inputs before running a script. The jury, generation and scale examples can make many requests.

The numbered folders include their own setup instructions and test records. Dataset writers use `data/generated/` beside the script. Save any output you want to keep elsewhere before rerunning a generator. The [resumable example](_26_scale_out/resumable.py) keeps its checkpoint between runs.

## Workflows

### Text
- [`_01_text_classification/`](_01_text_classification/): assign one of N labels (sentiment, intent, topic).
- [`_02_text_multilabel_classification/`](_02_text_multilabel_classification/): assign any subset of N tags, optionally hierarchical.
- [`_03_text_extraction/`](_03_text_extraction/): text into a typed Pydantic object (entities, fields, nested structures).
- [`_04_text_span_labeling/`](_04_text_span_labeling/): mark character or token spans (NER, PII detection, claim and evidence highlighting).
- [`_05_text_pairwise_preference/`](_05_text_pairwise_preference/): rank A vs B against a rubric (RLHF data shape).

### Image
- [`_06_image_classification/`](_06_image_classification/): single or multi-label per image.
- [`_07_image_extraction/`](_07_image_extraction/): image into a typed object (attributes, OCR fields, captions).
- [`_08_image_bounding_boxes/`](_08_image_bounding_boxes/): region detection with `(x, y, w, h)` per object.
- [`_09_image_extraction_to_vectordb/`](_09_image_extraction_to_vectordb/): extract, embed, and store for similarity search.

### Audio
- [`_10_audio_classification/`](_10_audio_classification/): clip-level labels (language, speaker, emotion, genre).
- [`_11_audio_transcription/`](_11_audio_transcription/): speech-to-text with optional diarization and timestamps.
- [`_12_audio_extraction/`](_12_audio_extraction/): call or meeting recording into a typed object (action items, attendees, decisions).

### Video
- [`_13_video_classification/`](_13_video_classification/): clip-level labels.
- [`_14_video_extraction/`](_14_video_extraction/): events, scene descriptions, action timestamps.

### Document
- [`_15_document_classification/`](_15_document_classification/): invoice, receipt, contract, spec sheet.
- [`_16_document_extraction/`](_16_document_extraction/): multipage PDF into a typed object, with line items where relevant.

### Composed patterns
These layer on top of any modality.
- [`_17_llm_as_judge/`](_17_llm_as_judge/): score outputs against a rubric. The same machinery as labeling, repurposed for evals.
- [`_18_quality_review/`](_18_quality_review/): labeler, reviewer, adjudicator pipeline applied on top of an extraction primitive.
- [`_19_inter_annotator_agreement/`](_19_inter_annotator_agreement/): raw agreement, Fleiss' kappa, Krippendorff's alpha, and pairwise Cohen's kappa over agent labelers and jury votes, with low-agreement items routed to review.

### Synthetic data generation
These emit training data (JSONL with per-row provenance; filtered files print kept/dropped counts) rather than labels.
- [`_20_instruction_generation/`](_20_instruction_generation/): self-instruct from seeds, typed Evol-Instruct operators, and a topic-tree pipeline emitting SFT chat rows.
- [`_21_rejection_sampling/`](_21_rejection_sampling/): sample K solutions and keep what a programmatic verifier or judge accepts - verified reasoning traces, best-of-n for non-verifiable prompts, and RL prompt selection by pass rate.
- [`_22_dataset_curation/`](_22_dataset_curation/): the filters - judge quality-gate over JSONL, pure-stdlib MinHash near-dedup, and 13-gram benchmark decontamination.
- [`_23_critique_and_revision/`](_23_critique_and_revision/): constitutional-AI-style draft, critique against a written principle, revise - SFT rows with critique provenance, plus (chosen, rejected) pairs in the exact shape the `_05` jury consumes.
- [`_24_persona_driven_generation/`](_24_persona_driven_generation/): typed personas condition prompt and gold-answer problem generation, with a measured (not asserted) diversity report.
- [`_25_tool_call_trajectories/`](_25_tool_call_trajectories/): function-calling SFT data validated against real agno tool schemas, multi-turn user-sim vs tool-executing assistant rollouts, and a judge filter keeping successful trajectories.

### Scale and safety
- [`_26_scale_out/`](_26_scale_out/): the N=100k mechanics every other folder inherits - async fan-out with bounded concurrency and measured speedup, checkpointed resume by row id, and token/cost accounting with batch-tier projections.
- [`_27_safety_labeling/`](_27_safety_labeling/): policy-taxonomy classification with escalation, over-refusal preference pairs in the `_05` jury shape, and a persona-generated boundary-probe eval set with a content screen.

## Extra dependencies

| Example | Setup |
| --- | --- |
| Media examples | Install `requests` and `httpx` for audio and video downloads. |
| Image extraction to a vector database | Install `lancedb` for the temporary local index. |
| Quality review | Install `anthropic` and `sqlalchemy`. Set `ANTHROPIC_API_KEY` alongside the Google key. |
| Preference juries | Set `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` alongside the Google key. The five-model jury adds `GROQ_API_KEY` and `MISTRAL_API_KEY`. See the [jury setup](_05_text_pairwise_preference/README.md). |
| Tool call trajectories | Install `ddgs` to inspect the search tool schemas. |
| Image Search app | Follow the [app setup](image_search/README.md) for PostgreSQL with pgvector. |
