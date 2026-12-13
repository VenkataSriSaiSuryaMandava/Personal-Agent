---
name: assistant-planning
description: Prepare a registered workflow execution plan.
version: 1.0.0
---

## Objective
Validate registered workflow and capability metadata.

## Permitted tools
`assistant.plan` through the trusted local Assistant service.

## Inputs
Workflow type, capability name and integer version.

## Outputs
A deterministic execution plan.

## Authorization
Planning never grants execution permission.
Owner backend permission checks remain mandatory.

## Privacy
No credentials, private records, user IDs or prompts.

## Budgets
One tool call within a three-second MCP session deadline.

## Failure handling
Reject malformed arguments, unknown capabilities,
changed versions and unavailable workers.
No automatic retry or fallback.
