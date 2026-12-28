"""Check the destination of a known Python documentation link."""

if __name__ == "__main__":
    from agno.tools.webtools import WebTools

    url = "https://www.python.org/doc"
    destination = WebTools(retries=2).expand_url(url)
    print("Requested:", url)
    print("Destination:", destination)
    if destination == url:
        print("No redirect was confirmed.")
