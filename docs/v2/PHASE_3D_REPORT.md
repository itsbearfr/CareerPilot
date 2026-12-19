# Phase 3D · Connected discovery and comparison

Starting checkpoint 583ee591158a1842dd7d1240deb8568a9a923ead on careerpilot-v2.

Added server filters, stable sorting, card and list views, comparison, company search and versioned saved searches.
The 3B API still uses the original matching policy, opportunity keys and eight-row pages. First occurrence wins on duplicate keys. An optional ordering function runs before paging. Eligible, closed, expired and unconfirmed labels reflect separate fields. Date filters operate on supplied calendar dates. Missing score and observation values do not satisfy minimum thresholds. Work mode and view are the only URL filters. The details dialog preserves the originating search and scroll position.

POST /api/v2/aurora/companies groups catalogue records by normalized name and looks up recorded applications, contact flags and outreach status without returning addresses. Employer results use the exact normalized name. PUT /api/v2/aurora/searches stores up to 40 named configurations in the locked operator planning row. Version conflicts require reload. The request grants no notification or execution permission. Comparison is scoped to the active search component and holds two to four selections. The company cards reflect catalogue coverage before personal filtering.

## Verification

Eight focused integration checks passed covering filters, expiry, duplicate ordering, saved searches, bookmark conflicts and profile boundaries. Production build, lint and a live loopback Chromium journey passed including 390px filters, comparison, details, saving a search and a company lookup.

500 synthetic listings rendered eight items on page one. A warm search took a median 55.6 ms across five requests with eight SQL statements in the first browser run. Initial company inspection used approximately 19.55 MiB JS heap. A separate 2,500-row projection returned eight items on page 312 of 313 in 94 and 93 ms.

## Scope and recovery

Catalogue projection is still linear. Contact flags are historical only. No contact discovery, provider use, imported fictional data or automatic submissions. Full browser regression is scheduled for 3H.

Use the original launcher without --aurora-connected to disable Aurora.
Existing local records remain intact. No operational migration or live action.
See the [execution tracker](PHASE_3_EXECUTION_TRACKER.md) for file inventory and checkpoint order.
