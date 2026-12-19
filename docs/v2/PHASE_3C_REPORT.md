# Phase 3C · Personalized home

Starting checkpoint 073330f631c12bab90c27ddddc1417cc0559ae87 on careerpilot-v2.

Reused the 3B snapshot and existing preference and ranking logic. Added manual refresh, completion and source freshness, daily priorities and filterable activity.
The first priority is verification holds, followed by blocked or failed work, the next 24 hours, the rest of the next 72 hours and open reviews. Today's agenda retains elapsed events. Only the next 72 hours of future calendar records enter priorities. Recent activity shows up to 24 from profile revisions, assisted status updates, local planning, drafts and bookmark events. The details handoff carries the selected role. Daily counts still derive from the same server records.

Windows reserved ports 55340–55439. A private copy of the disposable test harness uses 45436 with the same driver, user, database, loopback, purpose and owner checks. No port reservation, service or repository guard was changed.

## Verification

Six focused PostgreSQL cases passed, plus Ruff, Vue build and lint. Actual Chromium renders verified empty and populated states, refresh, 1440 and 390 widths.

With 500 synthetic listings, five warm browser reads measured 75.8 ms median for Overview (10 SQL statements) and 67.5 ms for search (8).

## Scope and recovery

The profile host exposes no live replies, verification expiry or campaign execution feed. Those sources are absent. With profiles disabled the connected mount remains unavailable by design.

Use the original launcher without --aurora-connected to disable Aurora.
Existing local records remain intact. No operational migration or live action.
See the [execution tracker](PHASE_3_EXECUTION_TRACKER.md) for file inventory and checkpoint order.
