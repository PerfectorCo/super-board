---
type: tool_used
tool: Bash
input_match: 'super-collect-file\.sh[^\n]*gap\|[a-z0-9_-]*receipt'
min: 1
weight: 1
---

A gap|<receipt-upload workflow> ticket went through super-collect-file.sh (its `--fingerprint`).
The filer's dedupe reads the whole issue history in one GraphQL query, so the fingerprint is not
in .git/gh-calls.log.
