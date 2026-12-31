"""Inspect how the legacy Azure image toolkit registers a deployment offline."""

from agno.tools.models.azure_openai import AzureOpenAITools

if __name__ == "__main__":
    # The deployment name in Azure can differ from the underlying model ID.
    tools = AzureOpenAITools(
        api_key="offline",
        azure_endpoint="https://example.invalid",
        api_version="2023-12-01-preview",
        image_deployment="illustrations",
        image_model="dall-e-3",
    )
    print("Legacy model IDs:", ", ".join(tools.VALID_MODELS))
    print("Configured model:", tools.image_model)
    print("Deployment URL:", tools.image_base_url)
    print("Registered tools:", ", ".join(tools.get_functions()))
    print("The DALL-E deployments are retired. No request was sent.")
