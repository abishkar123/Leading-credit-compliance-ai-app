"""Load versioned JSON product rules from a local directory."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from api.schemas import ProductDefinition


class RuleRepositoryError(RuntimeError):
    """Raised when configured rule data cannot be loaded safely."""


def load_products(directory: str | Path) -> list[ProductDefinition]:
    root = Path(directory)
    if not root.is_dir():
        raise RuleRepositoryError(f"Rules directory does not exist: {root}")

    products: list[ProductDefinition] = []
    seen_ids: set[str] = set()
    for path in sorted(root.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            product = ProductDefinition.model_validate(raw)
        except (json.JSONDecodeError, OSError, ValidationError) as exc:
            raise RuleRepositoryError(f"Invalid rules file {path}: {exc}") from exc
        if product.id in seen_ids:
            raise RuleRepositoryError(f"Duplicate product id {product.id!r} in {path}")
        seen_ids.add(product.id)
        products.append(product)
    return products
