# 04_workflows/05_conditional_branching

## Scope
Runnable workflow examples under: cookbook/04_workflows/05_conditional_branching

## Files
- loop_in_choices.py: Demonstrates loop in choices.
- nested_choices.py: Demonstrates nested choices.
- router_basic.py: Demonstrates router basic.
- router_with_loop.py: Demonstrates router with loop.
- [Route a scene to an image or a video storyboard](selector_media_pipeline.py)

  Install `agno openai`. Set `OPENAI_API_KEY`. The optional `image` route requires image generation access. Requests can incur charges. From the repository root, run `.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/selector_media_pipeline.py`.

  Run without arguments for a three-shot storyboard covering 15 seconds. This route produces text only. Append `image` to the command to create an illustration instead. The save step receives image bytes from the preceding step and prints a new PNG path in the temporary directory. Remove the file when you finish.
- selector_types.py: Demonstrates selector types.
- step_choices_parameter.py: Demonstrates step choices parameter.
- string_selector.py: Demonstrates string selector.

## Prerequisites
- Activate the demo environment: .venvs/demo/bin/python
- Load API keys with direnv allow (requires a local .envrc file).
