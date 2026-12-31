"""Inspect the legacy Imagen configuration without sending a request."""

from os import getenv

from agno.tools.models.gemini import GeminiTools

if __name__ == "__main__":
    if getenv("GOOGLE_GENAI_USE_VERTEXAI", "").lower() == "true":
        raise SystemExit("Unset GOOGLE_GENAI_USE_VERTEXAI for this Gemini API example.")

    # GeminiTools enables video by default. Only inspect the image tool here.
    tools = GeminiTools(api_key="offline", enable_generate_video=False)
    try:
        print("Configured image model:", tools.image_model)
        print("Registered tools:", ", ".join(tools.get_functions()))
        print("The original Imagen endpoint is retired. No request was sent.")
    finally:
        tools.client.close()
