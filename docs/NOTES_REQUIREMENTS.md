# Aegis AI — Intelligent Notes Requirements

Status: Functional requirements finalized
Target: v0.5.0 Connected Personal Agent
Date: December 25, 2026
Baseline: 949cbba11ebcdf8d2133e9e605ae68c05fd0cd8c

## 1. Product objective

Transform Notes into a conversational personal memory
and intelligence system shared across Aegis.

The system must understand, remember, categorize,
connect, retrieve and act on authorized information.

## 2. Navigation and visual design

- Sidebar workspace name: Notes.
- No redundant Notes heading inside the workspace.
- Three sections: Capture, Recall, Explore.
- Preserve pinned navigation and fixed headers.
- Apple Intelligence-inspired multicolor accents.
- Neutral surfaces and synchronized dark/light modes.
- Professional, minimal, responsive interface.
- Remove Finder-style folders.
- Avoid redundant panels and explanatory text.
- Voice functionality deferred entirely.

## 3. Capture

- Genuine LLM-powered conversational intelligence.
- Understand natural language and incomplete sentences.
- Correct obvious spelling and formatting mistakes.
- Resolve dates using current time and timezone.
- Ask follow-up questions when genuinely uncertain.
- Offer interactive multiple-choice answers when useful.
- Automatically save clear information.
- Do not require confirmation for every memory.
- Support explicit conversational save commands.
- Support persistent and new conversations.
- Extract multiple independent memories from one input.
- Link memories originating from the same conversation.
- Identify implied deadlines, tasks, goals and events.
- Generate meaningful titles and summaries.
- Preserve original user input.
- Detect duplicate memories.
- Automatically apply clear corrections.
- Ask when intended corrections are ambiguous.
- Maintain version history and undo.
- Preserve drafts through failures and outages.
- Never fabricate missing information.

## 4. Recall

- Genuine multi-turn conversational AI.
- Retrieve relevant authorized personal memories.
- Understand semantic meaning rather than keywords alone.
- Reason across dates, tasks, people and relationships.
- Answer questions about interviews and deadlines.
- Support priorities and proactive recommendations.
- Detect scheduling conflicts.
- Retrieve authorized cross-workspace information.
- Reference underlying memories in answers.
- Allow opening referenced memories.
- Distinguish facts from suggestions.
- Clearly identify missing or uncertain information.
- Never invent memories or successful actions.

## 5. Explore

- Automatically generated categories.
- Reuse appropriate existing categories.
- Create new categories when no suitable category exists.
- No fixed category count or hardcoded taxonomy.
- Avoid redundant variations of category names.
- One primary category per memory.
- Multiple relevant tags per memory.
- Searchable memory cards.
- Compact list view.
- Card/list view switch.
- Chronological and category-grouped views.
- Search, filtering and sorting.
- Open individual memory details.
- Edit, pin, archive and delete memories.
- Rename and merge categories.
- Preserve version history and undo.
- Preserve links between related memories.
- Structured memory export.
- No folder-based navigation.

## 6. Shared memory architecture

- One authoritative memory service across Aegis.
- Available to authorized Assistant, Career, Calendar,
  Tasks and workflow services.
- Avoid separate duplicate memory databases.
- Preserve existing SQLite data and records.
- Use validated structured extraction.
- Treat model outputs as untrusted data.
- Enforce all permissions in backend services.
- Retrieve relevant context rather than entire databases.
- Preserve provenance and source references.
- Maintain strict Owner and Guest isolation.
- Support conversation and memory lifecycle controls.

## 7. Calendar and automation

- Recognize calendar events from conversational input.
- Automatically create clear events within explicitly
  authorized and enforceable Owner permissions.
- Detect overlapping events.
- Ask before creating conflicting events.
- Clarify missing essential calendar information.
- Suggest reminders for deadlines.
- Recognize completed tasks and past events.
- Synchronize clear corrections with linked events.
- Prevent duplicate events and repeated actions.
- Support scheduled proactive assistance.
- Maintain visible action history and audit controls.
- Preserve emergency-stop and approval enforcement.

## 8. Notifications

- In-app notifications first.
- Consider authorized email notifications.
- External notification channels require authorization.
- Include upcoming commitments and deadlines.
- Identify scheduling conflicts and priorities.
- Support notification preferences and quiet hours.
- Avoid repetitive or excessive notifications.

## 9. Gemini and privacy

- Owner wants complete conversational understanding.
- Retain existing free Gemini API configuration.
- Preserve reviewed Gemini quota: 15 RPM / 500 RPD.
- Preserve shared fallback quota: 3 RPM / 30 RPD.
- Preserve prompt size and security controls.
- Existing provider policy permits public/synthetic data.
- Private cloud inference remains an architecture blocker.
- Evaluate provider-compliant private processing.
- Evaluate local private inference without installation
  or infrastructure changes until approved.
- No silent billing enablement.
- No credentials or security tokens sent to AI.
- No unrelated private database contents transmitted.
- Develop and validate using synthetic data where needed.
- Do not weaken the current privacy enforcement.

## 10. Data protection and recovery

- Preserve all existing Notes data.
- Verify backups before migrations.
- Test migrations on isolated copies.
- Support transactional updates.
- Support duplicate detection and action idempotency.
- Maintain version history.
- Provide undo for reversible automatic changes.
- Distinguish conversation deletion from memory deletion.
- Support offline draft preservation.
- Preserve database integrity.
- Maintain export and recovery capability.

## 11. Development order

N1: Shared memory foundation and privacy architecture.
N2: Conversational Capture and clarification.
N3: Extraction, categorization and memory lifecycle.
N4: Recall and grounded contextual reasoning.
N5: Explore and complete workspace redesign.
N6: Calendar, reminders and proactive notifications.
N7: Cross-workspace integration.
N8: Security, performance and acceptance validation.

Combine related work into cohesive implementation batches.

## 12. Release boundaries

- Production remains v0.4.0.
- Development targets v0.5.0.
- Cloud Owner access remains mandatory for release.
- No new paid services without explicit approval.
- No production promotion without explicit approval.
- Preserve seven permanent Git branches.
- Use normal reviewed pull requests and required CI.
- Keep deployment branch independent.

## 13. Existing GitHub tracking

Epic: #163
Storage and lifecycle: #164
Capture: #165
Recall: #166
Calendar: #167
Explore/UI: #168
Security and acceptance: #169

Reuse existing issues and expand acceptance criteria.
Create additional issues only for uncovered requirements.

## 14. Baseline validation

PR #171 merged successfully.
Merged source-tree parity verified.
All six development branches synchronized.
All 18 GitHub CI checks passed.
All 2315 backend regression tests passed.
Deployment branch unchanged.

These results apply to the merged baseline,
not the planned intelligent Notes implementation.

## 15. Additional GitHub tracking

- #172: Resolve private AI processing architecture.
- #173: Proactive memory intelligence and notifications.

All requirements must have corresponding GitHub
acceptance criteria before implementation.

Issues must remain open until implementation,
validation and acceptance are complete.
