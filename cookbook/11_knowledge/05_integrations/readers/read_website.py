"""Read a few documentation pages and show which URLs supplied text."""

if __name__ == "__main__":
    from agno.knowledge.reader.website_reader import WebsiteReader

    reader = WebsiteReader(
        max_depth=2,
        max_links=5,
        allowed_hosts=["docs.agno.com"],
        chunk=False,
    )
    pages = reader.read("https://docs.agno.com/")
    if not pages:
        raise RuntimeError("No pages found. Check the URL and network access.")
    for page in pages:
        print(page.meta_data["url"], len(page.content), "characters")
