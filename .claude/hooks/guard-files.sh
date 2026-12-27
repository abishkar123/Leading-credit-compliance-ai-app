#!/usr/bin/env bash
# PreToolUse(Write|Edit|NotebookEdit): block writes to secret files.
f=$(jq -r '.tool_input.file_path // .tool_input.notebook_path // ""')
case "$(basename "$f")" in
  .env.example|.env.sample) exit 0 ;;
  .env|.env.*|*.pem|*.key)
    jq -n --arg r "Blocked: $f is a secrets file. Put config in Lambda env vars / local shell, not files in the repo." \
      '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:$r}}' ;;
esac
exit 0
