"""Preview the MCP introduction before asking your browser to open it."""

import json
from argparse import ArgumentParser

from agno.tools.webbrowser import WebBrowserTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--search", action="store_true", help="Find related MCP articles"
    )
    action.add_argument(
        "--open", choices=["tab", "window"], help="Request a tab or window"
    )
    args = parser.parse_args()

    url = "https://modelcontextprotocol.io/docs/getting-started/intro"
    print(url)
    if args.search:
        from agno.tools.websearch import WebSearchTools

        search = WebSearchTools(
            backend="duckduckgo", enable_news=False, fixed_max_results=3
        )
        results = json.loads(
            search.web_search("site:modelcontextprotocol.io MCP introduction")
        )
        if not isinstance(results, list):
            raise RuntimeError("The MCP search failed.")
        print("Search results:", len(results))
        for page in results:
            print(page["title"], page["href"])
    elif args.open:
        browser = WebBrowserTools(enable_open_page=True)
        browser.open_page(url, new_window=args.open == "window")
        print("Sent an open request. Check your default browser.")
    else:
        print("Preview only. Try --search or open the fixed link with --open tab.")
