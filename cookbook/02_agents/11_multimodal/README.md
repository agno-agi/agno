# Multimodal agents

Run the examples from the repository root in an activated environment. Use only files you can share with the named providers. Model calls, transcription and media generation can incur charges. The examples use [sample files](../../11_knowledge/assets/) from this repository unless you choose a different file.

## Keep attachments local

Set `OPENAI_API_KEY` and try the two tools that handle files locally.

```bash
uv pip install -e libs/agno openai
python cookbook/02_agents/11_multimodal/media_input_for_tool.py
python cookbook/02_agents/11_multimodal/images_for_tool.py
```

- [Sum the sales CSV](media_input_for_tool.py). The tool reads the rows locally. OpenAI receives the question and the $275 total. Change a row and compare the result.
- [List image attachments](images_for_tool.py). The tool counts one JPEG on the first turn and both the JPEG and a PNG on the second. Look for the formats and sizes.

Both agents set `send_media_to_model=False`. The tools can still share information from the files through their return values.

## Read a receipt with OpenAI

These examples send the [receipt](../../11_knowledge/assets/restaurant_invoice.jpeg) to OpenAI. Keep `OPENAI_API_KEY` set.

```bash
python cookbook/02_agents/11_multimodal/image_detail.py
python cookbook/02_agents/11_multimodal/image_detail.py --detail low
python cookbook/02_agents/11_multimodal/image_from_tool.py --follow-up
python cookbook/02_agents/11_multimodal/image_and_news.py
```

- [Compare detail settings](image_detail.py). Check which prices are legible. Pass a JPEG or PNG path to use another image.
- [Return a receipt from a tool](image_from_tool.py). Omit `--follow-up` to stop after the first answer. The follow-up uses the same session.
- [Combine an image with news](image_and_news.py). Look for a separate summary of headlines from the public Hacker News API.

## Tell a story about a picture

Use the same OpenAI setup. Pass a JPEG or PNG path as the first argument to replace the sample receipt.

```bash
python cookbook/02_agents/11_multimodal/image_to_text.py
python cookbook/02_agents/11_multimodal/image_to_structured_output.py
python cookbook/02_agents/11_multimodal/image_to_audio.py
```

Compare a [three-sentence mystery](image_to_text.py) with a [typed movie pitch](image_to_structured_output.py) printed as JSON. [Narrate the story](image_to_audio.py) also sends the text to OpenAI for speech synthesis. The script prints the path of a new WAV file in your temporary directory.

## Transcribe speech with Gemini

Set `GOOGLE_API_KEY`. These scripts upload a speech sample to Gemini. Supply your own short recording as the first argument to try another voice.

```bash
uv pip install google-genai
python cookbook/02_agents/11_multimodal/audio_to_text.py
python cookbook/02_agents/11_multimodal/audio_sentiment_analysis.py
```

[Transcribe the MP3](audio_to_text.py) and look for speaker labels. [Ask about the WAV](audio_sentiment_analysis.py) to compare a description of the tone with supporting quotes from a second turn.

## Use OpenAI for speech

Set `OPENAI_API_KEY`. Check the provider’s [model lifecycle](https://developers.openai.com/api/docs/deprecations) for `gpt-audio` and `whisper-1`.

```bash
python cookbook/02_agents/11_multimodal/transcribe_with_tool.py
python cookbook/02_agents/11_multimodal/audio_input_output.py
python cookbook/02_agents/11_multimodal/audio_streaming.py
```

- [Request a transcript](transcribe_with_tool.py). The model can ask for transcription. Only the person running the script selects a WAV or MP3 path. The tool sends the recording to OpenAI.
- [Save a spoken summary](audio_input_output.py). Pass a short WAV or use the bundled recording. Each reply goes to a separate `reply-*.wav` in the working directory.
- [Stream a story](audio_streaming.py). Follow the transcript as the script writes PCM chunks to a temporary file. Look for the completed WAV path at the end.

The two spoken replies use Chat Completions for audio output. Remove generated files when you finish.

## Restyle an image

Install `fal-client` alongside the OpenAI dependencies and set `OPENAI_API_KEY` and `FAL_KEY`. Run [image_to_image.py](image_to_image.py) with `python cookbook/02_agents/11_multimodal/image_to_image.py`. The agent offers only the image-to-image tool. Open the printed URL to check the watercolor effect. Replace the sample URL with a public image you have permission to share if the link expires. OpenAI receives the prompt and URL, and Fal fetches the image. Both services can incur charges.

## Caption a video

The agent calls one tool that extracts speech, requests timed subtitles and renders a copy.

Use MoviePy 2 and FFmpeg with H.264 and AAC support. Set `OPENAI_API_KEY` and check [model availability](https://developers.openai.com/api/docs/deprecations) for `whisper-1`. OpenAI receives the extracted audio. Only use recordings you can share. The transcription and model calls can incur charges. Run [video_caption.py](video_caption.py) from the repository root.

```bash
uv pip install "moviepy>=2.2,<3" openai
python cookbook/02_agents/11_multimodal/video_caption.py
```

The script uses a [sample video](../../11_knowledge/assets/agno_description.mp4). To try your own short MP4 with speech, append its path to the command. Check the timing in the new MP4 at the printed path. Set `CAPTION_FONT_PATH` to a local font file if you need more characters. Remove the output when finished.
