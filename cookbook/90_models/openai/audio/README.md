# OpenAI audio

Choose a short recording you have permission to share. Set `OPENAI_API_KEY` and run these examples from the repository root. The audio examples use Chat Completions because the Responses adapter cannot accept audio input. The final example uses the OpenAI speech tool with Gemini. Model and speech requests can incur charges.

```bash
uv pip install agno openai
python cookbook/90_models/openai/audio/audio_input_local_file_upload.py recording.mp3
```

Replace `recording.mp3` with a nonempty local MP3 file. Look for a one-sentence summary.

## Ask about a recording

Use a short WAV recording of speech. These examples use `gpt-audio` through Chat Completions. The first streams a written summary. The second uses three turns of conversation and saves each spoken reply to a separate WAV file in the system temporary directory. It prints each path and leaves playback to you.

```shell
python cookbook/90_models/openai/audio/audio_input_agent.py recording.wav
python cookbook/90_models/openai/audio/audio_input_and_output_multi_turn.py recording.wav
```

## Inspect spoken replies

Both scripts use `gpt-audio` through Chat Completions and can incur charges.
They print new WAV paths in the system temporary directory. The first script
saves a story and its sequel separately. The second prints the transcript
as it arrives, then shows the run metrics and saves the completed reply.

```shell
python cookbook/90_models/openai/audio/audio_output_agent.py
python cookbook/90_models/openai/audio/audio_output_stream.py
```

## Save a spoken announcement

Set `GOOGLE_API_KEY` and `OPENAI_API_KEY`. This example uses Gemini to call the OpenAI speech tool. Both services can incur charges. It writes an MP3 file in the system temporary directory and prints its path. Change the announcement and compare the two files.

```shell
uv pip install google-genai openai
python cookbook/90_models/openai/audio/text_to_speech_agent.py
```
