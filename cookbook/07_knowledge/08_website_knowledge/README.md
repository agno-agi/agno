# Website Knowledge

Give an agent a searchable copy of a public website. [website_agent.py](website_agent.py) uses Agno.com as an example.

Install Agno with the `pages` and `openai` extras. Use a direct or session-pooled PostgreSQL database with pgvector. Set `DB_URL` to its connection URL and `OPENAI_API_KEY` to your API key. Run these commands from this directory with the Agno development environment active.

```bash
python website_agent.py --refresh
python website_agent.py --search
python website_agent.py
```

The first command discovers and indexes the website. It can make many paid embedding calls. Run it after a deployment. Subsequent refreshes reuse embeddings for unchanged pages. A partial refresh preserves failed pages and skips deletion.

The second command searches the published index and reads the top result at the revision returned by search. The last command asks the agent a question. Search uses an embedding, and the agent also calls a model. Neither command fetches the website.

Use the exact path returned by the search tool, including `.md` for Markdown-only pages. For long pages, pass `next_offset` as the next read's `offset` and keep the same revision.

## What gets indexed

Pass a public HTTPS root, a section such as `https://www.agno.com/kb`, or an individual Markdown URL. Discovery combines published Markdown and XML indexes, uses explicitly attributed pages from `llms-full.txt` to fill gaps, and follows HTML links when the indexes only identify the landing page. Links to other origins and URLs with query strings are excluded.

Discovery is bounded to 10,000 candidates, 100 index and navigation requests and three levels of links. Each download is limited to 2 MiB. Check the refresh report before relying on the index. If discovery is incomplete or a page fails, existing pages stay available and removal waits for a successful refresh.
