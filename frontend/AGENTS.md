<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->

## Browser acceptance

- Navigate running local Aegis and exercise affected navigation, buttons, forms, filters and workflows using synthetic data. Inspect console errors and failed requests without recording sensitive payloads or headers.
- Verify dark and light modes, desktop and narrow layouts, including overflow, independent scrolling and alignment. Prefer structured snapshots when they suffice. Capture and evaluate sanitized screenshots for visual checks.
- Fix confirmed defects and repeat targeted checks. Add reusable end-to-end coverage where appropriate. Document blocked acceptance and distinguish browser results from unit and HTTP checks.
- Save sanitized evidence under `~/Downloads/Aegis_Test_Evidence/`. Keep API keys, passwords, reveal screens, session tokens, private resumes and private records out of screenshots, snapshots, logs and model context. Use a separate synthetic deployment for Owner and Guest credential workflows.

## Aegis development reports

At the end of every implementation batch, provide one consolidated, shareable report with these sections:

1. **Development objective** — What the batch was tasked with implementing.
2. **Implementation completed** — Functionality actually added, improved, or fixed.
3. **Source changes** — Files created, modified, or removed and the purpose of each significant change. Identify pre-existing work separately.
4. **Validation results** — Backend pass and fail counts, frontend lint and TypeScript, production build, live job retrieval, browser and end-to-end tests, and security and permission checks.
5. **Database and infrastructure** — Schema version, migrations, verified backups, Docker status, and any new dependencies.
6. **Known issues** — Unresolved defects, failed checks, limitations, and unverified functionality.
7. **Security and privacy** — Security-sensitive changes and potential risks.
8. **Git status** — Current branch, working-tree changes, and whether anything was committed or pushed.
9. **Next development checkpoint** — Remaining work in priority order.

Distinguish implementation from test evidence, running-service verification, and interactive browser verification. Report failures, retries, and checks that could not run accurately. Exclude credentials, private resumes, session tokens, and private database records. Write the report so it can be shared directly in the Aegis architecture and development planning conversation.
