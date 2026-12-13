# B2 — Context and MCP, without RAG

> Historical checkpoint. See the [master handover](../MASTER_PROJECT_HANDOVER.md) for the activated local services, replacement provisioning and remaining limitations.


RAG, indexing, embeddings and vector infrastructure are deferred. Existing persistent memory workspace and conversation retention remain authoritative. No automatic memory injection or new database.

The reviewed conversation service now calls a separately executable, trusted stdio MCP context server. The host pins the 2025-11-25 handshake lifecycle, discovers one allowlisted tool and calls it using newline-framed JSON-RPC. The worker preserves every reviewed turn, compacts JSON, enforces the existing 16,000-byte text budget, and reports byte sizes (not model tokens). No private workspace records are read. Existing Owner permissions, reviewed public/synthetic content policy, quotas and provider execution remain authoritative. The host starts the known installed script with an empty environment, no arbitrary command, bounded concurrency and a finite IPC deadline; it checks the result against the reviewed input before the existing outbound gateway. A worker failure denies provider execution. Stdio is a process boundary, not a hostile-code sandbox; do not add untrusted scripts. The tool is not an external action and no model-selected tool execution is enabled. MCP compatibility is limited to the implemented handshake and tool methods; no general SDK or remote MCP transport is claimed.

The B1 inference overlay remains dormant until stop propagation, provisioning and provider execution gates are validated. No RAG, schema change, cloud or external integration is introduced. Independently deployed context/memory service and authorized tool execution remain future cutovers. Keep existing memory workspace and conversation data. Do not remove prototype resources until replacements are validated.
