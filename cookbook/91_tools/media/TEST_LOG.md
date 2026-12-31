# Test log

## 28 December 2026 · Catalog paths

**PASS** Imported the following scripts with network access blocked and API keys unset in development and demo Python. Checked the guide links and command paths. No live services were tested. Earlier provider checks are in the [chapter log](../TEST_LOG.md).

[fal_tools.py](fal_tools.py), [lumalabs_tools.py](lumalabs_tools.py), [minimax_tools.py](minimax_tools.py), [models_lab_tools.py](models_lab_tools.py), [moviepy_video_tools.py](moviepy_video_tools.py), [nano_banana_tools.py](nano_banana_tools.py), [openai_image_tools.py](openai_image_tools.py), [opencv_tools.py](opencv_tools.py), [replicate_tools.py](replicate_tools.py), [twelvelabs_tools.py](twelvelabs_tools.py), [wavespeed_tools.py](wavespeed_tools.py).

Checked [fal_tools.py](fal_tools.py) without a key or Fal SDK. Ran [moviepy_video_tools.py](moviepy_video_tools.py) with cached MoviePy 2.2.1 and FFmpeg. Both renders retained the sample dimensions and duration. A frame inside a cue changed and a frame in the gap matched the original.
