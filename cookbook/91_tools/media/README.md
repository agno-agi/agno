# Images and video

Caption a local clip or generate an image or video. Run the examples from the repository root.

## Embed timed subtitles

Use the two sample cues or pass `--srt captions.srt` to try your own timed subtitles. This example runs locally without a model.

Use MoviePy 2 and FFmpeg with H.264 and AAC support. Run [moviepy_video_tools.py](moviepy_video_tools.py) from the repository root.

```bash
uv pip install agno "moviepy>=2.2,<3"
python cookbook/91_tools/media/moviepy_video_tools.py
```

The script uses a [sample video](../../11_knowledge/assets/agno_description.mp4). To try your own short MP4, append its path to the command. Check the timing in the new MP4 at the printed path. Set `CAPTION_FONT_PATH` to a local font file if you need more characters. Remove the output when finished.

## Check access before using a tool

Permission checks run locally without credentials.

### [Inspect OpenCV camera permissions](opencv_tools.py)

The default lists only `capture_image`. Try `--allow video`, `--allow both` or `--allow none`. Add `--preview` and compare the tool names. Preview controls the display and does not grant or revoke access. No capture function runs.

```bash
uv pip install agno opencv-python
python cookbook/91_tools/media/opencv_tools.py
```

## Choose a media task

Install `agno openai` and the extra packages below. Set `OPENAI_API_KEY` and the provider key privately. Each command uses paid services. Run one from the repository root. The generation examples request one tool call. Check with the provider before retrying a timed-out job.

- [Luma](lumalabs_tools.py) needs `lumaai` and `LUMAAI_API_KEY`. Print the video URL. Add `--start` and optionally `--end` with public HTTPS image URLs you control to send those keyframes to Luma. Run `python cookbook/91_tools/media/lumalabs_tools.py`.
- [MiniMax](minimax_tools.py) needs `httpx` and `MINIMAX_API_KEY`. Look for the H3 video URL. Set `region` to match your account. Try asking for a vertical clip. Run `python cookbook/91_tools/media/minimax_tools.py`.
- [ModelsLab](models_lab_tools.py) needs `requests` and `MODELS_LAB_API_KEY`. Check the MP4 URL and any wait estimate. Try `png` for a Flux image or `wav` for a sound effect. A future link can point to a pending job. Run `python cookbook/91_tools/media/models_lab_tools.py mp4`.
- [Nano Banana](nano_banana_tools.py) needs `google-genai Pillow` and `GOOGLE_API_KEY`. Look for a new image path. Try `--ratio 2:3` or add `--reference ./scene.png` to share one local PNG with Google. Run `python cookbook/91_tools/media/nano_banana_tools.py`.
- [GPT Image](openai_image_tools.py) uses the OpenAI key alone. Check the saved path. Try `panorama` for high quality or `icons` for two images in one request. Run `python cookbook/91_tools/media/openai_image_tools.py cafe`.
- [Replicate](replicate_tools.py) needs `replicate` and `REPLICATE_API_TOKEN`. Check the image URL. Change `image` to `video` for MiniMax or `hunyuan` for the pinned HunyuanVideo version. The same token configures both toolkit and SDK. Run `python cookbook/91_tools/media/replicate_tools.py image`.
- [WaveSpeed](wavespeed_tools.py) needs `wavespeed` and `WAVESPEED_API_KEY`. Look for a Seedream image URL. Add `--video` to choose Seedance. Run `python cookbook/91_tools/media/wavespeed_tools.py`.

- [WaveSpeed](wavespeed_tools.py) needs `wavespeed` and `WAVESPEED_API_KEY`. Look for a Seedream image URL. Add `--video` to choose Seedance. Run `python cookbook/91_tools/media/wavespeed_tools.py`.

## Run one media tool

Set `OPENAI_API_KEY` for the agent. These examples also need an account with the media provider. Both services can incur charges. Run one example from the repository root.

- [Fal video](fal_tools.py) uses `FAL_KEY`. Install `agno openai fal-client`, then run `python cookbook/91_tools/media/fal_tools.py`. Check the printed video URL. The client reads `FAL_KEY` directly and the script supplies the same key to the toolkit.

## TwelveLabs

Run [twelvelabs_tools.py](twelvelabs_tools.py) from the repository root.
Install the `agno[twelvelabs]` extra and add `openai` for analysis.

Set `TWELVELABS_API_KEY` and choose one operation. Each command makes a paid
request. Only `--analyze` also needs `OPENAI_API_KEY`. Use a public HTTPS
video you have permission to share with the services involved.

```bash
.venvs/demo/bin/python cookbook/91_tools/media/twelvelabs_tools.py --text "A flower opening in sunlight"
.venvs/demo/bin/python cookbook/91_tools/media/twelvelabs_tools.py --embed-video https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4
.venvs/demo/bin/python cookbook/91_tools/media/twelvelabs_tools.py --analyze https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4
```

With no arguments the script embeds the flower description. Both embedding
commands print the Marengo model and vector size. Video embedding waits
for the task to finish and lists the time range of each segment. The analysis
agent uses Pegasus to describe the action in the video.
