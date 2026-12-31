"""Measure team construction while reusing an existing member."""

from agno.agent import Agent
from agno.eval.performance import PerformanceEval
from agno.team import Team

team_member = Agent(model="openai:gpt-6.1-terra")


def instantiate_team():
    return Team(model="openai:gpt-6.1-terra", members=[team_member])


instantiation_perf = PerformanceEval(
    name="Instantiation Performance Team",
    func=instantiate_team,
    num_iterations=10,
    warmup_runs=1,
    telemetry=False,
)

if __name__ == "__main__":
    instantiation_perf.run(print_summary=True)
