"""Compare raw and chance-corrected agreement when most jurors prefer A."""

from argparse import ArgumentParser
from collections import Counter
from typing import Literal

PAIRS: list[dict] = [
    dict(
        id="fib",
        prompt="Write an iterative Python fib(n), with fib(0) = 0.",
        a="def fib(n):\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a",
        b="def fib(n):\n    a, b = 0, 1\n    for _ in range(n - 1):\n        a, b = b, a + b\n    return b",
    ),
    dict(
        id="sum35",
        prompt="How many integers from 1 to 1000 are divisible by 3 or 5?",
        a="467: floor(1000/3)=333, floor(1000/5)=200, subtract floor(1000/15)=66 counted twice: 333+200-66=467.",
        b="533: there are 333 multiples of 3 and 200 multiples of 5, giving 533 integers divisible by 3 or 5.",
    ),
    dict(
        id="round",
        prompt="In Python 3, what is round(2.5) and why?",
        a="2. Python 3 uses banker's rounding. Halves go to the nearest even integer, so 2.5 rounds down to 2.",
        b="3. Python rounds .5 up, as in standard arithmetic, so round(2.5) is 3.",
    ),
    dict(
        id="tcp",
        prompt="Does TCP preserve message boundaries across send()/recv()?",
        a="No. TCP is a byte stream. One send may arrive across several recvs, so applications must frame messages.",
        b="Yes. Each send() maps to one recv() on the peer, so boundaries survive while the connection stays open.",
    ),
    dict(
        id="reset",
        prompt="What does git reset --soft HEAD~1 do?",
        a="Moves the branch back one commit; the undone commit's changes remain staged and the working tree is untouched.",
        b="Moves the branch back one commit and unstages those changes, leaving them as edits in your working tree.",
    ),
    dict(
        id="sky",
        prompt="Why is the sky blue?",
        a="Air molecules scatter sunlight. Shorter blue wavelengths scatter far more, so scattered blue dominates.",
        b="The sky reflects the blue of the oceans, which is why it looks grey far inland on overcast days.",
    ),
    # The two pairs below are designed to be close: both answers are correct,
    # and the rubric juror's always-prefer-shorter rule points the opposite
    # way from the persona juror's always-prefer-more-instructive rule.
    dict(
        id="http404",
        prompt="What does HTTP status 404 mean?",
        a="The server cannot find the requested resource.",
        b="404 Not Found: the server cannot find the requested resource. It does not say whether the absence is temporary or permanent. Typical causes are mistyped URLs or deleted pages.",
    ),
    dict(
        id="float",
        prompt="What is 0.1 + 0.2 in Python?",
        a="0.30000000000000004",
        b="0.30000000000000004. Floats are binary fractions, so 0.1 and 0.2 cannot be stored exactly. Use math.isclose for comparisons or decimal.Decimal for money.",
    ),
]

NAMES = ("terse", "rubric", "persona")
SAMPLE: list[list[str | None]] = [
    ["a", "a", None],
    ["a"] * 3,
    ["a"] * 3,
    ["a"] * 3,
    ["a"] * 3,
    ["a"] * 3,
    ["tie", "a", "b"],
    ["b", "a", "b"],
]


def collect_votes():
    from agno.agent import Agent
    from agno.models.google import Gemini
    from pydantic import BaseModel

    class Vote(BaseModel):
        winner: Literal["a", "b", "tie"]

    def judge(instructions: str) -> Agent:
        return Agent(
            model=Gemini(id="gemini-3.5-flash", temperature=0),
            instructions=instructions,
            output_schema=Vote,
        )

    terse = judge("""\
Choose the better answer to the prompt. Return a, b or tie.
""")
    rubric = judge("""\
Prefer the more accurate answer. Allow ties.
When both are correct, choose the shorter answer.
""")
    persona = judge("""\
Grade these answers as a teaching assistant. Allow ties.
When both answers are correct, prefer the more instructive explanation.
""")

    def vote(judge: Agent, prompt: str) -> str:
        result = judge.run(prompt)
        result.raise_for_status()
        if not isinstance(result.content, Vote):
            raise ValueError("Expected a preference vote.")
        return result.content.winner

    rows = []
    for pair in PAIRS:
        prompt = (
            f"Question: {pair['prompt']}\nAnswer a: {pair['a']}\nAnswer b: {pair['b']}"
        )
        # Simulate a juror sitting out the first pair.
        third = None if pair["id"] == "fib" else vote(persona, prompt)
        rows.append([vote(terse, prompt), vote(rubric, prompt), third])
    return rows


if __name__ == "__main__":
    from _agreement import print_agreement

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Request 23 Gemini votes. Charges may apply.",
    )
    args = parser.parse_args()
    matrix = collect_votes() if args.live else SAMPLE
    print("Gemini votes" if args.live else "Sample votes")
    print("Pair", *NAMES, sep="\t")
    for pair, row in zip(PAIRS, matrix, strict=True):
        print(pair["id"], *(value or "recused" for value in row), sep="\t")
    counts = Counter(value for row in matrix for value in row if value is not None)
    total = sum(counts.values())
    print(f"{total} votes, {counts['a'] / total:.0%} for a")
    print_agreement(matrix, NAMES)
