# Test Log -- 11_multimodal

## 28 December 2026 · Check files before upload

**PASS** All nine scripts that accept a local path rejected missing and empty files before creating an agent. In both interpreters, fixtures covered receipt detail settings, follow-up questions, local attachment counts, the $275 CSV result, typed output, a headline lookup and speech tool arguments. The audio fixtures exercised successful streams, empty and corrupt responses and provider failures. Gemini requests were inspected at the agent boundary. Fal was checked without a key. Video checks stopped at file validation. No live generation, transcription, rendering or uploads.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### image_to_image.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/11_multimodal/image_to_image.py` from the repository root.

**Result:** An import without the optional Fal client succeeded. Running without FAL_KEY stopped before the client import. No image request was made.

---

## 2026-12-25 · Image and speech inputs

Both the development and demo interpreters imported these scripts without credentials, output or working-directory changes. Runs used temporary state and intercepted HTTP requests with synthetic replies. No requests reached OpenAI or Hacker News. No media was generated, edited or played. Live availability, model decisions, reading accuracy and transcription quality remain unverified.

| Script | Status | Observed result |
| --- | --- | --- |
| [image_from_tool.py](image_from_tool.py) | PASS (offline) | The receipt appeared as JPEG input after the tool call. With `--follow-up` the next request referenced the prior response. Skipping the tool raised an error. |
| [image_and_news.py](image_and_news.py) | PASS (offline) | The stream included the receipt and a request for three stories. The agent sent the three returned titles in its next request. A failed news lookup, missing tool call and rejected model request each raised an error. |
| [images_for_tool.py](images_for_tool.py) | PASS (offline) | The local tool reported one and then two attachments with the expected formats and byte counts. The model requests contained no images or file arguments. |
| [image_detail.py](image_detail.py) | PASS (offline) | The request carried the JPEG at high and low detail and an explicit PNG at high detail. Missing, empty and unsupported files failed before any request. |
| [transcribe_with_tool.py](transcribe_with_tool.py) | PASS (offline) | The tool exposed no path argument. The simulated transcription endpoint received the chosen WAV or MP3, `whisper-1` and a text response format. Invalid paths, a skipped tool and a rejected transcription failed visibly. |

## 2026-12-24 · Offline verification

Imported each script without credentials or working-directory changes. The development interpreter ran the examples with network access blocked and scripted responses. The scripts ran with their repository samples and again with explicit file paths. Each rejected a missing input before sending a request. No audio was generated, downloaded or played. Live transcripts, speech quality and sentiment assessments remain unverified.

| Script | Status | Observed result |
| --- | --- | --- |
| [audio_input_output.py](audio_input_output.py) | PASS (offline) | Checked the WAV input bytes, Sage voice and output format in the serialized Chat Completions request. The simulated response used inert placeholder bytes. The saved bytes matched and the two output paths differed. |
| [audio_sentiment_analysis.py](audio_sentiment_analysis.py) | PASS (offline) | Checked that Gemini received a WAV part in its serialized request and that the next turn contained the prior answer from the in-memory database. |
| [audio_to_text.py](audio_to_text.py) | PASS (offline) | Checked that the Gemini request contained the supplied MP3 bytes labeled as `audio/mpeg`. |

## Earlier results

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### audio_input_output.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates audio input output. Ran successfully and produced expected output.
**Result:** Completed successfully in 7s.

---

### audio_sentiment_analysis.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates audio sentiment analysis. Ran successfully and produced expected output.
**Result:** Completed successfully in 20s.

---

### audio_streaming.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates audio streaming. Ran successfully and produced expected output.
**Result:** Completed successfully in 6s.

---

### audio_to_text.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates audio to text. Ran successfully and produced expected output.
**Result:** Completed successfully in 9s.

---

### image_to_audio.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates image to audio. Ran successfully and produced expected output.
**Result:** Completed successfully in 17s.

---

### image_to_image.py

