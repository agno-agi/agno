"""Ground a Deep Research report in an image or a PDF."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.media import File, Image
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pdf", action="store_true", help="Use a paper in place of the wildlife photo."
    )
    args = parser.parse_args()

    agent = Agent(
        model=GeminiInteractions(
            agent="deep-research-preview-04-2026",
            thinking_summaries="auto",
        ),
    )
    if args.pdf:
        report = agent.run(
            "What is this document about, and how does it relate to current research trends?",
            files=[
                File(
                    url="https://arxiv.org/pdf/1706.03762", mime_type="application/pdf"
                )
            ],
        )
    else:
        photo = Image(
            url=(
                "https://storage.googleapis.com/generativeai-downloads/images/"
                "generated_elephants_giraffes_zebras_sunset.jpg"
            ),
            mime_type="image/jpeg",
        )
        report = agent.run(
            "Identify the animals in the image and research how those species interact.",
            images=[photo],
        )
    report.raise_for_status()
    print(report.content)
