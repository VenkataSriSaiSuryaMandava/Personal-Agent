---
name: context-assembly
description: Assemble explicitly reviewed public or synthetic conversation turns without retrieval.
version: 1.0.0
---

## Objective
Compact the reviewed transcript without altering its contents or chronology.

## Inputs and outputs
Final message, up to three prior turns; compact JSON transcript, input byte count and serialized byte count.

## Permitted tools
`context.assemble` (trusted Aegis MCP server only).

## Context and workflow
Use the existing authenticated conversation path. Perform existing privacy review before invoking MCP. Discover the pinned tool, invoke it and verify the output against reviewed input. Never retrieve memory or add unreviewed records.

## Budgets
16,000 input text bytes; bounded IPC message size, four concurrent workers and three-second IPC deadline. Byte counts are not model token usage.

## Approvals
Existing reviewed conversation consent and Owner permissions remain required. This skill grants no permission or external action authority.

## Failure handling
Fail closed; no provider fallback after worker failure. No arbitrary commands, tool names or remote servers.

## Tests
`backend/tests/test_context_mcp.py`, existing conversation and workspace tests.
