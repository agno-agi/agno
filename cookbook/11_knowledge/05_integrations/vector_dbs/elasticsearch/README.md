# Search recipes with Elasticsearch

Choose one script below. Each creates a temporary index on a local development server, sends recipe text to OpenAI for embeddings and asks an OpenAI model to answer. These requests can incur charges. Use only data you can share with OpenAI.

## Start a local server

If you need an Elasticsearch instance, run this command in a separate terminal. Docker may download the image. This disposable server has authentication disabled and listens only on the loopback interface. Use it on a private development machine with port 9200 free.

```bash
docker run --rm -p 127.0.0.1:9200:9200 \
  -e "discovery.type=single-node" \
  -e "xpack.security.enabled=false" \
  -e "ES_JAVA_OPTS=-Xms1g -Xmx1g" \
  docker.elastic.co/elasticsearch/elasticsearch:9.1.0
```

Wait for `curl http://127.0.0.1:9200` to return cluster information. Stop the container with Ctrl+C when finished.

## Run an example

From the Agno repository root, activate your environment and set `OPENAI_API_KEY`. Match the Elasticsearch Python client's major version to the server. The command below uses version 9.

```bash
uv pip install -e libs/agno "elasticsearch[async]>=9,<10" openai sqlalchemy pypdf
python cookbook/11_knowledge/05_integrations/vector_dbs/elasticsearch/01_vector_search.py
```

The [vector search example](01_vector_search.py) indexes a short recipe. Look for **Thai basil after the pan comes off the heat**. To index your own recipe book instead, add `--pdf /path/to/recipes.pdf`. A large PDF can cost more to embed.

### Try async ingestion

```bash
python cookbook/11_knowledge/05_integrations/vector_dbs/elasticsearch/02_async_search.py
```

The [async example](02_async_search.py) moves the synchronous index setup to a worker thread and awaits insertion and the streamed response. The agent should suggest adding lime juice off the heat. The script removes the temporary index and calls `async_close()` to close both clients, including on a failed request.

### Combine text and vector search

```bash
python cookbook/11_knowledge/05_integrations/vector_dbs/elasticsearch/03_hybrid_search.py
```

The [hybrid example](03_hybrid_search.py) uses a menu code and a description. Look for **TK17** and coconut milk. The follow-up asks the agent to recall the first question from its in-memory SQLite session. Change the first question to ask about the broth in TY29 and compare both turns.

The default hybrid strategy combines vector and keyword scores with weights of 0.7 and 0.3. To try reciprocal rank fusion, import `HybridStrategy` from `agno.vectordb.elasticsearch` and set `hybrid_strategy=HybridStrategy.rrf`. It requires a supporting license. Check for a warning if the adapter falls back to weighted scores.

Each script prints its generated index name and checks that it is unused before indexing. Check for leftovers if the process stops unexpectedly. The examples never require deleting a shared index.
