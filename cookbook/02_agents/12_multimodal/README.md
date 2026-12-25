# Multimodal agents

## Try a speech recording

Run from the repository root after `./scripts/demo_setup.sh`. The three scripts below use a [WAV](../../11_knowledge/testing_resources/agno_description.wav) or [MP3](../../11_knowledge/testing_resources/agno_description.mp3) already in the repository. Each sends the recording to a paid model. To try your own short recording, pass its path as the first argument. Use only files you can share with the provider.

Set `GOOGLE_API_KEY` for Gemini. The first script prints a transcript. The second asks about tone, then requests supporting quotes using in-memory history. Try a two-speaker recording and compare the labels and quotes.

```bash
uv pip install --python .venvs/demo/bin/python google-genai
.venvs/demo/bin/python cookbook/02_agents/12_multimodal/audio_to_text.py
.venvs/demo/bin/python cookbook/02_agents/12_multimodal/audio_sentiment_analysis.py
```

Set `OPENAI_API_KEY` for the spoken reply. This example uses Chat Completions because the Responses adapter does not handle audio input and output. Check the provider's [model lifecycle](https://developers.openai.com/api/docs/deprecations) before using `gpt-audio`. Each successful run saves a separate `reply-*.wav` in the working directory and prints its path.

```bash
uv pip install --python .venvs/demo/bin/python openai
.venvs/demo/bin/python cookbook/02_agents/12_multimodal/audio_input_output.py
```

With the same OpenAI setup, run `python cookbook/02_agents/12_multimodal/audio_streaming.py` to follow a transcript as the agent receives audio. The script writes PCM chunks to a temporary buffer. When the stream finishes, it prints the path to a new WAV file in your temporary directory. Clean up the file after listening.

## Inspect a receipt

From the repository root, activate a virtual environment, install `agno openai` and set `OPENAI_API_KEY`. The examples use a [JPEG receipt](../../11_knowledge/testing_resources/restaurant_invoice.jpeg). Model requests can incur charges.

```bash
python cookbook/02_agents/12_multimodal/image_detail.py
python cookbook/02_agents/12_multimodal/image_detail.py --detail low
python cookbook/02_agents/12_multimodal/image_from_tool.py --follow-up
python cookbook/02_agents/12_multimodal/images_for_tool.py
python cookbook/02_agents/12_multimodal/image_and_news.py
```

- Compare the item prices at high and low detail. You can also pass a JPEG or PNG path to `image_detail.py`. Use only images you can share with OpenAI.
- `image_from_tool.py` lets the agent inspect a picture returned by a tool. Omit `--follow-up` to stop after the first answer. The follow-up reuses the session in memory.
- `images_for_tool.py` keeps the image bytes local. The tool counts the JPEG on the first turn and both the JPEG and a [PNG](../../11_knowledge/testing_resources/restaurant_invoice.png) on the second. OpenAI receives the text requests.
- `image_and_news.py` sends the receipt to OpenAI and retrieves stories from the public Hacker News API. Look for separate sections for the picture and the headlines.

## Transcribe a selected file

With the same OpenAI setup, run `python cookbook/02_agents/12_multimodal/transcribe_with_tool.py`. The model can request a transcript. Only the person running the script selects a file. The tool sends the bundled speech sample to OpenAI for transcription with `whisper-1`. This can incur a separate charge. To use your own short WAV or MP3, append the path and make sure you have permission to share it.

## Tell a story about a picture

Run the scripts from the repository root. Install `agno openai` and set `OPENAI_API_KEY`. The image scripts send the [sample receipt](../../11_knowledge/testing_resources/restaurant_invoice.jpeg) to OpenAI. Pass the path to a JPEG or PNG as the first argument to try a picture you can share. Requests can incur charges.

```bash
python cookbook/02_agents/12_multimodal/image_to_text.py
python cookbook/02_agents/12_multimodal/image_to_structured_output.py
python cookbook/02_agents/12_multimodal/image_to_audio.py
```

Compare the clues in the story with the picture. The second example prints a typed movie pitch as JSON. The third also sends the story for speech synthesis. Look for a new WAV path in your temporary directory and remove the file when done.

## Pass a file to a tool

With the same OpenAI setup, run `python cookbook/02_agents/12_multimodal/media_input_for_tool.py`. The Python tool reads the attached CSV locally and returns the $275 total to the model. Change a row and check the new total.

## Examples

| Script | Try it with |
| --- | --- |
| [audio_input_output.py](audio_input_output.py) | A WAV file for a spoken summary |
| [audio_sentiment_analysis.py](audio_sentiment_analysis.py) | A WAV file for two questions about tone |
| [audio_to_text.py](audio_to_text.py) | An MP3 for a transcript with speaker labels |
| [audio_streaming.py](audio_streaming.py) | Streaming audio |
| [image_and_news.py](image_and_news.py) | Stream an image description and current headlines |
| [image_detail.py](image_detail.py) | Compare high and low image detail |
| [image_from_tool.py](image_from_tool.py) | Ask about a tool's picture in one or two turns |
| [images_for_tool.py](images_for_tool.py) | Count local attachments across turns |
| [image_to_audio.py](image_to_audio.py) | An image for a spoken description |
| [image_to_image.py](image_to_image.py) | Image generation from an image |
| [image_to_structured_output.py](image_to_structured_output.py) | Structured fields from an image |
| [image_to_text.py](image_to_text.py) | A text description of an image |
| [media_input_for_tool.py](media_input_for_tool.py) | Media passed to a tool |
| [transcribe_with_tool.py](transcribe_with_tool.py) | Let an agent request a transcript of a selected recording |
| [video_caption.py](video_caption.py) | A video for captioning |

## Restyle an image

Install `agno openai fal-client` and set `OPENAI_API_KEY` and `FAL_KEY`. Run `python cookbook/02_agents/12_multimodal/image_to_image.py` from the repository root. The agent offers only the image-to-image tool. Open the printed URL to check the watercolor effect. Replace the sample URL with a public image you have permission to share if the link expires. OpenAI receives the prompt and URL, and Fal fetches the image. Both services can incur charges.

## Caption a video

The agent calls one tool that extracts speech, requests timed subtitles and renders a copy.

Use MoviePy 2 and FFmpeg with H.264 and AAC support. Set `OPENAI_API_KEY` and check [model availability](https://developers.openai.com/api/docs/deprecations) for `whisper-1`. OpenAI receives the extracted audio. Only use recordings you can share. The transcription and model calls can incur charges. Run [video_caption.py](video_caption.py) from the repository root.

```bash
uv pip install agno "moviepy>=2.2,<3" openai
python cookbook/02_agents/12_multimodal/video_caption.py
```

The script uses a [sample video](../../11_knowledge/testing_resources/agno_description.mp4). To try your own short MP4 with speech, append its path to the command. Check the timing in the new MP4 at the printed path. Set `CAPTION_FONT_PATH` to a local font file if you need more characters. Remove the output when finished.
