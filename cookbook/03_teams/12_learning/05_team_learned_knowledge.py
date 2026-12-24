"""Save two operating practices and apply them in a fresh team session."""

from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.knowledge import Knowledge
from agno.learn import LearnedKnowledgeConfig, LearningMachine, LearningMode
from agno.team import Team


def main() -> None:
    from agno.vectordb.lancedb import LanceDb, SearchType

    with TemporaryDirectory() as directory:
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=directory,
                table_name="lessons",
                search_type=SearchType.hybrid,
            ),
        )
        sre = Agent(
            name="SRE Engineer",
            model="openai:gpt-6.1-terra",
            role="Review database reliability and past incidents.",
        )
        platform = Agent(
            name="Platform Engineer",
            model="openai:gpt-6.1-terra",
            role="Review Kubernetes deployment settings.",
        )
        team = Team(
            name="Platform Team",
            model="openai:gpt-6.1-terra",
            members=[sre, platform],
            db=InMemoryDb(),
            learning=LearningMachine(
                knowledge=knowledge,
                learned_knowledge=LearnedKnowledgeConfig(mode=LearningMode.AGENTIC),
            ),
            instructions="""\
Search the team's learnings before saving a new practice or reviewing a launch.
For a launch, give each engineer the relevant practices and combine their recommendations.
""",
            show_members_responses=True,
        )

        team.print_response(
            "Save this lesson from our database incident. Use PgBouncer and cap connections per service.",
            user_id="operator",
            session_id="incident",
            stream=True,
        )
        team.print_response(
            "Save our deployment practice. Set resource requests and limits for each Kubernetes container.",
            user_id="operator",
            session_id="deployment",
            stream=True,
        )
        print("Lessons available to the next session")
        team.learning_machine.learned_knowledge_store.print(
            query="database and Kubernetes"
        )
        team.print_response(
            "Use our saved practices to review a new PostgreSQL service running on Kubernetes.",
            user_id="operator",
            session_id="launch",
            stream=True,
        )


if __name__ == "__main__":
    main()
