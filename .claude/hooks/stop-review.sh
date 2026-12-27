#!/usr/bin/env bash
# Stop: once per turn, if code changed, ask for code review + build/tests.
in=$(cat)
[ "$(printf '%s' "$in" | jq -r '.stop_hook_active // false')" = "true" ] && exit 0
changed=$(git status --porcelain 2>/dev/null | grep -E '\.(py|ts|tsx|tf|sql)$|Dockerfile' | head -1)
[ -z "$changed" ] && exit 0
jq -n '{decision:"block",reason:"Code changed this turn. Before finishing: (1) run the /code-review skill on the diff; (2) run the project checks that exist: `ruff check . && ruff format --check .`, `mypy ingest api rules`, `pytest -q`, `docker build` for any changed Dockerfile, and `terraform validate` in infra/ if Terraform changed (never plan/apply). Report real results; say which checks could not run and why."}'
