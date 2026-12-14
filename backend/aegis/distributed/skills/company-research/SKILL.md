---
name: company-research
description: Summarize cached company hiring evidence.
version: 1.0.0
---

## Objective
Summarize cached company hiring evidence.

## Permitted tools
`research.company_summary` through the reviewed local Research service.

## Authorization
Owner backend retains permission and persistence authority.
No external execution permission is granted.

## Evidence
Preserve configured-source provenance and freshness.
Cached job-board counts are not verified company-wide vacancies.
Do not infer employer identity or financial stability.

## Privacy
Bounded aggregate metadata only.
No credentials or private database access.

## Budgets
One tool call within a three-second MCP session.

## Failure handling
Reject malformed or unverified responses.
No automatic retry or fallback.
