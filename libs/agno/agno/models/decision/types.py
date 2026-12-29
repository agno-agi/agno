from dataclasses import dataclass, field
from typing import Any, Dict, Generic, Iterator, List, Literal, Mapping, Optional, Type, TypeVar, Union

from pydantic import (
    BaseModel,
    Field,
    TypeAdapter,
    ValidationError,
    computed_field,
    field_validator,
    model_validator,
)
from typing_extensions import Annotated

from agno.metrics import MessageMetrics
from agno.utils.log import log_warning


def _to_described(value: Any, kind: str) -> Any:
    """Normalize a list of names into a name -> description mapping, rejecting duplicates."""
    if isinstance(value, (list, tuple)):
        if len(set(value)) != len(value):
            raise ValueError(f"{kind} must be unique")
        return {name: None for name in value}
    return value


class _InertWhenAnnotated:
    """Lets a question instance sit in `Annotated[...]` metadata without pydantic using it as the field's schema.

    Pydantic builds a field's schema from any metadata object that has `__get_pydantic_core_schema__`, and a model
    instance inherits it from its class. Instances pass the field's own type through; the class keeps BaseModel's.
    """

    def __get__(self, obj: Any, objtype: Any = None) -> Any:
        if obj is None:
            return BaseModel.__dict__["__get_pydantic_core_schema__"].__get__(objtype, objtype)
        return lambda source, handler: handler(source)


class QuestionBase(BaseModel):
    # Hashable so a question can sit inside Optional[Annotated[..., question]]
    def __hash__(self) -> int:
        return hash((type(self).__name__, self.model_dump_json()))


def _check_probability(value: float, what: str) -> None:
    if not 0 <= value <= 1:
        raise ValueError(f"{what} {value} is not between 0 and 1")


class BinaryQuestion(QuestionBase):
    """Fields shared by Noul and Predicate. Every provider accepts both."""

    instructions: Optional[str] = None
    yes: Optional[str] = Field(default=None, description="What a yes means")
    no: Optional[str] = Field(default=None, description="What a no means")
    threshold: float = Field(default=0.5, gt=0, lt=1, description="Probability at or above which the answer is yes")

    __get_pydantic_core_schema__ = _InertWhenAnnotated()  # type: ignore[assignment]

    @model_validator(mode="after")
    def _check_criteria(self) -> "BinaryQuestion":
        if (self.yes is None) != (self.no is None):
            raise ValueError(f"{type(self).__name__} needs both `yes` and `no`, or neither")
        return self

    def answer(self, probability: float, confidence: Optional[float] = None) -> "BinaryAnswer":
        _check_probability(probability, "probability")
        return BinaryAnswer(probability=probability, value=probability >= self.threshold, confidence=confidence)


class Noul(BinaryQuestion):
    """A yes/no question, in TypeSafe's terms. Same as Predicate."""

    type: Literal["noul"] = "noul"


class Predicate(BinaryQuestion):
    """A statement to check as true or false, in OpenAI's terms. Same as Noul."""

    type: Literal["predicate"] = "predicate"


class Choice(QuestionBase):
    """Pick one of a fixed set of options. Options map each value to an optional description."""

    type: Literal["choice"] = "choice"
    instructions: Optional[str] = None
    options: Optional[Dict[str, Optional[str]]] = None

    __get_pydantic_core_schema__ = _InertWhenAnnotated()  # type: ignore[assignment]

    @field_validator("options", mode="before")
    @classmethod
    def _normalize_options(cls, value: Any) -> Any:
        return _to_described(value, "Choice options")

    @field_validator("options")
    @classmethod
    def _check_options(cls, value: Optional[Dict[str, Optional[str]]]) -> Optional[Dict[str, Optional[str]]]:
        if value is not None and len(value) < 2:
            raise ValueError("Choice needs at least 2 options")
        return value


class Score(QuestionBase):
    """Rate on an ordered scale. Levels map each label to an optional description, lowest first."""

    type: Literal["score"] = "score"
    instructions: Optional[str] = None
    levels: Optional[Dict[str, Optional[str]]] = None

    __get_pydantic_core_schema__ = _InertWhenAnnotated()  # type: ignore[assignment]

    @field_validator("levels", mode="before")
    @classmethod
    def _normalize_levels(cls, value: Any) -> Any:
        return _to_described(value, "Score levels")

    @field_validator("levels")
    @classmethod
    def _check_levels(cls, value: Optional[Dict[str, Optional[str]]]) -> Optional[Dict[str, Optional[str]]]:
        if value is not None and not 2 <= len(value) <= 10:
            raise ValueError("Score needs between 2 and 10 levels")
        return value


Question = Annotated[Union[Noul, Predicate, Choice, Score], Field(discriminator="type")]


_CONFIDENCE = "As reported by the provider. Each provider computes it differently, so compare `probability` instead"


class BinaryAnswer(BaseModel):
    """The answer to a Noul or a Predicate question."""

    type: Literal["binary"] = "binary"
    probability: float
    value: bool
    confidence: Optional[float] = Field(default=None, description=_CONFIDENCE)


class ChoiceAnswer(BaseModel):
    type: Literal["choice"] = "choice"
    value: str
    probabilities: Dict[str, float]
    confidence: Optional[float] = Field(default=None, description=_CONFIDENCE)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def probability(self) -> float:
        """Probability of the chosen option. Means the same on every provider."""
        return self.probabilities[self.value]


class ScoreAnswer(BaseModel):
    type: Literal["score"] = "score"
    value: float = Field(description="Probability-weighted level index")
    level: int = Field(description="Index of the most likely level")
    label: str = Field(description="Label of the most likely level")
    probabilities: Dict[str, float] = Field(description="Probability per level label")
    confidence: Optional[float] = Field(default=None, description=_CONFIDENCE)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def probability(self) -> float:
        """Probability of the most likely level. Means the same on every provider."""
        return self.probabilities[self.label]


