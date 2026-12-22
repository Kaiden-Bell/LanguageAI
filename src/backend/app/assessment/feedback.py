"""The one shape of a graded answer.

Every grader (the language model, the code checks, speaking, a skip) produces an ItemFeedback, it is
what assessment_items.feedback_json stores, and every reader loads it back through the same model.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError, ValidationInfo, model_validator

Outcome = Literal["HIT", "PARTIAL", "MISS"]
MAX_FEEDBACK_CHARS = 600


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concept_token: str
    outcome: Outcome
    issue: str


class _Graded(BaseModel):
    model_config = ConfigDict(extra="forbid")

    feedback: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    evidence: list[Evidence]


class ItemFeedback(_Graded):
    answer: str | None = None  # the expected answer; None when the model graded a free sentence
    speech: dict | None = None  # measurements of a recorded answer (practice/speaking.py)
    skipped: bool = False  # a skipped speaking question, which has no evidence

    @property
    def outcome(self) -> Outcome | None:
        """The worst outcome over the target concepts. None without evidence: skipped, so not scored."""
        found = {e.outcome for e in self.evidence}
        return next((o for o in ("MISS", "PARTIAL", "HIT") if o in found), None)

    @property
    def correct(self) -> bool:
        return self.outcome == "HIT"

    def to_json(self) -> str:
        return self.model_dump_json(exclude_defaults=True)


class ModelReply(_Graded):
    """What the language model may return: exactly one evidence record per target concept.

    Validate with context={"concepts": [...]}, the item's targets.
    """

    @model_validator(mode="after")
    def _exactly_the_targets(self, info: ValidationInfo) -> "ModelReply":
        concepts = info.context["concepts"]
        records = {e.concept_token: e for e in self.evidence}
        if unknown := [t for t in records if t not in concepts]:
            raise ValueError(f"unknown concepts {unknown}")
        if len(records) != len(self.evidence):
            raise ValueError("duplicate concepts")
        if missing := [c for c in concepts if c not in records]:
            raise ValueError(f"missing concepts {missing}")
        self.evidence = [records[c] for c in concepts]
        self.feedback = self.feedback[:MAX_FEEDBACK_CHARS]
        return self


def reply_schema(concepts: list[str]) -> dict:
    """ModelReply as the JSON schema that constrains the model, limited to this item's concepts."""
    schema = ModelReply.model_json_schema()
    evidence = schema.pop("$defs")["Evidence"]  # inlined, so the schema needs no $ref support
    evidence["properties"]["concept_token"]["enum"] = concepts
    schema["properties"]["evidence"]["items"] = evidence
    return schema


def describe(exc: ValidationError) -> str:
    """The first few problems in one line, to tell the model what to fix."""
    problems = exc.errors(include_url=False, include_input=False, include_context=False)[:3]
    return "; ".join(": ".join(filter(None, (".".join(map(str, p["loc"])), p["msg"]))) for p in problems)