**Status:** FAIL
**Tier:** untagged
**Description:** Demonstrates image to image. Failed due to missing dependency: ModuleNotFoundError: No module named 'fal_client'
**Result:** Missing dependency - should be reclassified as SKIP or dependency added to demo env.

---

### image_to_structured_output.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates image to structured output. Ran successfully and produced expected output.
**Result:** Completed successfully in 1s.

---

### image_to_text.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates image to text. Ran successfully and produced expected output.
**Result:** Completed successfully in 3s.

---

### media_input_for_tool.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates media input for tool. Ran successfully and produced expected output.
**Result:** Completed successfully in 10s.

---

### video_caption.py

**Status:** FAIL
**Tier:** untagged
**Description:** Demonstrates video caption. Failed due to missing dependency: ModuleNotFoundError: No module named 'moviepy'
**Result:** Missing dependency - should be reclassified as SKIP or dependency added to demo env.

---

### image_to_image.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran twice in both environments with simulated OpenAI and Fal replies.

**Result:** The agent offered only image_to_image and passed the source URL and prompt to the Flux endpoint once. A missing key or missing image URL stopped the script. No external calls or images generated.

## Local inputs, 2026-12-24

Each example ran twice in development and demo with scripted provider responses. Imports made no requests. The image checks used JPEG and PNG inputs. Each file path argument was also tested with a missing file. No live calls or media generation.

| Script | Status | Result |
| --- | --- | --- |
| [image_to_text.py](image_to_text.py) | PASS offline | The serialized request included the selected picture. The script printed the story. |
| [image_to_audio.py](image_to_audio.py) | PASS offline | Narration received the exact story and wrote placeholder bytes to two different WAV paths. Provider failure, a blank story and missing audio each stopped the chain. |
| [image_to_structured_output.py](image_to_structured_output.py) | PASS offline | The request included the MovieScript schema. The printed JSON matched the typed result. |
| [media_input_for_tool.py](media_input_for_tool.py) | PASS offline | The model saw the tool's $275 total and received no CSV attachment or customer rows. |

### audio_input_output.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran twice in each environment using a simulated Chat Completions endpoint and placeholder bytes.

**Result:** The model received the supplied WAV bytes. Each normal reply wrote a separate file. An empty response, malformed Base64 and HTTP 400 all stopped without leaving a new WAV file. No real speech or network calls.

### audio_streaming.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran twice in each environment using a simulated Chat Completions endpoint and placeholder bytes.

**Result:** Two PCM chunks arrived with separate transcript events. Verified the order, mono channel, 16-bit samples and 24 kHz rate in the WAV file. An empty response, malformed Base64 and HTTP 400 all stopped without leaving a new WAV file. No real speech or network calls.

### video_caption.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/02_agents/11_multimodal/video_caption.py` twice in each environment with MoviePy 2.2.1 from the local cache and FFmpeg. Compared the supplied MP4 and a copy with spaces in the filename with each output.

**Result:** Imports made no calls. Each run preserved the input, saved a distinct file with audio, and changed the bottom of the frame during the cue. Simulated OpenAI responses and SRT transcription with real local audio extraction. Missing files, silent inputs, transcription errors and untimed text produced no output. No live OpenAI requests.

---

## OpenAI audio adapter checks, 2026-12-25

Both interpreters used inert input and intercepted SDK requests. The same input passed through Responses logged an unsupported-audio warning and omitted the recording. Chat Completions preserved the audio fields. No live calls, audio processing or playback.

| Command | Status | Result |
| --- | --- | --- |
| `python cookbook/02_agents/11_multimodal/audio_input_output.py test.wav` | PASS offline | Two runs sent WAV input and requested Sage WAV output. Speech arrived in `response_audio`. Missing input, provider failure and missing or malformed reply bytes stopped the run. |
| `python cookbook/02_agents/11_multimodal/audio_streaming.py` | PASS offline | Two runs requested Alloy PCM16, printed the transcript and passed chunks in order to a simulated WAV writer. The failure cases produced no final file. |
