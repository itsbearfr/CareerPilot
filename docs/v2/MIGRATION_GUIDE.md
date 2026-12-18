# Local profile expansion and rollback

## Scope

Use a clean local checkout, Python 3.11 and the locked extras including assistant
and intelligence. Keep the feature off on operator systems. No production command,
credential lookup, provider or deployment is part of this procedure.

The existing four Alembic heads remain independent. The profiles_alembic.ini chain
uses an injected connection, a public 0005 prerequisite, its own schema and revision
candidate_0001. A URL-only Alembic invocation cannot migrate it. Use the explicit
upgrade function in app.profiles.database. It checks the loopback PostgreSQL database
and owner and requires the existing purpose marker for careerpilot_test. It also
accepts the dedicated careerpilot_mvp_test under the existing disposable MVP launcher.
The dashboard verifies the head on opt-in startup and never upgrades on a read.

For the existing isolated MVP launcher with dedicated disposable database settings,
run `python scripts/local_mvp.py --initialize-disposable --profiles` once, then
`python scripts/local_mvp.py --serve --profiles`. This is a separate simulation.
Do not use private operator settings. For tests the Phase 0 runner provisions the four
old heads first and profile fixtures explicitly upgrade the fifth on disposable data.

## Dry run and copy

1. Before creating a new profile, authenticate to the loopback dashboard. The existing
   dashboard continues reading its projection and planning JSON. Read /api/v2/legacy
   for convertible profile fields when no V2 profile exists. Review old preferences
   and documents through their existing interfaces.
2. POST an empty JSON object to /api/v2/migration with the same Origin and local
   session cookie. Review state, planning version, source_sha256, issues and counts.
   No reservation or profile is written. Empty means no import is needed. Malformed
   input, duplicate facts, divergent availability, inconsistent document identifiers
   or conflicting preference versions require resolution at the source.
3. For a reviewed ready or pending plan, post apply set to true with the returned
   source_sha256. A first transaction reserves the current source. A second transaction
   verifies and copies it under the existing planning advisory lock and workspace lock.
   Both locks are taken in this order. Creation of facts, links, availability, preference
   history, document references and the target fingerprint commits atomically.
4. Check for verified and integrity true. Compare source and target semantic fingerprints,
   counts, document order and exact project links through another dry run. Repeating
   the same apply does not append records. On interruption retry the reviewed digest.
   A changed source requires a new dry run and explicit fresh digest. An uncommitted
   reservation can then be replaced. A completed import or an independently edited
   V2 profile cannot be overwritten. Review divergent later records manually.

The source hash covers the supplied candidate projection, current and historical
planning preferences and CV identity metadata. Unknown fields remain in place.
Legacy documents keep their existing content-addressed storage. Verification compares
document references and metadata, not the underlying legacy file bytes. New upload
integrity is checked separately. Legacy consent, conversations, saved roles, receipts,
package hashes, approval records, model settings and held operations are never migrated.
The old preferences action still writes legacy proposals only. Profile APIs own new
advisory records only. There is no ongoing two-way synchronization.

## Disable and restore

Omit --profiles or set profiles_enabled to false on the next authorized local start.
The old dashboard and assistant continue with their own inputs. The V2 API is absent.
Keep candidate_local and the private document store intact. Re-enable against the
same database to resume. Do not drop schemas, run downgrade, reset planning JSON or
rebuild approved packages. A disabled reader does not project V2 edits into legacy data.
This procedure was designed for synthetic disposable testing. Production permissions,
retention, backups, live cutover and disaster recovery require separate review.
