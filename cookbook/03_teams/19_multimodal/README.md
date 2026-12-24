# multimodal

Examples for team workflows in multimodal.

## Prerequisites

- Load environment variables (for example, OPENAI_API_KEY) via direnv allow.
- Use .venvs/demo/bin/python to run cookbook examples.
- Some examples require additional services (for example PostgreSQL, LanceDB, or Infinity server) as noted in file docstrings.

## Files

- audio_sentiment_analysis.py - Demonstrates audio sentiment analysis.
- audio_to_text.py - Demonstrates audio to text.
- [Create a picture book illustration with a team](generate_image_with_team.py)

  Install `agno openai`. Set `OPENAI_API_KEY` and use an account with image generation access. Requests can incur charges. From the repository root, run `.venvs/demo/bin/python cookbook/03_teams/19_multimodal/generate_image_with_team.py`.

  The team asks the Designer for a watercolor brief and passes it to the Illustrator. Look for the brief and a new PNG path in your temporary directory. Try changing the setting from a bookshop to a train station. Remove the image when you finish.
- image_to_image_transformation.py - Demonstrates image to image transformation.
- image_to_structured_output.py - Demonstrates image to structured output.
- image_to_text.py - Demonstrates image to text.
- media_input_for_tool.py - Demonstrates media input for tool.
- video_caption_generation.py - Demonstrates video caption generation.
