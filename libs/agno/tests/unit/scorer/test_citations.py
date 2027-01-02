"""Inline citations and their mapping to the final Sources line."""

import pytest

from agno.scorer import citations

DOCS = "https://docs.example.com"


def test_citation_contract_reuses_numbers_and_preserves_first_use_order():
    answer = (
        f"Build one.[1]({DOCS}/first-agent) Run it.[1]({DOCS}/first-agent) "
        f"Then add tools.[2]({DOCS}/agents/overview)\n\n"
        f"Sources: [First Agent]({DOCS}/first-agent), [Agents]({DOCS}/agents/overview)"
    )
    contract = citations.inspect_citations(answer, DOCS, strip_suffix=".md")
    assert contract.problems == []
    assert contract.paths == ["/first-agent", "/agents/overview"]
    assert contract.inline_urls == [f"{DOCS}/first-agent", f"{DOCS}/first-agent", f"{DOCS}/agents/overview"]

    base = "https://agno.com/docs"
    url = f"{base}/agents/overview"
    answer = (
        f"Open the [Control Plane](https://os.agno.com), then configure an agent.[1]({url})\n\nSources: [Agents]({url})"
    )
    contract = citations.inspect_citations(answer, base)
    assert contract.problems == [] and contract.paths == ["/agents/overview"]


def test_citation_contract_ignores_code_and_image_destinations():
    url = f"{DOCS}/first-agent"
    for body in (
        f"The literal syntax is `[1]({url})`.",
        f"Example:\n```markdown\nClaim.[1]({url})\n```",
        f"Example:\n    Claim.[1]({url})",
    ):
        contract = citations.inspect_citations(f"{body}\n\nSources: [First Agent]({url})", DOCS)
        assert "no inline citations" in contract.problems

    answer = f"![Architecture]({DOCS}/images/architecture.png). Claim.[1]({url})\n\nSources: [First Agent]({url})"
    assert citations.inspect_citations(answer, DOCS, strip_suffix=".md").problems == []
    # The prompt asks for one space before the marker; no space is still accepted.
    spaced = f"Claim. [1]({url}) More. [1]({url})\n\nSources: [First Agent]({url})"
    assert citations.inspect_citations(spaced, DOCS).problems == []
    after_code = f"The class is `Agent` [1]({url})\n\nSources: [First Agent]({url})"
    assert citations.inspect_citations(after_code, DOCS).problems == []


@pytest.mark.parametrize(
    "answer, problem",
    [
        (
            f"Claim.\n[1]({DOCS}/first-agent)\n\nSources: [First]({DOCS}/first-agent)",
            "not immediately after a claim",
        ),
        (
            f"Claim.\n\n```python\nagent = Agent()\n```\n\n[1]({DOCS}/first-agent)\n\n"
            f"Sources: [First]({DOCS}/first-agent)",
            "not immediately after a claim",
        ),
        (
            f"Claim.[2]({DOCS}/first-agent)\n\nSources: [First]({DOCS}/first-agent)",
            "should be [1] by first occurrence",
        ),
        (
            f"One.[1]({DOCS}/first-agent) Two.[1]({DOCS}/agents/overview)\n\n"
            f"Sources: [First]({DOCS}/first-agent), [Agents]({DOCS}/agents/overview)",
            "should be [2] by first occurrence",
        ),
        (
            f"One.[1]({DOCS}/first-agent) Again.[2]({DOCS}/first-agent)\n\nSources: [First]({DOCS}/first-agent)",
            "should be [1] by first occurrence",
        ),
        (
            f"Claim.[1]({DOCS}/first-agent)\n\nSources: [Agents]({DOCS}/agents/overview)",
            "URL is missing from Sources",
        ),
        (
            f"One.[1]({DOCS}/first-agent) Two.[2]({DOCS}/agents/overview)\n\n"
            f"Sources: [Agents]({DOCS}/agents/overview), [First]({DOCS}/first-agent)",
            "must match citation first-use order",
        ),
        (
            f"Claim.[01]({DOCS}/first-agent)\n\nSources: [First]({DOCS}/first-agent)",
            "must not have a leading zero",
        ),
        (
            f"Read [First]({DOCS}/first-agent).\n\nSources: [First]({DOCS}/first-agent)",
            "not a numeric citation",
        ),
        ("Claim.[1](/first-agent)\n\nSources: [First](/first-agent)", "outside allowed URL prefix"),
        ("Read [First](/first-agent).", "not a numeric citation"),
        (f"Claim.\n\nSources: [First]({DOCS}/first-agent)", "no inline citations"),
        (
            f"Claim.[1]({DOCS}/first-agent)\n\nSources: [First]({DOCS}/first-agent), [Again]({DOCS}/first-agent)",
            "duplicate source URL",
        ),
        (
            f"Claim.[1]({DOCS}/first-agent)\n\nSources: [1]({DOCS}/first-agent)",
            "needs a descriptive title",
        ),
        (
            f"Claim.[1]({DOCS}/first-agent)\n\nSources: [   ]({DOCS}/first-agent)",
            "needs a descriptive title",
        ),
        (
            f"Claim.[1]({DOCS}/first-agent)\n\nSources: [1.]({DOCS}/first-agent)",
            "needs a descriptive title",
        ),
        (
            f"Claim.[1]({DOCS}/first-agent)\n\nSources: [First]({DOCS}/first-agent) plus text",
            "only comma-separated Markdown links",
        ),
    ],
)
def test_citation_contract_rejects_broken_inline_source_mappings(answer, problem):
    assert problem in "; ".join(citations.inspect_citations(answer, DOCS, strip_suffix=".md").problems)


