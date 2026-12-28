# Speech

Preview a voice request, generate a recording or transcribe audio. Run the examples from the repository root.

## Preview an action

Run locally with `agno` installed. The default command previews the action even if your keys are already set. Each optional flag can incur provider charges. Check the destination before opting in. If delivery is uncertain, check the provider’s dashboard before trying again.

```bash
python cookbook/91_tools/speech/gandr_tools.py
```

### [Gandr](gandr_tools.py)

Check the output path in the preview. Install `openai`, set `OPENAI_API_KEY` and get `GANDR_API_KEY` from [Gandr](https://gandr.ai). Append `--generate` to request a spoken greeting and save it to `tmp/greeting.mp3`. The script refuses to overwrite an existing file. To try another greeting, change both the text and the output path first.

## Check access before using a tool

Permission checks run locally without credentials. Cartesia makes paid requests.

### [Inspect legacy DesiVocal tools](desi_vocal_tools.py)

The public service is retired. A placeholder key is sufficient to list the functions exposed by each local configuration. Disabling voice discovery leaves only `text_to_speech`. The script prints the configured voice ID and makes no speech request.

```bash
uv pip install agno requests
python cookbook/91_tools/speech/desi_vocal_tools.py
```

### [Save a greeting with an existing Cartesia voice](cartesia_tools.py)

Set `CARTESIA_API_KEY`, `CARTESIA_VOICE_ID` and `OPENAI_API_KEY`. Choose an existing voice you have permission to use. The model supplies only the greeting text. Run with `--french` to request a translation. The script prints the new MP3 path. Remove the temporary file when finished. Both OpenAI and Cartesia requests can incur charges.

```bash
uv pip install agno openai cartesia
python cookbook/91_tools/speech/cartesia_tools.py
```

## Choose a media task

Install `agno openai` and the extra packages below. Set `OPENAI_API_KEY` and the provider key privately. Each command uses paid services. Run one from the repository root. The generation examples request one tool call. Check with the provider before retrying a timed-out job.

- [MLX Whisper](mlx_transcribe_tools.py) needs `mlx-whisper`. Use an Apple silicon Mac with `ffmpeg` and replace the path with an MP3, WAV or M4A you can share as text. MLX may download weights on first use. The transcript goes to OpenAI for a summary by topic. Run `python cookbook/91_tools/speech/mlx_transcribe_tools.py ./talk.wav`.

## Run one media tool

Set `OPENAI_API_KEY` for the agent. These examples also need an account with the media provider. Both services can incur charges. Run one example from the repository root.

- [ElevenLabs speech](elevenlabs_tools.py) uses `ELEVEN_LABS_API_KEY`. Install `agno openai elevenlabs`, then run `python cookbook/91_tools/speech/elevenlabs_tools.py`. The script prints the path of a fresh MP3 in your temporary directory. Delete the file when finished.

## Smallest speech

Choose a [Smallest voice for a greeting](smallest_tools.py).

Install `agno openai`. Set `SMALLEST_API_KEY`. Set `OPENAI_API_KEY` only for the optional greeting. Requests can incur charges.

```bash
.venvs/demo/bin/python cookbook/91_tools/speech/smallest_tools.py
```

Without arguments the script prints the voice catalog. Append `--voice` followed by a Pro voice ID from the catalog to have an agent request a museum greeting. Check the printed WAV path. The file stays in your temporary directory until removed.

## Workspace speech

[sixtydb_tools.py](sixtydb_tools.py) uses 60db workspace voices. Install `agno openai` and set `SIXTYDB_API_KEY` and `OPENAI_API_KEY`. Model and speech requests can incur charges. `SIXTYDB_VOICE_ID` is optional: without it,
the example calls `get_voices()` and selects the first voice in the quality
catalog. Set the voice ID explicitly to use another voice, including one from
`get_voices(model="fast")`. Voice IDs are specific to your workspace.

Run `python cookbook/91_tools/speech/sixtydb_tools.py` from the repository root. The
example writes WAV audio to `tmp/greeting.wav`, prints the output path, and
reports when no audio is returned. Discovery and synthesis failures log
diagnostics without API keys or response bodies.

The toolkit requests mono LINEAR16 at 24 kHz and reads `audio_base64` from a
JSON object, either at the top level or under `backendResponse`. It decodes
the base64 once and removes a WAV header when present before producing an
Agno WAV audio artifact. Incompatible audio formats fail explicitly.
