"""Pipeline step inventory and dependency rules."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    name: str
    dependencies: tuple[str, ...]


STEPS = (
    Step("ingestion", ()),
    Step("raw_snapshot", ("ingestion",)),
    Step("bronze", ("raw_snapshot",)),
    Step("silver", ("bronze",)),
    Step("data_quality", ("silver",)),
    Step("gold", ("data_quality",)),
    Step("publish", ("gold",)),
)
STEP_NAMES = tuple(step.name for step in STEPS)
STATUSES = ("CREATED", "RUNNING", "SUCCEEDED", "FAILED", "SKIPPED")


def selected_steps(*, from_step: str | None = None,
                   only_step: str | None = None) -> list[str]:
    if from_step and only_step:
        raise ValueError("--from-step and --only-step are mutually exclusive")
    if only_step:
        if only_step not in STEP_NAMES:
            raise ValueError(f"unknown step: {only_step}")
        return [only_step]
    if from_step and from_step not in STEP_NAMES:
        raise ValueError(f"unknown step: {from_step}")
    start = STEP_NAMES.index(from_step) if from_step else 0
    return list(STEP_NAMES[start:])
