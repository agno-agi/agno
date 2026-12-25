"""Inspect a ModelsLab MP3 job without requesting or fetching music."""

import json
from argparse import ArgumentParser
from pathlib import Path
from urllib.parse import urlsplit

from agno.media import Audio
from agno.tools.function import ToolResult


def music_result(job: dict) -> ToolResult:
    """Return a URL artifact only when the provider reports a completed job."""
    if job.get("status") == "processing":
        if not job.get("id"):
            raise ValueError("The queued job has no ID.")
        status = f"Job {job['id']} is queued."
        if job.get("eta") is not None:
            status += f" Estimated wait: {job['eta']} seconds."
        return ToolResult(content=status)
    urls = job.get("output")
    if (
        job.get("status") == "success"
        and isinstance(urls, list)
        and urls
        and isinstance(urls[0], str)
        and urls[0].startswith("https://")
        and urlsplit(urls[0]).hostname
    ):
        return ToolResult(
            content="The provider reported success.",
            audios=[Audio(url=urls[0], mime_type="audio/mpeg")],
        )
    raise ValueError("The job failed or returned no completed MP3 link.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--completed", action="store_true", help="Use a completed sample job"
    )
    source.add_argument(
        "--job", type=Path, help="Read a saved MP3 job response in JSON"
    )
    args = parser.parse_args()

    sample_url = "https://example.invalid/clip.mp3"
    if args.job:
        try:
            job = json.loads(args.job.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            parser.error("Choose a readable job response in JSON.")
        if not isinstance(job, dict):
            parser.error("Expected a JSON object.")
    elif args.completed:
        job = {"id": "demo-17", "status": "success", "output": [sample_url]}
    else:
        job = {
            "id": "demo-17",
            "status": "processing",
            "eta": 30,
            "future_links": [sample_url],
        }

    try:
        result = music_result(job)
    except ValueError as exc:
        parser.error(str(exc))
    print(result.content)
    for audio in result.audios or []:
        print("MP3 URL:", audio.url)
