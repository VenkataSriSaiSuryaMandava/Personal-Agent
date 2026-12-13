---
name: memory-context
description: Prepare a selected active memory revision for local Owner review.
version: 1.0.0
---

## Objective
Build a minimal local context without provider disclosure.

## Inputs and outputs
One Owner memory ID and revision. Return title, detail and notes for preview. Persist only budget metrics in workflow results.

## Permitted tools
`context.assemble` through the trusted context server.

## Context and workflow
Resolve the exact active revision for the authenticated Owner. Exclude references and unrelated fields. Verify the transcript and recheck the revision before returning.

## Budgets
One tool call, 4,000 characters, 16,000 input bytes and three seconds for IPC.

## Approvals
Explicit selection only. No Guest, provider or external action.

## Failure handling
Reject stale, missing, oversized or archived selections. Never truncate or retry.

## Tests
backend/tests/test_connected_context.py
