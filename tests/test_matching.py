from datetime import date
from decimal import Decimal

import pytest

from api.schemas import ProductDefinition
from rules.engine import evaluate_product, match_products
from rules.repository import load_products


def _product(
    *,
    max_lvr: str | None = "0.80",
    lvr_status: str = "published",
) -> ProductDefinition:
    return ProductDefinition.model_validate(
        {
            "id": "test-product",
            "lender": "Synthetic Test Lender",
            "product": "Synthetic Home Loan",
            "rules_version": "test-v1",
            "rules": [
                {
                    "id": "max-lvr",
                    "field": "lvr",
                    "operator": "lte",
                    "status": lvr_status,
                    "value_type": "decimal",
                    "value": max_lvr,
                    "source": {
                        "source_file": "test_matching.py (synthetic fixture)",
                        "section_path": "Test / LVR",
                        "page_start": 1,
                        "effective_date": "2026-01-01",
                    },
                }
            ],
        }
    )


def test_published_rule_passes_with_decimal_precision() -> None:
    result = evaluate_product(_product(), {"lvr": Decimal("0.799999999")})
    assert result.status == "eligible"
    assert result.passed_rules == 1
    assert result.outcomes[0].source.effective_date == date(2026, 1, 1)


def test_published_rule_failure_is_ineligible_near_match() -> None:
    matches, near_matches = match_products([_product()], {"lvr": Decimal("0.81")})
    assert matches == []
    assert len(near_matches) == 1
    assert near_matches[0].status == "ineligible"
    assert near_matches[0].failed_rules == 1


def test_unpublished_threshold_needs_review_instead_of_guessing() -> None:
    product = _product(max_lvr=None, lvr_status="not_published")
    result = evaluate_product(product, {"lvr": Decimal("0.5")})
    assert result.status == "needs_review"
    assert result.unknown_rules == 1
    assert result.outcomes[0].expected is None


def test_missing_profile_field_needs_review() -> None:
    result = evaluate_product(_product(), {})
    assert result.status == "needs_review"
    assert result.outcomes[0].status == "unknown"


def test_rule_dataset_loads_synthetic_fixture() -> None:
    products = load_products("rules/data")
    assert len(products) == 1
    assert products[0].lender == "Synthetic Test Lender"


@pytest.mark.parametrize("raw", [0.8, 0.799999999])
def test_float_profile_values_are_rejected(raw: float) -> None:
    from api.schemas import CustomerProfile

    with pytest.raises(ValueError, match="decimal string"):
        CustomerProfile.model_validate({"lvr": raw})
