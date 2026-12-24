# Chat

Cookbook examples for `cookbook/90_models/openrouter/chat`.

Run examples with:

```bash
.venvs/demo/bin/python cookbook/90_models/openrouter/chat/<example>.py
```

## Save an illustration

Set `OPENROUTER_API_KEY`. This request can incur charges. The example asks for text and an image, then prints the path of a new image file in the system temporary directory. Try a different illustration style.

```shell
uv pip install agno openai
python cookbook/90_models/openrouter/chat/image_generation.py
```
