# Gemini projects

Follow the [Gemini setup](../README.md#setup) and run these commands from the repository root. Choose files you own or have permission to send to Google. Models and search tools can make multiple paid requests. Replace the sample paths with your own files.

## Compare a scene with its script

A video analyst and script reader prepare separate notes. The continuity editor compares the notes. Check the timestamps and page references against your clip and script.

```shell
python cookbook/90_models/google/gemini_3/use_cases/film_scene_breakdown.py scene.mp4 script.pdf
```

## Review a game concept

The writer turns a short premise into a structured pitch. The market analyst uses Google Search for comparable titles. The creative director suggests a prototype. Try changing the premise. Add `--illustrate` for a separate paid image request that leaves a file in the system temporary directory.

```shell
python cookbook/90_models/google/gemini_3/use_cases/game_concept_pitch.py
```

## Prepare a release brief

The analyst reads your MP3 recording and cover image together. Compare the suggested audience with the artwork. Add `--research` only if you want to allow public web searches for comparable artists.

```shell
python cookbook/90_models/google/gemini_3/use_cases/music_asset_brief.py track.mp3 cover.jpg
```
