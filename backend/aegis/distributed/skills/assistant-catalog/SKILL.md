---
name: assistant-catalog
description: Discover reviewed Assistant capabilities.
version: 1.0.0
---

## Objective
Return the reviewed capability registry.

## Permitted tools
`assistant.catalog` through the trusted local Assistant service.

## Inputs
An empty argument object.

## Outputs
Capability names, versions and execution restrictions.

## Authorization
Discovery grants no execution permission.

## Privacy
No private records or credentials.

## Budgets
One tool call within a three-second MCP session deadline.

## Failure handling
Reject unexpected arguments and unreviewed tools.
