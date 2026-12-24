"""Convert inline markup or one bundled file with Docling, without a model API."""

from argparse import ArgumentParser


def show(result: str) -> None:
    if not result.strip() or result.startswith("Error converting"):
        raise RuntimeError(result or "Docling returned no content.")
    print(result)


if __name__ == "__main__":
    from paths import SAMPLES, sample_path

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sample", choices=SAMPLES, help="Read a file instead of inline markup"
    )
    parser.add_argument(
        "--format",
        choices=(
            "markdown",
            "text",
            "html",
            "html_split_page",
            "json",
            "yaml",
            "doctags",
            "vtt",
        ),
        help="Choose an export format for the file",
    )
    args = parser.parse_args()
    if args.format and not args.sample:
        parser.error("--format requires --sample")
    if args.format == "vtt" and args.sample != "video":
        parser.error("Use --sample video for timestamps")

    from agno.tools.docling import DoclingTools

    tools = DoclingTools()
    if args.sample:
        output = args.format or ("vtt" if args.sample == "video" else "markdown")
        convert = getattr(tools, f"convert_to_{output}")
        show(convert(str(sample_path(args.sample))))
    else:
        print(tools.list_supported_parsers())
        show(
            tools.convert_string_content(
                "<h1>Menu</h1><p>Latte $4</p>", source_format="html"
            )
        )
        show(tools.convert_string_content("# Menu\n\nLatte $4", output_format="json"))
