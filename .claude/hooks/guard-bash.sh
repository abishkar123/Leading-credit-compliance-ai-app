#!/usr/bin/env bash
# PreToolUse(Bash): protect cloud account, lender PDFs and secrets.
cmd=$(jq -r '.tool_input.command // ""')

deny() { jq -n --arg r "$1" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:$r}}'; exit 0; }
ask()  { jq -n --arg r "$1" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"ask",permissionDecisionReason:$r}}'; exit 0; }

# Azure / AWS / Terraform: CLAUDE.md §14 requires confirmation before touching the account.
if printf '%s' "$cmd" | grep -Eq '(^|[;&|(`[:space:]])(aws|az|azd)[[:space:]]|terraform[[:space:]]+(apply|destroy|import|state)|ops/migrate'; then
  ask "Cloud (Azure/AWS)/Terraform/migration command: CLAUDE.md §14 requires explicit confirmation."
fi

# Claude attribution trailers in commits.
if printf '%s' "$cmd" | grep -Eq 'git[[:space:]]+commit' && printf '%s' "$cmd" | grep -Eiq 'co-authored-by:[[:space:]]*claude|generated with \[?claude'; then
  deny "Remove the Claude Co-Authored-By / 'Generated with Claude' line from the commit message."
fi

# Staging lender PDFs or secrets.
if printf '%s' "$cmd" | grep -Eq 'git[[:space:]]+add'; then
  if printf '%s' "$cmd" | grep -Eq '(pdfs/|\.pdf|(^|[[:space:]/])\.env([^a-zA-Z]|$)|\.pem|\.key)'; then
    deny "Refusing to stage PDFs, .env or key files (git-ignored by policy)."
  fi
  if printf '%s' "$cmd" | grep -Eq 'git[[:space:]]+add[^;&|]*[[:space:]](-f|--force)([[:space:]]|$)'; then
    deny "git add --force bypasses .gitignore (pdfs/, .env); not allowed."
  fi
fi

# Anything already staged that should not be committed.
if printf '%s' "$cmd" | grep -Eq 'git[[:space:]]+commit'; then
  bad=$(git diff --cached --name-only 2>/dev/null | grep -Ei '(^pdfs/|^data/pdfs/|\.pdf$|(^|/)\.env($|\.)|\.pem$|\.key$)' | grep -v '\.env\.example$')
  [ -n "$bad" ] && deny "Staged files must not be committed: $(printf '%s' "$bad" | tr '\n' ' ')"
fi
exit 0
