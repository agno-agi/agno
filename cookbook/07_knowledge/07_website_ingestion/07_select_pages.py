"""Choose exact URLs in Python, then check for changes to those pages."""

from knowledge import knowledge

pages = knowledge.discover(url="https://docs.agno.com", query="agent tools", limit=10)
for page in pages:
    print(page.title, page.url, page.indexed)

selected = [page.url for page in pages if not page.indexed][:3]
if selected:
    print(knowledge.ingest(urls=selected))

print(knowledge.get_status())
print(knowledge.refresh())
