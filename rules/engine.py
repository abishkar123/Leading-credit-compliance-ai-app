"""Pure deterministic evaluation of customer profiles against lender rules."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from api.schemas import (
    ProductDefinition,
    ProductMatch,
    RuleDefinition,
    RuleOutcome,
    _as_decimal,
)


def _normalise_threshold(rule: RuleDefinition) -> object | None:
    value = rule.value
    if value is None:
        return None
    if rule.value_type == "decimal":
        if isinstance(value, list):
            return [_as_decimal(item) for item in value]
        return _as_decimal(value)
    if isinstance(value, (str, int, Decimal, bool)):
        return value
    if isinstance(value, list):
        return value
    raise ValueError(f"Rule {rule.id} has an unsupported threshold type")


def _compare(actual: object, operator: str, expected: object) -> bool:
    if operator in {"in", "not_in"}:
        if not isinstance(expected, list):
            raise ValueError(f"Operator {operator!r} requires a list threshold")
        result = actual in expected
        return result if operator == "in" else not result

    if operator in {"eq", "neq"}:
        result = actual == expected
        return result if operator == "eq" else not result

    if isinstance(actual, bool) or isinstance(expected, bool):
        raise ValueError("Boolean values cannot be used with ordered comparisons")
    if isinstance(actual, (Decimal, int)) and isinstance(expected, (Decimal, int)):
        left, right = Decimal(actual), Decimal(expected)
    elif isinstance(actual, str) and isinstance(expected, str):
        left, right = actual, expected
    else:
        raise ValueError("Ordered comparison values must both be decimal or both be strings")

    if operator == "lt":
        return left < right
    if operator == "lte":
        return left <= right
    if operator == "gt":
        return left > right
    if operator == "gte":
        return left >= right
    raise ValueError(f"Unsupported operator: {operator}")


def evaluate_rule(rule: RuleDefinition, profile: dict[str, object]) -> RuleOutcome:
    actual = profile.get(rule.field)
    expected = _normalise_threshold(rule)

    if rule.status == "not_published" or rule.value is None or actual is None:
        result = "unknown"
    else:
        if rule.value_type == "decimal":
            actual = _as_decimal(actual)
        result = "pass" if _compare(actual, rule.operator, expected) else "fail"

    return RuleOutcome(
        rule_id=rule.id,
        field=rule.field,
        status=result,
        expected=expected,
        actual=actual,
        source=rule.source,
    )


def evaluate_product(product: ProductDefinition, profile: dict[str, object]) -> ProductMatch:
    outcomes = [evaluate_rule(rule, profile) for rule in product.rules]
    passed = sum(outcome.status == "pass" for outcome in outcomes)
    failed = sum(outcome.status == "fail" for outcome in outcomes)
    unknown = sum(outcome.status == "unknown" for outcome in outcomes)
    status = "ineligible" if failed else "needs_review" if unknown else "eligible"
    return ProductMatch(
        product_id=product.id,
        lender=product.lender,
        product=product.product,
        rules_version=product.rules_version,
        status=status,
        passed_rules=passed,
        failed_rules=failed,
        unknown_rules=unknown,
        outcomes=outcomes,
    )


def match_products(
    products: Iterable[ProductDefinition], profile: dict[str, object]
) -> tuple[list[ProductMatch], list[ProductMatch]]:
    """Return all eligible products and near matches in stable deterministic order."""
    evaluated = [evaluate_product(product, profile) for product in products]
    evaluated.sort(
        key=lambda result: (
            result.failed_rules,
            result.unknown_rules,
            -result.passed_rules,
            result.lender.casefold(),
            result.product_id,
        )
    )
    matches = [result for result in evaluated if result.status == "eligible"]
    near_matches = [result for result in evaluated if result.status != "eligible"]
    return matches, near_matches
