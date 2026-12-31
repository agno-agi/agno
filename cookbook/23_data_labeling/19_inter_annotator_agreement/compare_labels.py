"""Find sentiment labels that need a second look."""

from argparse import ArgumentParser
from typing import Literal

ITEMS: list[str] = [
    "Absolutely love this keyboard - the keys feel amazing and it looks great.",
    "The package arrived crushed and the item inside was shattered.",
    "The manual says to charge the device for four hours before first use.",
    "Best purchase I have made all year, worth every penny.",
    "Terrible support - three emails over two weeks and not a single reply.",
    "The box contains the charger, a cable, and a quick start guide.",
    "Setup took two minutes and everything worked on the first try.",
    "It stopped working after two days and the seller refuses a refund.",
    # Ambiguous: sarcasm - literally positive words, negative intent.
    "Oh great, another update that wipes all my settings. Just what I always wanted.",
    # Ambiguous: balanced mixed sentiment - two positives, two negatives.
    "Gorgeous screen and superb speakers, but the battery dies by lunch and the hinge already creaks.",
    # Ambiguous: faint praise - mildly positive words, no endorsement.
    "Honestly, better than I expected. I would not buy it again, but it does the job.",
    # Ambiguous: ambivalence - the author cannot decide.
    "Three stars. Some days I love it, some days I want to throw it out the window.",
]


NAMES = ("terse", "rubric", "persona")

# Example votes follow the order of the reviews above.
SAMPLE = [
    ["positive"] * 3,
    ["negative"] * 3,
    ["neutral"] * 3,
    ["positive"] * 3,
    ["negative"] * 3,
    ["neutral"] * 3,
    ["positive"] * 3,
    ["negative"] * 3,
    ["positive", "negative", "negative"],
    ["negative", "neutral", "negative"],
    ["neutral", "neutral", "negative"],
    ["neutral"] * 3,
]


def collect_votes():
    from agno.agent import Agent
    from agno.models.google import Gemini
    from pydantic import BaseModel

    class SentimentLabel(BaseModel):
        label: Literal["positive", "negative", "neutral"]

    def judge(instructions: str) -> Agent:
        return Agent(
            model=Gemini(id="gemini-3.5-flash", temperature=0),
            instructions=instructions,
            output_schema=SentimentLabel,
        )

    terse = judge("""\
Label the sentiment of each review as positive, negative or neutral.
""")
    rubric = judge("""\
Label the intended sentiment, accounting for sarcasm.
Use neutral for mixed views, qualified praise and factual statements.
""")
    persona = judge("""\
Read the review as a shopper deciding whether to buy.
Use positive for encouragement, negative for hesitation and neutral otherwise.
""")

    def vote(judge: Agent, prompt: str) -> str:
        result = judge.run(prompt)
        result.raise_for_status()
        if not isinstance(result.content, SentimentLabel):
            raise ValueError("Expected a sentiment label.")
        return result.content.label

    return [[vote(rater, text) for rater in (terse, rubric, persona)] for text in ITEMS]


if __name__ == "__main__":
    from _agreement import print_agreement

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Ask Gemini for 36 labels. Charges may apply.",
    )
    args = parser.parse_args()
    matrix = collect_votes() if args.live else SAMPLE
    print("Gemini ratings" if args.live else "Sample ratings")
    print("Review", *NAMES, sep="\t")
    for number, row in enumerate(matrix, 1):
        print(number, *row, sep="\t")
    print_agreement(matrix, NAMES)

    review = [
        text for text, row in zip(ITEMS, matrix, strict=True) if len(set(row)) > 1
    ]
    print(f"Review {len(review)} of {len(ITEMS)} items:")
    for text in review:
        print("-", text)
