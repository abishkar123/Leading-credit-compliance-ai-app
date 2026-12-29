"""Validated request and response models for matching."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

RuleStatus = Literal["published", "not_published"]
RuleOperator = Literal["eq", "neq", "lt", "lte", "gt", "gte", "in", "not_in"]


def _as_decimal(value: object) -> Decimal:
    """Accept decimal strings and integers, but reject binary floats."""
    if isinstance(value, bool) or isinstance(value, float):
        raise ValueError(
            "Use a decimal string for monetary values; floating-point numbers are not accepted"
        )
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, (str, int)):
        try:
            result = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError("Value must be a valid decimal") from exc
    else:
        raise ValueError("Value must be a decimal string or integer")
    if not result.is_finite():
        raise ValueError("Value must be finite")
    return result


class SourceCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_file: str = Field(min_length=1)
    section_path: str = Field(min_length=1)
    page_start: int = Field(ge=1)
    effective_date: date


class CustomerProfile(BaseModel):
    """Extensible profile; lenders can add fields without changing the API schema."""

    model_config = ConfigDict(extra="allow", strict=True)

    @model_validator(mode="before")
    @classmethod
    def validate_extra_values(cls, values: object) -> object:
        if not isinstance(values, dict):
            return values
        checked: dict[str, object] = {}
        for key, value in values.items():
            if isinstance(value, float):
                raise ValueError(f"Profile field {key!r} must use a decimal string, not a float")
            if isinstance(value, bool) or isinstance(value, str) or value is None:
                checked[key] = value
            elif isinstance(value, int):
                checked[key] = Decimal(value)
            elif isinstance(value, Decimal):
                checked[key] = value
            else:
                raise ValueError(
                    f"Profile field {key!r} must be a string, boolean, decimal, or null"
                )
        return checked

    def values(self) -> dict[str, object]:
        return dict(self.model_extra or {})


class MatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: CustomerProfile


class RuleDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    field: str = Field(min_length=1)
    operator: RuleOperator
    status: RuleStatus
    value_type: Literal["decimal", "string", "boolean"] = "string"
    value: object | None = None
    source: SourceCitation

    @model_validator(mode="after")
    def validate_threshold(self) -> RuleDefinition:
        if self.status == "not_published":
            if self.value is not None:
                raise ValueError("A not_published rule must have a null value")
            return self
        if self.value is None:
            raise ValueError("A published rule must have a value")
        if isinstance(self.value, float):
            raise ValueError(
                "Rule thresholds must be decimal strings; floating-point numbers are forbidden"
            )
        values = self.value if self.operator in {"in", "not_in"} else [self.value]
        if self.operator in {"in", "not_in"} and (
            not isinstance(self.value, list) or not self.value
        ):
            raise ValueError("in/not_in rules require a non-empty list value")
        if any(not self._value_matches_type(value) for value in values):
            raise ValueError(f"Rule values must match value_type={self.value_type!r}")
        if self.operator in {"lt", "lte", "gt", "gte"} and self.value_type == "boolean":
            raise ValueError("Boolean values cannot use ordered comparisons")
        return self

    def _value_matches_type(self, value: object) -> bool:
        if self.value_type == "decimal":
            try:
                _as_decimal(value)
                return True
            except ValueError:
                return False
        if self.value_type == "string":
            return isinstance(value, str)
        return isinstance(value, bool)


class ProductDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    lender: str = Field(min_length=1)
    product: str = Field(min_length=1)
    rules_version: str = Field(min_length=1)
    rules: list[RuleDefinition] = Field(min_length=1)


class RuleOutcome(BaseModel):
    rule_id: str
    field: str
    status: Literal["pass", "fail", "unknown"]
    expected: object | None
    actual: object | None
    source: SourceCitation


class ProductMatch(BaseModel):
    product_id: str
    lender: str
    product: str
    rules_version: str
    status: Literal["eligible", "ineligible", "needs_review"]
    passed_rules: int
    failed_rules: int
    unknown_rules: int
    outcomes: list[RuleOutcome]


class MatchResponse(BaseModel):
    matches: list[ProductMatch]
    near_matches: list[ProductMatch]
    no_confident_match: bool
