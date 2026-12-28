# Data labeling

How do you decide which labels to trust? Start with three product reviews. Try a rule for sending uncertain predictions to a person, then use an agent to generate labels of your own.

## Review saved labels

Run this from the repository root with Python 3.10 or later. No credentials or packages are needed.

```bash
python cookbook/23_data_labeling/00_quickstart/review_labels.py
```

One label is accepted and two need review. [Change the rule](00_quickstart/) to see how it affects the queue.

You can also [compare three sets of votes](19_inter_annotator_agreement/) or [find duplicate training rows](22_dataset_curation/dedup.py) offline.

## Generate labels

Set `OPENAI_API_KEY` in your shell. Each script sends three reviews to OpenAI and can incur charges.

```bash
uv venv .venvs/labeling --python 3.12
source .venvs/labeling/bin/activate
uv pip install -e libs/agno openai
python cookbook/23_data_labeling/01_text_classification/review_sentiment.py
python cookbook/23_data_labeling/01_text_classification/with_confidence.py
```

The first script prints one sentiment per review. The second asks for confidence on the three reviews from the quickstart. Compare the fresh predictions with the saved ones. Would you accept the label on the sarcastic review?

Provider requirements vary. Several media examples need `google-genai` and `GOOGLE_API_KEY`. Image, audio, video and document scripts use remote samples. Review the inputs before running a script. The jury, generation and scale examples can make many requests.

The numbered folders include their own setup instructions and test records. Dataset writers use `data/generated/` beside the script. Save any output you want to keep elsewhere before rerunning a generator. The [resumable example](26_scale_out/resumable.py) keeps its checkpoint between runs.

## Choose a task

| Section | What to try |
| --- | --- |
| [00 · Quickstart](00_quickstart/) | Decide when a reviewer should check a prediction. |
| [01 · Text classification](01_text_classification/) | Label a review and ask for confidence or a short explanation. |
| [02 · Multiple labels](02_text_multilabel_classification/) | Tag every aspect of a restaurant review. |
| [03 · Text extraction](03_text_extraction/) | Pull contact details from email signatures. |
| [04 · Span labeling](04_text_span_labeling/) | Locate names and redact sensitive text in a fictional message. |
| [05 · Pairwise preference](05_text_pairwise_preference/) | Rank two answers, swap their order and compare the jury’s votes. |
| [06 · Image classification](06_image_classification/) | Pick a scene label or return multiple tags. |
| [07 · Image extraction](07_image_extraction/) | Describe a scene and read text from a sign. |
| [08 · Bounding boxes](08_image_bounding_boxes/) | Locate objects and check whether each box fits the image. |
| [09 · Vector search](09_image_extraction_to_vectordb/) | Search three image descriptions in a temporary LanceDB index. |
| [10 · Audio classification](10_audio_classification/) | Identify the language spoken in a clip. |
| [11 · Transcription](11_audio_transcription/) | Compare a transcript with timed segments and speaker turns. |
| [12 · Audio extraction](12_audio_extraction/) | Turn a conversation into a summary or meeting notes. |
| [13 · Video classification](13_video_classification/) | Classify a short scene and ask for confidence. |
| [14 · Video extraction](14_video_extraction/) | Compare a summary with the timing of individual actions. |
| [15 · Document classification](15_document_classification/) | Identify the type of a PDF before extracting fields. |
| [16 · Document extraction](16_document_extraction/) | Extract a recipe book’s metadata and list its recipes. |
| [17 · LLM as judge](17_llm_as_judge/) | Score answers against a rubric. |
| [18 · Quality review](18_quality_review/) | Reconcile two independently extracted contacts. |
| [19 · Annotator agreement](19_inter_annotator_agreement/) | Compare saved votes and find reviews that need another opinion. |
| [20 · Instruction generation](20_instruction_generation/) | Generate training prompts from a small set of examples. |
| [21 · Rejection sampling](21_rejection_sampling/) | Keep solutions that pass a verifier and score intermediate steps. |
| [22 · Dataset curation](22_dataset_curation/) | Find duplicates, check benchmark overlap and filter low-quality rows. |
| [23 · Critique and revision](23_critique_and_revision/) | Turn a draft and its revision into a preference pair. |
| [24 · Personas](24_persona_driven_generation/) | Generate questions from different perspectives and measure diversity. |
| [25 · Tool calls](25_tool_call_trajectories/) | Validate generated arguments against tool schemas and review a multi-turn run. |
| [26 · Batch labeling](26_scale_out/) | Resume an interrupted batch and estimate cost using recorded token counts. |
| [27 · Safety labeling](27_safety_labeling/) | Classify sample prompts and flag uncertain cases for review. |
| [28 · Image search](28_image_search/) | Index a gallery and search the descriptions in a browser. |

## Extra dependencies

| Example | Setup |
| --- | --- |
| Media examples | Install `requests` and `httpx` for audio and video downloads. |
| Image extraction to a vector database | Install `lancedb` for the temporary local index. |
| Quality review | Install `anthropic` and `sqlalchemy`. Set `ANTHROPIC_API_KEY` alongside the Google key. |
| Preference juries | Set `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` alongside the Google key. The five-model jury adds `GROQ_API_KEY` and `MISTRAL_API_KEY`. See the [jury setup](05_text_pairwise_preference/README.md). |
| Tool call trajectories | Install `ddgs` to inspect the search tool schemas. |
| Image Search app | Follow the [app setup](28_image_search/README.md) for PostgreSQL with pgvector. |
