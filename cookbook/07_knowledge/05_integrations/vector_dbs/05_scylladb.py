"""Use the Cassandra adapter to search a temporary table on a local ScyllaDB node."""

from uuid import uuid4

if __name__ == "__main__":
    import cassio
    from agno.agent import Agent
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.cassandra import Cassandra
    from cassandra.cluster import Cluster

    cluster = Cluster(["127.0.0.1"], port=9042)
    try:
        session = cluster.connect()
        session.execute(
            "CREATE KEYSPACE IF NOT EXISTS agno_knowledge "
            "WITH replication = {'class': 'SimpleStrategy', 'replication_factor': 1}"
        )
        cassio.init(session=session, keyspace="agno_knowledge")
        vector_db = Cassandra(
            table_name=f"menu_{uuid4().hex[:16]}",
            keyspace="agno_knowledge",
            session=session,
            embedder=OpenAIEmbedder(id="text-embedding-3-small", dimensions=1024),
        )
        try:
            knowledge = Knowledge(vector_db=vector_db)
            knowledge.insert(
                name="Menu", text_content="A cappuccino costs $3.50. A latte costs $4."
            )
            agent = Agent(model="openai:gpt-6.1-terra", knowledge=knowledge)
            agent.print_response(
                "Check the menu. How much for one latte and two cappuccinos?",
                stream=True,
            )
        finally:
            vector_db.drop()
    finally:
        cluster.shutdown()