class RefusalAnswer(BaseModel):
    """The provider declined to answer this question."""

    type: Literal["refusal"] = "refusal"
    value: None = None


# Providers round probabilities, so a near tie may name either option
_TIE_TOLERANCE = 0.011


def choice_answer(
    question: Choice, value: Any, probabilities: Mapping[str, float], confidence: Optional[float] = None
) -> ChoiceAnswer:
    """Build a ChoiceAnswer, raising ValueError when it does not match the question's options."""
    options = set(question.options or {})
    if value not in options:
        raise ValueError(f"choice {value!r} is not one of the options {sorted(options)}")
    if set(probabilities) != options:
        raise ValueError(f"probabilities are keyed by {sorted(probabilities)}, expected {sorted(options)}")
    for option, probability in probabilities.items():
        _check_probability(probability, f"probability of {option!r}")
    likeliest = max(probabilities, key=lambda option: probabilities[option])
    if probabilities[value] < probabilities[likeliest] - _TIE_TOLERANCE:
        raise ValueError(f"choice {value!r} is not the most likely option, {likeliest!r} is")
    return ChoiceAnswer(value=value, probabilities=dict(probabilities), confidence=confidence)


def score_answer(
    question: Score, score: float, probabilities: Mapping[int, float], confidence: Optional[float] = None
) -> ScoreAnswer:
    """Build a ScoreAnswer from per-level-index probabilities, raising ValueError when a level is missing or extra."""
    labels = list(question.levels or {})
    if set(probabilities) != set(range(len(labels))):
        raise ValueError(
            f"probabilities are keyed by {sorted(probabilities)}, expected level indices 0-{len(labels) - 1}"
        )
    for index, probability in probabilities.items():
        _check_probability(probability, f"probability of level {index}")
    if not 0 <= score <= len(labels) - 1:
        raise ValueError(f"score {score} is outside the level range 0-{len(labels) - 1}")
    level = max(range(len(labels)), key=lambda i: probabilities[i])
    return ScoreAnswer(
        value=score,
        level=level,
        label=labels[level],
        probabilities={label: probabilities[i] for i, label in enumerate(labels)},
        confidence=confidence,
    )


Answer = Annotated[Union[BinaryAnswer, ChoiceAnswer, ScoreAnswer, RefusalAnswer], Field(discriminator="type")]

State = Union[str, Dict[str, Any], List[str]]

_answer_adapter: TypeAdapter = TypeAdapter(Answer)


def answers_to_dict(answers: Mapping[str, Any]) -> Dict[str, Any]:
    """Serialize answers for storage; values that are already dicts pass through."""
    return {name: a.model_dump() if isinstance(a, BaseModel) else a for name, a in answers.items()}


def answers_from_dict(data: Mapping[str, Any]) -> Dict[str, Any]:
    """Rebuild typed answers from `answers_to_dict` output. An answer that cannot be rebuilt is kept as stored."""
    answers: Dict[str, Any] = {}
    for name, answer in data.items():
        if isinstance(answer, BaseModel):
            answers[name] = answer
            continue
        try:
            answers[name] = _answer_adapter.validate_python(answer)
        except ValidationError:
            log_warning(f"Stored decision answer '{name}' has an unknown shape and is kept as raw data")
            answers[name] = answer
    return answers


GivenAnswer = Union[BinaryAnswer, ChoiceAnswer, ScoreAnswer]
AnyAnswer = Union[BinaryAnswer, ChoiceAnswer, ScoreAnswer, RefusalAnswer]

OutputT = TypeVar("OutputT")
# GivenAnswer unless the call allowed refusals, so `.probability` type-checks without a refusal check
AnswerT_co = TypeVar("AnswerT_co", covariant=True)


@dataclass
class DecisionResult(Mapping[str, Any], Generic[OutputT, AnswerT_co]):
    """Answers keyed by question name. Reads like a dict: result["urgent"].probability.

    `output` is the filled schema instance when `decide()` was given a schema, and None otherwise.
    """

    answers: Dict[str, AnswerT_co]  # type: ignore[misc]
    model: Optional[str] = None
    metrics: Optional[MessageMetrics] = None
    raw: Optional[Dict[str, Any]] = field(default=None, repr=False)
    output: OutputT = None  # type: ignore[assignment]

    def __getitem__(self, name: str) -> AnswerT_co:
        return self.answers[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self.answers)

    def __len__(self) -> int:
        return len(self.answers)

    def to_dict(self) -> Dict[str, Any]:
        """A JSON-serializable dict of the answers, model, metrics and schema output."""
        return {
            "answers": answers_to_dict(self.answers),
            "model": self.model,
            "metrics": self.metrics.to_dict() if self.metrics is not None else None,
            "output": self.output.model_dump(mode="json") if isinstance(self.output, BaseModel) else None,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], schema: Optional[Type[BaseModel]] = None) -> "DecisionResult[Any, Any]":
        """Rebuild a result, with typed answers, from `to_dict` output. Pass the schema to rebuild `output` too."""
        from agno.models.decision.schema import build_output

        metrics = data.get("metrics")
        answers = answers_from_dict(data.get("answers") or {})
        return DecisionResult(
            answers=answers,
            model=data.get("model"),
            metrics=MessageMetrics.from_dict(metrics) if metrics is not None else None,
            # Rebuilt from the answers, the same way decide() built it, so aliases and strict fields work
            output=build_output(schema, answers) if schema is not None else None,
        )
