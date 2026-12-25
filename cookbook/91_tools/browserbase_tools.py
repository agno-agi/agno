"""Preview two public pages and optionally read their text in one Browserbase session."""

import json
from argparse import ArgumentParser

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", action="store_true", help="Start a remote browser session"
    )
    args = parser.parse_args()
    pages = ["https://quotes.toscrape.com/", "https://quotes.toscrape.com/page/2/"]
    if args.run:
        from agno.tools.browserbase import BrowserbaseTools

        browser = BrowserbaseTools(enable_screenshot=False, max_content_length=1500)
        try:
            for url in pages:
                page = json.loads(browser.navigate_to(url))
                text = browser.get_page_content()
                if not text.strip():
                    raise RuntimeError(f"No text found on {url}")
                print(url, page["title"])
                print(text)
        finally:
            if json.loads(browser.close_session())["status"] != "closed":
                print("Check the session in Browserbase. Local cleanup was incomplete.")
    else:
        print(*pages, sep="\n")
        print("Preview only. Add --run to fetch both pages with Browserbase.")
