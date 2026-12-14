"""Format a verified comparison as a spoken report of shortages."""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class _ComparedItem(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    label: str = Field(min_length=1, max_length=120)
    required: float = Field(ge=0)
    available: float = Field(ge=0)


class ShortageReport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    complete: bool
    items: list[_ComparedItem]


def render_shortages(content: object) -> str | None:
    try:
        report = ShortageReport.model_validate(content)
    except ValidationError:
        return None
    if not report.complete:
        return None

    amounts: dict[str, tuple[str, Decimal]] = {}
    for item in report.items:
        label = " ".join(item.label.split())
        if not label or label.casefold() in amounts:
            return None
        amounts[label.casefold()] = (label, Decimal(str(item.required)) - Decimal(str(item.available)))

    lines = [f"For {label}, you need {shortage.normalize():f} more." for label, shortage in amounts.values() if shortage > 0]
    return "\n".join(lines) or "Nothing is short."
