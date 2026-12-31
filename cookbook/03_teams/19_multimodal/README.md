# Multimodal teams

Run the scripts from the repository root. Use only files you can share with the providers below. Requests can incur charges. A missing or empty input file stops the script before it sends a request.

## Compare reports without sending the files

Install `agno openai` and set `OPENAI_API_KEY`.

```bash
python cookbook/03_teams/19_multimodal/media_input_for_tool.py
```

The team and the analyst both set `send_media_to_model=False`. The local tool reads the JSON files and returns monthly totals to the model. January totals $275 and February totals $330. Check that the analyst reports a $55 increase, then change a sale and try again.

## Turn a picture into a story

With the same OpenAI setup, the image scripts send the [sample receipt](../../11_knowledge/assets/restaurant_invoice.jpeg) to OpenAI. Pass the path to a JPEG or PNG as the first argument to try a picture you can share.

```bash
python cookbook/03_teams/19_multimodal/image_to_text.py
python cookbook/03_teams/19_multimodal/image_to_structured_output.py
```

The analyst finds clues and the writer uses them in a mystery. Compare the first story with the second script's structured movie pitch.

## Transcribe a recording

Install `agno google-genai` and set `GOOGLE_API_KEY`. The first script uses the [sample MP3](../../11_knowledge/assets/agno_description.mp3) and the second uses the [sample WAV](../../11_knowledge/assets/agno_description.wav). To try a different recording, pass a path in the same format. The team can send the recording to Google multiple times.

```bash
python cookbook/03_teams/19_multimodal/audio_to_text.py
python cookbook/03_teams/19_multimodal/audio_sentiment_analysis.py
```

Check the summary against the transcript. For the WAV example, compare the follow-up quotes with the recording. The team keeps the conversation in memory for this run.

## Create or transform an image

- [Create a picture book illustration with a team](generate_image_with_team.py)

  Install `agno openai`. Set `OPENAI_API_KEY` and use an account with image generation access. From the repository root, run `python cookbook/03_teams/19_multimodal/generate_image_with_team.py`.

  The team asks the Designer for a watercolor brief and passes it to the Illustrator. Look for the brief and a new PNG path in your temporary directory. Try changing the setting from a bookshop to a train station. Remove the image when you finish.
- [Plan a style and restyle an image](image_to_image_transformation.py)

  Install `agno openai fal-client` and set `OPENAI_API_KEY` and `FAL_KEY`. Run `python cookbook/03_teams/19_multimodal/image_to_image_transformation.py` from the repository root. Check the style advice against the result URL. OpenAI receives the prompt and URL, and Fal fetches the image. Use a public image you can share if the sample expires.

## Video captions

The Transcriber prepares timed subtitles and the Renderer embeds them. The team passes the subtitle file between members locally.

Use MoviePy 2 and FFmpeg with H.264 and AAC support. Set `OPENAI_API_KEY` and check [model availability](https://developers.openai.com/api/docs/deprecations) for `whisper-1`. OpenAI receives the extracted audio. Run [video_caption_generation.py](video_caption_generation.py) from the repository root.

```bash
uv pip install agno "moviepy>=2.2,<3" openai
python cookbook/03_teams/19_multimodal/video_caption_generation.py
```

The script uses a [sample video](../../11_knowledge/assets/agno_description.mp4). To try your own short MP4 with speech, append its path to the command. Check the timing in the new MP4 at the printed path. Set `CAPTION_FONT_PATH` to a local font file if you need more characters. Remove the output when finished.
