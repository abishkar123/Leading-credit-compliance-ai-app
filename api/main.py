"""FastAPI application for local deterministic matching."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status

from api.schemas import MatchRequest, MatchResponse
from api.search import Results, search
from rules.engine import match_products
from rules.repository import RuleRepositoryError, load_products


def _load_configured_products():
    rules_dir = os.getenv("RULES_DIR", "rules/data")
    try:
        return load_products(Path(rules_dir))
    except RuleRepositoryError as exc:
        raise RuntimeError(str(exc)) from exc


def _require_api_key(x_api_key: Annotated[str | None, Header()] = None) -> None:
    expected = os.getenv("API_KEY")
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="API_KEY is not configured",
        )
    if x_api_key is None or x_api_key != expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
            headers={"WWW-Authenticate": "ApiKey"},
        )


def create_app() -> FastAPI:
    app = FastAPI(
        title="Credit Compliance AI Backend",
        version="0.1.0",
        description="Deterministic product matching against versioned lender rules.",
    )

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/search", dependencies=[Depends(_require_api_key)])
    def policy_search(
        q: Annotated[str, Query(pattern=r"\S")],
        lender: str | None = None,
        doc_type: str | None = None,
        limit: Annotated[int, Query(ge=1, le=50)] = 10,
    ) -> Results:
        try:
            return search(q, lender, doc_type, limit)
        except Exception as exc:
            raise HTTPException(
                503, "Policy search unavailable", headers={"Retry-After": "10"}
            ) from exc

    @app.post(
        "/match",
        response_model=MatchResponse,
        tags=["matching"],
        dependencies=[Depends(_require_api_key)],
    )
    def match(request: MatchRequest) -> MatchResponse:
        products = _load_configured_products()
        try:
            matches, near_matches = match_products(products, request.profile.values())
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return MatchResponse(
            matches=matches,
            near_matches=near_matches,
            no_confident_match=not matches,
        )

    return app


app = create_app()
