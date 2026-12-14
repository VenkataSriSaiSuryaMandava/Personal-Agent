---
name: career-assessment
description: Assess selected resume and job evidence locally.
version: 1.0.0
---

## Objective
Assess selected resume and job evidence locally.

## Permitted tools
`career.match` through the reviewed private Career service.

## Authorization
A live Owner authorization remains mandatory for application requests.
Tool execution never grants external action permissions.

## Privacy
Only selected assessment inputs may enter the networkless worker.
No credentials, unrelated profile records or external provider access.

## Budgets
One tool call per bounded three-second MCP session.
Strict input and output limits apply.

## Failure handling
Reject malformed, unavailable or unverified responses.
No automatic retry or fallback.
