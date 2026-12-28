# OpenAI audio test log

## 2026-12-28 · Recorded speech and spoken replies

**PASS** — The five recording and reply examples used synthetic audio data through Chat Completions. Checked the MP3 and WAV input paths, streamed output and multi-turn responses. [text_to_speech_agent.py](text_to_speech_agent.py) used a simulated Gemini tool request and placeholder MP3 bytes. No audio was generated or played. Used intercepted requests in development and demo. No live service calls.

## Audio adapter checks, 2026-12-25

The development and demo environments exercised the SDK with temporary placeholder data and intercepted requests. Chat Completions preserved audio inputs and output settings. A comparison request through Responses omitted audio input after a warning. There were no live provider requests, audio processing or playback.

| Command | Status | Result |
| --- | --- | --- |
| `python cookbook/90_models/openai/audio/audio_input_agent.py test.wav` | PASS offline | WAV bytes reached the request and the written summary streamed. Missing input and HTTP errors stopped the script. |
| `python cookbook/90_models/openai/audio/audio_input_local_file_upload.py test.mp3` | PASS offline | MP3 data from the selected path reached a text-only request. Missing and empty files stopped before submission. |
| `python cookbook/90_models/openai/audio/audio_input_and_output_multi_turn.py test.wav` | PASS offline | Follow-ups carried prior audio IDs. Three spoken replies went to separate paths. Failure on turn two left only turn one's result. |
| `python cookbook/90_models/openai/audio/audio_output_agent.py` | PASS offline | Story and sequel reused the first audio ID. Missing or malformed output stopped the run. |
| `python cookbook/90_models/openai/audio/audio_output_stream.py` | PASS offline | The transcript streamed and ordered bytes reached the simulated PCM wrapper once. Empty or malformed audio and HTTP errors produced no final file. |