@pytest.mark.parametrize("suffix", [".md", "?view=full", "#section", "/"])
def test_citation_contract_rejects_noncanonical_url_spellings(suffix):
    url = f"{DOCS}/first-agent{suffix}"
    answer = f"Claim.[1]({url})\n\nSources: [First]({url})"
    contract = citations.inspect_citations(answer, DOCS, strip_suffix=".md")
    assert contract.paths == ["/first-agent"]
    assert any("not canonical" in problem for problem in contract.problems)


def test_citation_contract_accepts_more_than_three_sources():
    urls = [f"{DOCS}/{name}" for name in ("one", "two", "three", "four")]
    body = " ".join(f"Claim {number}.[{number}]({url})" for number, url in enumerate(urls, 1))
    sources = ", ".join(f"[Page {number}]({url})" for number, url in enumerate(urls, 1))
    contract = citations.inspect_citations(f"{body}\n\nSources: {sources}", DOCS)
    assert contract.problems == []
    assert contract.source_urls == urls
    assert contract.inline_urls == urls


def test_citation_contract_rejects_invalid_docs_paths():
    outside = "https://docs.example.com/docs-elsewhere/page"
    invalid = f"Claim.[1]({outside})\n\nSources: [Page]({outside})"
    problems = citations.inspect_citations(invalid, "https://docs.example.com/docs").problems
    assert sum("outside allowed URL prefix" in problem for problem in problems) == 2

    traversal = f"{DOCS}/agents/../private"
    invalid = f"Claim.[1]({traversal})\n\nSources: [Page]({traversal})"
    assert any(
        "outside allowed URL prefix" in problem for problem in citations.inspect_citations(invalid, DOCS).problems
    )


def test_optional_and_inline():
    policy = citations.CitationScorer(DOCS, require_sources=False, allowed_links=[DOCS + "/help"])
    assert not policy.inspect("Can you clarify?").problems
    assert not policy.inspect(f"[Help]({DOCS}/help)").problems
    assert not policy.inspect(rf"\[1]({DOCS}/fake)").has_citations
    assert policy.inspect(f"Claim [1]({DOCS}/fake)").problems
    assert policy.inspect(f"Claim [1]({DOCS}/fake").problems
    assert policy.inspect(f"Claim {DOCS}/fake").problems
    assert policy.inspect(f" sources: [Fake]({DOCS}/fake)").problems
    inline = citations.CitationScorer(DOCS, style="markdown")
    assert inline.inspect(f"See [Returns]({DOCS}/returns)").paths == ["/returns"]
    assert inline.inspect("See [Returns](https://elsewhere.invalid/returns)").problems


def test_numbered_citations_accept_windows_line_endings():
    answer = f"First [1]({DOCS}/a). Next [2]({DOCS}/b).\r\n\r\nSources: [First]({DOCS}/a), [Next]({DOCS}/b)\r\n"
    assert not citations.inspect_citations(answer, DOCS).problems


@pytest.mark.parametrize("prefix", ["> ", "> > "])
@pytest.mark.parametrize("fence", ["~~~", "```"])
def test_quoted_code_cannot_supply_citations(prefix, fence):
    url = f"{DOCS}/guide"
    example = f"{prefix}{fence}markdown\n{prefix}Claim [1]({url})\n{prefix}{fence}\n\n"
    sources = f"Sources: [Guide]({url})"
    result = citations.inspect_citations(example + sources, DOCS)
    assert not result.inline_urls and "no inline citations" in result.problems
    valid = citations.inspect_citations(example + f"Claim [1]({url})\n\n" + sources, DOCS)
    assert not valid.problems and valid.inline_urls == [url]


def test_numbered_citations_reject_dangling_markers():
    url = f"{DOCS}/guide"
    answer = f"Claim [1]({url}) {{marker}}\n\nSources: [Guide]({url})"
    assert "malformed inline citation" in citations.inspect_citations(answer.format(marker="[2]"), DOCS).problems
    for marker in (r"\[2]", "`[2]`"):
        assert not citations.inspect_citations(answer.format(marker=marker), DOCS).problems
