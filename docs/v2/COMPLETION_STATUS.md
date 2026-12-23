# Completion status

Scope remains open. [The capability register](../../evaluation/capabilities_final.json) maps 89 requirements to 182 unique capabilities. Each row separates implementation, activation, existing coverage, callers and the next acceptance check. The R12 baseline has 57 offline checks, 83 partial, nine missing, 19 simulated, eight external, four disabled and two awaiting configuration. Status changes need a test, a recorded result, a public report and an identified verified revision. A nearby regression file alone does not certify a feature.

Run `.\.venv\Scripts\python.exe -B scripts\capability_status.py` to validate the register. Add `--private-review` to create a fresh ignored CSV of the original 92 partial and missing entries. The offline quality command runs validation automatically. No historical audit folder is required.

## First checkpoint · Queue authority

F001 affected CP118, CP130, CP158 and CP159. The inventory routes and separate machine listener did not consistently enforce the student owner's existing queue permission. Three route cases and one automation admission case failed before the repair. The student permission check now covers the inventory route family. The occurrence service verifies the current grant and resubmits the operation to the same role policy before reading a rule or accepting a rehearsal. Membership fencing still runs before commit. The local member retains read and bookmark access.

The focused permissions, identity, ownership and worker selection passed 53 tests. The permission and register selection passed 13, overlapping the first group. Two Chromium users and a shared member exercised separate workspaces, logout, delayed switching and the owner control. The dedicated local HTTP listener denied the ordinary member. An authorized occurrence still deduplicated four triggers, retained held and pending work through 501 completions, recovered to five after a process interruption and stayed at two on removal. These are local tests. No n8n engine, recurring trigger or operational delivery was used.

Rollback disables the disposable student host and process mode. Retain protected task records and grants for inspection. Never reassign member work to the operator. See the [local release assessment](R12D_RELEASE_READINESS.md) for startup and recovery. The earlier claim that CP130 is entirely absent is too broad. The authenticated HTTP receiver exists. Independent n8n delivery remains unverified. The original nine classifications are preserved for comparison.

## Second checkpoint · CP048

In Companies, open Watchlist and source review and choose Import listings from CSV. Read the [contract](API_CONTRACTS.md) before preparing the file. Review pay, mode, company and destination. Cancel leaves the text editable. Confirmation uses the same version and capture fingerprint as manual import. Existing registry details now show the check time, cooldown and next eligible check when available. No scheduled refresh is implied.

The original path was absent. The first valid numeric example exposed a strict integer conversion failure. After explicit parsing the CSV, worker and workbench selection passed 58 tests including 17 CSV cases. Two independent Chromium workspaces exercised keyboard preview, errors, cancellation, explicit confirmation and repeat import with one notice apiece. The scoped axe check passed in dark desktop and light mobile views. Desktop CSS zoom passed 100%, 125%, 150% and 200% without page overflow. This does not measure native browser zoom. The production build, lint and formatting passed. No external attempts were observed. Run scripts/verify_csv.py after the frontend build, also included in full offline checks.

Rollback removes the CSV preview route and controls together. No schema changes are needed. Confirmed captures remain ordinary discovery records and preserve earlier evidence. CP048 was verified at 7917759. The current register has 58 offline checks, 83 partial, eight missing and 33 in the other groups.

## Third checkpoint · F002

[Authenticated read results](READ_PERFORMANCE.md) cover the three revisions, first and warm measurements, variability, open risks and rollback. The new tests failed three times on the previous API. All 134 selected tests passed after the change. The independent R11 journey retained the five original recordings, two follow-ups, one bounce, two responding threads, 40% response, 12-hour median, one interview and zero attributable submissions. Six controls rejected invalid outcomes. The separate clock test retained the 99-hour wait. A standalone attempt to write a historical screenshot was blocked. The rerun used an isolated evaluation folder and the original screenshot bytes were unchanged. No live provider or external telemetry was enabled. The independent worker again recovered the control to five and kept revocation at two across restart and regrant.

## Fourth checkpoint · CP119 dependency boundary

[Worker setup and rollback](LOCAL_WORKBENCH.md) covers the three aligned pins, the frozen base, isolated cache, file secret and remaining Linux and broker checks. Two clean isolated Windows installs passed compatibility checks with 99 distributions. The final overlay has 54 pins and 812 hashes. Regeneration matched byte for byte. Celery 5.7.0, Redis client 7.4.1, Kombu Redis transport and LangGraph imported. The non-eager task registration check and separate eager execution contract passed with no external attempts. No Redis server ran. The lock, worker and workbench selection passed 54 tests. The Compose checks cover the definition only. CP119 remains open.
