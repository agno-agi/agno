from typing import TYPE_CHECKING

from agno.eval.base import BaseEval

if TYPE_CHECKING:
    from agno.eval._observations import RetrievalExpectation as RetrievalExpectation
    from agno.eval.accuracy import AccuracyAgentResponse, AccuracyEval, AccuracyEvaluation, AccuracyResult
    from agno.eval.agent_as_judge import AgentAsJudgeEval, AgentAsJudgeEvaluation, AgentAsJudgeResult
    from agno.eval.comparison import SuiteComparison
    from agno.eval.performance import PerformanceEval, PerformanceResult
    from agno.eval.reliability import ReliabilityEval, ReliabilityResult
    from agno.eval.repeat import RepeatedResult
    from agno.eval.runner import EvaluationResults, arun_evals, run_evals
    from agno.eval.search import SearchCase, SearchCaseResult, SearchEval, SearchEvalResult
    from agno.eval.suite import (
        Case,
        CaseResult,
        EvalSuite,
        JudgeMode,
        ScorerResult,
        SuiteResult,
        acli,
        arun_cases,
        cli,
        run_cases,
    )

__all__ = [
    "AccuracyAgentResponse",
    "AccuracyEvaluation",
    "AccuracyResult",
    "AccuracyEval",
    "AgentAsJudgeEval",
    "AgentAsJudgeEvaluation",
    "AgentAsJudgeResult",
    "BaseEval",
    "EvaluationResults",
    "RepeatedResult",
    "run_evals",
    "arun_evals",
    "Case",
    "CaseResult",
    "EvalSuite",
    "JudgeMode",
    "PerformanceEval",
    "PerformanceResult",
    "RetrievalExpectation",
    "ReliabilityEval",
    "ReliabilityResult",
    "SearchCase",
    "SearchCaseResult",
    "SearchEval",
    "SearchEvalResult",
    "SuiteResult",
    "SuiteComparison",
    "ScorerResult",
    "acli",
    "arun_cases",
    "cli",
    "run_cases",
]


def __getattr__(name: str):
    """Lazy import for eval implementations to avoid circular imports with Agent."""
    if name == "RetrievalExpectation":
        from agno.eval._observations import RetrievalExpectation

        return RetrievalExpectation
    if name == "RepeatedResult":
        from agno.eval.repeat import RepeatedResult

        return RepeatedResult
    if name == "SuiteComparison":
        from agno.eval.comparison import SuiteComparison

        return SuiteComparison
    if name in ("AccuracyAgentResponse", "AccuracyEval", "AccuracyEvaluation", "AccuracyResult"):
        from agno.eval import accuracy

        return getattr(accuracy, name)
    elif name in ("AgentAsJudgeEval", "AgentAsJudgeEvaluation", "AgentAsJudgeResult"):
        from agno.eval import agent_as_judge

        return getattr(agent_as_judge, name)
    elif name in ("PerformanceEval", "PerformanceResult"):
        from agno.eval import performance

        return getattr(performance, name)
    elif name in ("ReliabilityEval", "ReliabilityResult"):
        from agno.eval import reliability

        return getattr(reliability, name)
    elif name in ("EvaluationResults", "run_evals", "arun_evals"):
        from agno.eval import runner

        return getattr(runner, name)
    elif name in ("SearchCase", "SearchCaseResult", "SearchEval", "SearchEvalResult"):
        from agno.eval import search

        return getattr(search, name)
    elif name in (
        "Case",
        "CaseResult",
        "EvalSuite",
        "JudgeMode",
        "SuiteResult",
        "ScorerResult",
        "arun_cases",
        "run_cases",
        "cli",
        "acli",
    ):
        from agno.eval import suite

        return getattr(suite, name)
    raise AttributeError(f"module '{__name__}' has no attribute '{name}'")
