"""Share the same 30 reviews, labeling instructions and retries across batch examples."""

import asyncio
from typing import Literal

from agno.agent import Agent, RunOutput
from agno.models.google import Gemini
from pydantic import BaseModel


class Classification(BaseModel):
    label: Literal["positive", "negative", "neutral"]


TEXTS = [
    "Absolutely love this blender, it crushes ice in seconds.",
    "Best headphones I have owned, the noise canceling is superb.",
    "Fast shipping and the fabric feels premium.",
    "Five stars, my kids have played with it every day for a month.",
    "Works perfectly with my setup, installation took two minutes.",
    "The battery lasts all week, exactly as advertised.",
    "Gorgeous color and the stitching is flawless.",
    "Customer support replaced my unit within a day, superb service.",
    "Crisp screen, snappy performance, worth every penny.",
    "This knife holds its edge better than ones triple the price.",
    "Broke after two uses, complete waste of money.",
    "The zipper jammed on day one and the seller ignores my emails.",
    "Smells like chemicals and the smell will not wash out.",
    "Half the screws were missing from the box.",
    "Returned it immediately, the fan noise is unbearable.",
    "The app crashes every time I try to pair the device.",
    "Arrived scratched and the corner of the case was cracked.",
    "Battery died completely after three weeks of light use.",
    "The sizing chart is wrong, it runs two sizes small.",
    "Overpriced junk, the hinge snapped within a week.",
    "The box contains the charger, a cable, and a manual.",
    "It works as described, nothing special.",
    "Delivered on Tuesday in a plain cardboard box.",
    "The manual says to charge it for six hours before first use.",
    "This model replaces the 2024 version of the same product.",
    "Available in three colors: black, white, and navy.",
    "It does what a kettle does, it boils water.",
    "The device weighs about 300 grams and fits in a coat pocket.",
    "Compatible with both USB-C and micro-USB cables.",
    "Median battery life in my tests was around six hours.",
]

ROWS = [{"id": f"r{i:02d}", "text": text} for i, text in enumerate(TEXTS, start=1)]

CONCURRENCY = 8

labeler = Agent(
    model=Gemini(id="gemini-3.5-flash", temperature=0),
    instructions="""\
Classify the product review by its overall sentiment.
Use neutral for factual descriptions without a clear opinion.
""",
    output_schema=Classification,
)


async def classify(row: dict) -> RunOutput:
    """Retry a failed or unstructured response before accepting a label."""
    last_error = None
    for attempt in range(3):
        try:
            run = await labeler.arun(row["text"])
            run.raise_for_status()
            if not isinstance(run.content, Classification):
                raise ValueError("Expected a sentiment label.")
            return run
        except Exception as error:
            last_error = error
            if attempt < 2:
                await asyncio.sleep(2**attempt)
    raise RuntimeError(f"Could not label {row['id']} after 3 attempts") from last_error
