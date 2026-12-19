# Phase 3F · Profile, onboarding and settings

Starting checkpoint 68b76578b4a47c015bb5b3c9c025559406eba7ed on careerpilot-v2.

Exposed the existing profile lifecycle through lazy local Profile and Settings routes. Blank and résumé starts use the server onboarding step. The explicit example is read-only and creates no profile.
Section editors propose candidate facts including education, skills, experience, certifications, projects, evidence, portfolio and GitHub URLs. Confirm or reject proposals explicitly. A replacement references the previous active fact and the server checks its version. Availability supports multiple custom tracks. Preferences use a separate revision sequence. History compares the current snapshot with a selected prior revision and previews the new snapshot before restore.

Uploads are bounded by the existing document endpoint. Text previews render as text. Selecting a local base uses the existing reviewed version and digest contract. It does not grant external use or verify extracted facts. The dashboard adds the current résumé number and planning STOP status only. Settings displays readiness, appearance, motion, privacy, local review status and the original controls.

## Verification

39 targeted profile and Aurora cases passed. 11 Vitest tests, lint and production build passed. Chromium covered phone onboarding, DOCX proposals, confirmation, rejection, local base selection, persisted bookmarks, editing, restore, two windows, preferences, settings and previews.

With 500 test listings the overview median was 53.5 ms across five warm requests and 10 SQL statements. Profile editing loads on demand.

## Scope and recovery

Portfolio URLs carry supported professional links. There is no separate social-network schema. Existing preference fields outside these editors are preserved. Uploads require readable text. No OCR, new generation or external integration activation.

Use the original launcher without --aurora-connected to disable Aurora.
Existing local records remain intact. No operational migration or live action.
See the [execution tracker](PHASE_3_EXECUTION_TRACKER.md) for file inventory and checkpoint order.
