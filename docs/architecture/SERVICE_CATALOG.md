# Service catalog
Each row is a proposed deployment boundary, not a running service. Coarse boundaries first; split only with a documented reason.
| Service | Owns | Existing extraction source |
|---|---|---|
| Identity/policy | Sessions, permissions, consent, approvals | security/, api/auth.py, storage/submission_approvals.py |
| API gateway | Client routing, request limits | main.py, frontend server routes |
| Orchestrator/workflows | Plans, durable runs, scheduling | services/agents/, storage/workflows.py |
| AI gateway | Provider calls, quotas, usage | models/, security/gateway.py, rate_limit.py |
| Context/memory | Scoped retrieval, provenance, budgets | storage/conversations.py, services/conversation.py |
| Skill/tool/MCP gateway | Versioned registry and invocation | services/agents/registry.py |
| Career | Applications, jobs, matching, master resume | api/career.py, api/discovery.py, storage/career.py, storage/discovery.py |
| Research | Public evidence and retrieval | services/job_fetcher.py, public_job_intelligence.py, company_intelligence.py |
| Documents | Application-specific versions and exports | storage/application_documents.py, frontend document modules |
| Integrations | OAuth and credential custody | New; preserve integration_guard.py |
| Communication | Email and outreach | New |
| Calendar | Events and interviews | New |
| Tasks | Tasks and reminders | Existing workspace foundation |
| Notifications | Delivery and deduplication | New |
| Audit | Sanitized execution records | Extract existing audit controls after inventory |
