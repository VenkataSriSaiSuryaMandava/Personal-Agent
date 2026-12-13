---
name: service-health
description: Inspect isolated A1 service liveness.
version: 0.1.0
---
# Objective
Check runtime liveness without enabling execution.
# Inputs
Service name from reviewed manifest.
# Outputs
Liveness and blocked readiness.
# Permitted tools
None registered yet; operator uses local Docker health checks.
# Context
Public service metadata only.
# Workflow
Inspect health; distinguish liveness from readiness.
# Budgets
No AI calls.
# Approvals
No external actions permitted.
# Failure handling
Report unavailable service; never bypass readiness.
# Tests
Verify health 200, readiness 503 and POST 403.
