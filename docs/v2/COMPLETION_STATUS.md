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

## Fifth checkpoint · CP155

In connected Settings, open Workspace health. Use Check again for a fresh probe and Download private diagnostics for a local JSON snapshot with up to 20 job traces. The action rereads the current workspace. A correlation is a one-way job reference. Keep the file private. No collector, polling task or provider is started. If the service is unavailable, check the database and migration before retrying. Review held effects independently of failed jobs. Never infer receipt or retry authority from a trace.

After the original missing endpoint and projection failed, 62 focused tests passed. They cover finite output, age ordering, local alert redaction, unavailable dependencies and expired access. Frontend lint caught browser globals and passed after correction. Chromium verified independent 1440 and 390 px workspaces, scoped accessibility, CSS zoom on desktop, refresh and downloaded file contents. One workspace showed the completed job and the second showed none. The export omitted its raw key, title, company and URL. No external attempts were observed. The probe reports backup freshness as unknown without a verified receipt. Remote telemetry and historical span collection are outside this local trace. Roll back by removing the trace route and Settings component together. Job records and the earlier health endpoint remain usable.

## Sixth checkpoint · CP084 and CP174

The connected assistant delivers validated local reply text progressively. The server records the answer before exposing any text. The client verifies the session before displaying buffered text. On interruption, inspect the existing conversation before asking again. Stopping the display cannot roll back a committed turn. Provider generation remains disabled. This proves answer delivery, not live model token inference.

Two initial Python tests failed on the prior contract. The focused run then passed 91 cases, including the new receipt, Unicode and revocation controls. Frontend tests passed 18 including three stream cases. The production browser exercised quick search, desktop expansion and docking, mobile, rename, follow-up, reorder, CV and enquiry preview, evidence and reopening. An independent signed-in Chromium control displayed an initial reply fragment, lost membership, received no final receipt and cleared the fragment. The owner retained the committed turn. The reader's separate workspace stayed empty. No external attempts were observed. Disable client negotiation to roll back to the unchanged JSON contract. There is no schema or authority change.

CP155 is verified at a44ad4b. The register now has 59 offline checks, 83 partial, seven missing and 33 in the other groups. Current-revision evidence is linked after its commit exists.

## Seventh checkpoint · Local persistence

The [personal launcher](PERSONAL_WORKSPACE.md) has a distinct database, OS-protected passfile input, rotating local session and workspace-bound storage. Explicit fresh preparation uses the five existing revision directories inside one transaction. The personal host excludes operator login, sandbox budget seeding and the test-only browser executor. There is no default database, permanent setup or automatic migration.

The six missing target and binding checks initially failed. The first host attempt hit the test-only browser database guard. Excluding the simulator from personal startup preserved that guard. The expanded test corrected an expectation from independently verified to student-confirmed facts. The final selection passed 89 backend cases and 18 frontend tests. In a temporary PostgreSQL 17 installation, an interrupted upgrade rolled back and replayed. Three separate application and Chromium launches retained the full profile, preferences, original DOCX bytes, bookmarked listing, completed inline job, chat turn, replay receipt, private cover draft, reminder and planning state. Old sessions and operator login failed. There were no external attempts. The temporary server and files were removed. The database server stayed up between application restarts. No real approval, mailbox or hosted identity was exercised. Permanent preparation requires separate approval.

CP084 and CP174 are verified for the local delivery and presentation paths at 9a395c5. There are now 61 offline checks, 82 partial, six missing and 33 in the other groups. CP003 and CP025 retain their broader compatibility and migration requirements.

## Eighth checkpoint · CP161 and CP162

[Extension setup and rollback](LOCAL_WORKBENCH.md) documents the opt-in transfer. The initial Node check failed on the missing export. After implementation both Node protocols passed, along with lint, production build, formatting and 18 frontend tests. The headless shell lacked full Chromium. Installed Edge ran the packaged popup and service worker in an isolated temporary profile. Revocation blocked an unused code, one successful preview wrote nothing, explicit confirmation recorded one notice and replay left that count unchanged. A selected-text function exercised intercepted fixture HTML with its query and fragment omitted. The actual practice function filled the permitted mocked field without submitting. Native toolbar invocation and a real employer page were not exercised. Personal restart verification also passed with the extension loaded on the third application launch. No normal browser profile, live listing or external connection was used.

## Ninth checkpoint · CP152

In personal mode open Discover, Personalised search, Local relevance experiment. Opt in, check a search with role or skill terms and label manual matches only. A second label replaces the first. Withdraw an individual label or clear all with confirmation. Clearing is available without consent. The personal endpoint stores the hashed listing key and employer group, UTC time, explicit binary label and normalized keyword and BM25 scores in private planning state. No clicks, bookmarks, ordinary feedback or private text become training examples. Labels survive restart. Use Clear before rolling back to an earlier build if you want to remove them from active data. Follow normal retention for existing backups.

Evaluate uses the existing offline weight search on the earliest 80% of at least 100 distinct listings, capped at 500. It holds on tied cutoff times, employer overlap or single-class partitions. It reports held-out mean squared error against keyword alone. It cannot alter ranking, policy or authority. The initial import failed before implementation. The 93 targeted tests passed, including reversed holdout labels. Frontend checks and 18 tests passed. The first browser selector timed out. After using the actual combobox role, three personal launches verified missing consent and stale profile rejection, opt-in, relabel, withdrawal, insufficient data, cancel and clear with unchanged priority. Zero external attempts. Fit quality on real student labels is unknown.

CP162 is verified at 0cbd2c2. CP161 retains its native toolbar check.

## Tenth checkpoint · CP108

Résumé Studio shows the exact selected owner, project, commit and README when its workspace has a reader. The preview quotes untrusted text, identifies forks and can propose only the pinned link. Review each fact independently. Without a reader, add a GitHub link manually. Deployments have no reader by default. A test host supplies a workspace-specific PublicReader with an explicit transport. No private repository, API token, development checkout or account enumeration is involved.

The initially absent module was reproduced. The 35 targeted tests passed including the existing Studio suite, racing consumers, changed paths, expired grants, malformed, oversized, redirected and private responses. Lint, format, build and 18 frontend tests passed. The personal browser rehearsal used two fake GETs and found only a proposed link after reload. Embedded HTML stayed literal. There were zero external attempts. Remove the reader to disconnect and withdraw any saved proposal separately. CP152 is verified for the offline experiment at 984be91.

A future read requires a selected public owner and repository, full commit and README.md or README.txt. Scope would be one anonymous GET each for repository metadata and that file at api.github.com, at most 64 KiB per response and 24 KiB decoded text. Use HTTPS with no redirects or retries, five-second request timeouts, a 15-second elapsed budget checked between chunks and a five-minute selection expiry. Only the selected public paths and commit leave the device. No paid calls. Discard excerpts after preview, retain only an expressly saved link and remove the temporary reader. A durable one-use authority and enforced overall cutoff are prerequisites for a real pilot. No such request is running.

## Eleventh checkpoint · CP179

Open a draft in Studio and expand Local AI ordering. Only the existing private local inference runtime with a configured digest and loopback destination can suggest changes. No model is enabled by this build. The manual controls remain available. A request checks the current role and approved evidence, offers up to 24 non-omitted lines and a bounded role description and releases the planning lock before inference. The existing inference ledger reserves the request. Its selection output contains IDs only. The server rechecks membership and the binding and keeps each project's qualifications together. The proposed order is separate from Apply, Undo, preview and save. No model text becomes a new claim. Remove the local runtime to disconnect. Undo before saving or restore a previous revision.

Three cases failed at the missing route before repair. The 22 targeted cases passed with a recording transport, including stale binding, duplicate and invented IDs, blocked remote configuration, cached replay and zero charge. The 18 frontend tests, build, lint and formatting passed. Personal restart verification applied the model fixture's ordering in a browser, checked the original order after Undo, then validated the preview. No external attempts. Real inference, its quality and model-driven alternative wording remain untested. The matrix rejected a status change before a proof commit existed. CP179 remains in the missing count pending that revision. The CP152 negative control initially failed because it reused the newly verified proof. The unsupported promotion fixture now explicitly removes proof before the same rejection assertion.

## Twelfth checkpoint · F003 and CP167

Full verification at 7c4a504 took 1,726.9 seconds. All 2,381 Python cases, 18 frontend tests and 15 Playwright scenarios passed. One additional journey failed. Matching timed out after submitting an assistant question. A delayed first frame reproduced the loss of the next question when the earlier answer arrived. The composer now clears only the submitted text, preserving subsequent edits even when they repeat the same wording. An isolated offline frontend build passed the new regression and the original matching journey. The checkout also passed the stream check including revocation and both desktop and mobile matching journeys.

Run `python -B scripts/verify_connected_journey.py` from the project environment for the combined desktop and mobile scenario. It reuses student provisioning, connected browser and API calls, Studio export, supervised review, recorded acceptance, reply replay, analytics, an application restart and a separate COPY restore. Both widths used independent synthetic workspaces. The R11 interview change and R7 enquiry used separate fixture roles and clocks in each workspace. Exactly one simulated operation, charge, inbound record and notice per case. Day 4 and Day 9 stayed stopped. No recorded delivery, application, real email or provider call. The restored 42 tables and seven files matched, including membership and a held job. The browser screenshots showed the fictional contact, exact v2 attachment and suppression on desktop and mobile. The full run repeats this scenario. Roll back the frontend and API together and recheck the saved conversation before repeating a question.

### Additional verification at 7c4a504

- CP057 matched all 27 prior comparisons for inputs, job evidence, normalized response, run digest and record count against three repetitions of each case. The 256-record write bound remained. At 10,000 rows the initial, repeat and mixed cases used 82, 122 and 92 calls. Single samples during concurrent checks are unsuitable for timing comparisons.
- CP114 and CP116 passed actual rendering. Poppler showed clean margins and no clipping on all six direct and compiled PDF pages. XeLaTeX compiled only the generated test files with installer and shell escape disabled and a 60-second limit per file. No missing characters or overfull boxes. Both formats retained 533 and 2,996 non-whitespace characters in order and the same one and two URI targets. DOCX content and relationships passed. CP115 pagination remains open without an isolated office renderer.
- CP179 now records partial implementation at its verified revision. Its local provider was simulated. No model output became a verified claim.

## Thirteenth checkpoint · CP105

The [personal launcher](PERSONAL_WORKSPACE.md) offers a separate optional one-page English scan preview. The original text extraction and evidence review remain the default. A bounded Python worker validates a single full-page JPEG. Only fixed-size grayscale pixels reach the installed Windows OCR helper through a pipe. The two processes have independent deadlines. One recognition may run at a time. The source hash is checked again before the extracted text is stored. The library keeps the source unapproved and every proposal unchecked. No execution policy changes.

The first native buffer conversion and the absent module failed. After switching to WindowsRuntimeBufferExtensions, 15 targeted cases passed. The real Windows engine recognized Python in a synthetic document and confused the last letter of FastAPI with a lowercase l in a separate pixel test. Check all text. The connected test proved disabled access, explicit recognition, replay, rejection as an approved base, disabled access again and unchanged profile and base. This does not test other languages or arbitrary scanned PDFs. CP167 is verified for the synthetic journey at e56df01.

## Fourteenth checkpoint · CP067

The shared ranker can now score a bounded prefix of already admitted matches with an opt-in cross-encoder. No new model was acquired. The initial test failed on the missing module. All 69 targeted checks passed, including an actual tokenizer, recorded logits, corrupted manifest, graph and tokenizer, a hard conflict excluded before inference and the original ordering after disabling. The 18 frontend checks and both connected matching views passed. Personal mode confirmed the disabled control in the absence of approved assets. CP105 is verified locally at 93c58d4 for the documented Windows scan subset.

The server requires a separately reviewed SHA-256 of the exact UTF-8 manifest bytes. Never trust a hash obtained only from the asset directory. If a model review succeeds, the personal launcher supports `--reranker-manifest-sha256` on `--run` only. No asset or runtime switches are accepted from the browser. The private directory `private/models/cross-encoder` holds `manifest.json`, `model.onnx` and `tokenizer.json`. The manifest has exactly four fields. Use `model` equal to `cross-encoder/ms-marco-MiniLM-L-6-v2`, the full reviewed 40-hex revision in `revision`, and the respective lowercase SHA-256 values in `graph` and `tokenizer`. Require a self-contained ONNX model, two or three integer inputs and one finite logit per pair. The graph and tokenizer caps are 128 and 8 MiB. Use a maximum of 20 listings in batches of four at up to 256 tokens, with a five-second runtime termination signal. Loading time is separate. No external fetch or automatic fallback model. Omit the option and restart to disconnect. The default count is zero. No real relevance improvement or resource measurement is claimed.

### F15 · Inactive automation rehearsal

CP130 now has a manual workflow compiler. For synthetic tests only, pass the inactive save response and two UTC instants (intended slot and simulated current time) to `scripts/automation_rehearsal.py` → `compile_manual`. It has no import, activation, grant or credential side effects. It emits an inactive manual trigger and one POST with a literal revision, UID and instant. The destination is fixed to the disposable listener on loopback port 8039. Redirects, retries and execution history are off. A separately isolated instance would need a test-only HTTP Header Auth binding for X-Automation-Key. Never use campaign credentials or a browser session.

The missing compiler test failed first. The generated body then replayed the same durable job and run after four concurrent requests. The listener refused inactive, invalid, revoked, stale and late requests. Restart replay, pruning 501 completions, cutover and manual separation passed with zero external attempts. The harness supplied the header directly. No n8n process, workflow import, wall-clock trigger or operational permission was exercised. Disable by omitting the compiler and closing the listener. The five existing exports are unchanged. CP067 is partial at af33126 pending real weights.

### F16 · Studio private copies

CP109 stays partial. The optional trusted adapter requires an injected private client and authorization, a scope, expiry and `CAREERPILOT_STUDIO_PRIVATE_OBJECTS=1`. No browser route, SDK, bucket or startup connection was added. Local exports stay authoritative. The versioned backup path validates digest and size (1 through 5,000,000 bytes), requests private encrypted non-replacing writes and verifies the exact version before returning a receipt. Only a matching receipt in that session, intact local original, current access and remote read-back permit removal of that exact remote version. Ambiguous results stay held in the adapter. Do not automate or reconnect to repeat an uncertain operation. Reconcile independently against the version inventory. HTTP expiry alone does not delete a remote object.

Ten new failures reproduced missing or unsafe behavior. All 41 targeted checks passed with recording clients, including unexpected scope changes, corrupt content, missing originals and a lost deletion acknowledgement. No real object moved. Durable remote reconciliation, client retry configuration, provider access policy and actual deletion remain unverified. Leave the flag unset. CP130 is partial at 272da37 with no n8n runtime evidence.

## F17 · Calendar actions and retained evidence

[Student and operator guide](LOCAL_STUDENT_GUIDE.md) · [Read timings](READ_PERFORMANCE.md) · [Personal setup](PERSONAL_WORKSPACE.md)

F004 surfaced in desktop and mobile screenshots. Outstanding action links touched and the calendar destination pointed back to the open page. An assertion reproduced a 40.3 px target and caught a 42.3 px scoped override on the first fix. The agenda now separates actions by at least 8 px and provides 44 px targets. Review local actions opens Inbox, clears the filter and moves keyboard focus. The draft route and original workspace fallback are separate. Revert the calendar, record and style changes together to restore the previous links. There is no data change.

### Evidence at af3a737

The full offline run completed in 1,442.86 seconds with 2,400 Python tests passed, 18 frontend tests passed and 15 Playwright scenarios passed. All 2,302 previous Python IDs and markers matched. The 98 additions are in 14 completion test files. No Python failures, errors or skips. Eight historical format findings and the Starlette warning persisted. The first full run had a matching failure. The later run passed it after F003. No provider attempts were observed. Targeted reruns are overlapping controls.

The additional local verifications below depend on the recorded tests, fixtures and scope described here.

- CP021 and CP027 preserved the original grant and approved document hashes after a staged import interruption, recovery, preference and evidence edits. Disabling V2 exposed the untouched legacy product and hid the V2 API. Re-enabling exposed version four. A separate approved application test retained the complete snapshot and original file after a new base and Studio rollback.
- CP052 kept a saved vacancy through an empty response, explicit closure and reopening with one alert. Failures preserved last success. This establishes recorded board behavior only.
- CP099 produced two accepted synthetic follow-ups and no third on each policy. Injecting a reply before dispatch on each calendar left one original, one event, one notice and zero follow-ups through day ten. No delivery is inferred.
- CP129 exercised the two-width chat to editor round trip, changed days, time and cap, saved inactive and rejected a stale preview. CP136 checked the receiver's revision fence, 15-minute window, weekend exclusion, manual separation and first fold only. Timed delivery remains unverified.
- CP139 used a recording adapter with serialized mappings. It retained one identity across two times, replay and cancellation. Unresolved time, revoked scope and wrong workspace were rejected. External synchronization remains open.
- CP169 rejected duplicate keys, missing and orphan IDs, missing and fabricated proof and unauthorized live status. No validator can establish that a real provider executed from a fixture result.

### Ranking and assistant

| Held-out method | NDCG at 10 | Precision at 10 | Recall at 10 |
| --- | ---: | ---: | ---: |
| Keyword only | 0.67544 | 0.53333 | 0.83929 |
| Keyword with ranking | 0.72868 | 0.53333 | 0.83929 |
| BM25 only | 0.76272 | 0.53333 | 0.83929 |
| BM25 with ranking | 0.77221 | 0.53333 | 0.83929 |

Across six synthetic queries the ranked BM25 NDCG at 10 differences from ranked keyword were +0.0119 platform, +0.0196 language, +0.2451 language-data, −0.0058 backend, −0.0009 vision and −0.0086 mobile. Three gains and three losses do not justify changing defaults. Fifteen end-to-end checks recorded zero hard promotions and false exclusions. The broad unknowns check includes both eligibility and compensation. In an independent API replay with only unknown compensation included, the original India 2028 fixture moved from 4/7/8 to 9/2/8. Raising the floor to INR 55,000 with review enabled gave 0/4/15. The assistant passed 50/50, LangGraph 1.3.5 and zero real model inferences. No production judgments or live access.

### Register

| R12 group | Local proof now | Still partial | Other unchanged |
| --- | ---: | ---: | ---: |
| Offline verified 57 | 57 | 0 | 0 |
| Partial 83 | 12 | 71 | 0 |
| Missing 9 | 6 | 3 | 0 |
| Other 33 | 0 | 0 | 33 |

The 18 newly verified rows span nine package groups. The original nine now have six limited offline proofs (CP048, CP084, CP105, CP152, CP155, CP162) and three partial implementations (CP067, CP130, CP179). The remaining groups are 19 simulated, eight externally unverified, four disabled and two needing configuration. Seventy-five offline verifications leave 107 other statuses. This is an open release, with separate authorization and integration checks still required.

## F18 · Preserve Discover during local edits

F005 surfaced twice in full checks on e5adf7d. Both runs passed 2,400 Python tests, 18 frontend tests, 15 Playwright scenarios and the other connected checks. Personal restart failed only intermittently in isolation. The click on Evaluate labels lost its element. Replaying a delayed search during a second label edit showed an HTTP 409 from the obsolete search while the edit succeeded. The previous page treated that obsolete read as a workspace conflict.

The workbench now cancels a superseded listing read before dispatching a write with the originally observed revision. It pauses searches through dashboard invalidation and releases the pause even on failure. Overlapping edits hold independent pauses. Read-only work, true stale writes, authentication and scope checks remain separate. No backend contract or timeout changed. Rollback is a frontend rebuild from the previous release with the known race.

The controlled interleaving in the three-launch personal check failed before the change and verified cancellation and a fresh successful search afterwards. The original delayed-read reproducer and optional extension plus Windows OCR checks also passed. Three added unit tests cover bound version, overlap, failed cancellation, failed refresh and read-only use. All 21 frontend cases, lint, formatting, type check and production build passed.

Additional checks on the preceding revision used disposable installations. An interrupted COPY and an invalid byte in COPY both prevented a usable student restore. A damaged document failed both content comparison and the reader. An independent clean restore of the smaller control matched 42 tables and three files. The normal student rehearsal still compares seven files. Voluntary referral consent, role association, edits, reminder validation, host restart, opt-out, suppression and owner separation passed. Local alerts emitted redacted categories for stalled and failed work, holds, stale monitoring, degraded broker and source coverage. No live account or provider was used. These supplemental probes are private, separate from the tracked suite and do not promote additional rows.

## A1 · Prevent duplicate enquiry reviews and retain bounded policy decisions

At the 2.0.45 baseline all 775 hashes matched. The original 2,400 Python IDs and markers were identical. Two new tests reproduced a second save with a fresh operation ID and a missing policy bound. Saving now checks the original assistant turn and company under the existing planning lock. Pauses and withdrawals preserve the previous binding and PDF digest in a bounded history. The proposal uses the existing weekday and all-days limits and creates no schedule or grant.

- CP085 and CP093. The targeted run of test_review_admission, test_r7_review, test_r7_handoff, test_r7_monitor, test_workspace_chat_actions, test_r2_recovery and test_outreach_every_day passed 124 cases. Legacy command scope loss during preparation prevented the provider call. An assistant turn produced one review and pausing left zero pending.
- CP088, CP091 and CP097. Run scripts/verify_review_fences.py in the offline environment. All six scenarios passed. With one slot, expiry, changed PDF bytes, STOP and membership loss denied the recorded effect. Withdrawal left the slot available for the positive control. Lost acknowledgement held one charge across restart, replay and two reconciliation requests. scripts/evaluate_outreach.py verified the two-trigger race, exact MIME and two follow-ups under each calendar. No external attempts.
- CP100. scripts/verify_policy_review.py exercises all-days proposal bounds, pause, withdrawal and reload on desktop and mobile with no charge. scripts/outreach_smoke.py independently verified restart, one recorded acceptance, one reply, one alert and no follow-ups at both widths.
- CP135. Active reviews suppress a second company review. The separate 30-day contact lookback and workflow replay remain subject to the shared-search checks.

Recovery uses the prior bundle with dispatch off. No schema migration. New history and proposal bounds are optional read fields. No active campaign, credentials or remote service was involved.

## A2 · Reserve model output bounds and verify cross-account turn isolation

Two recording controls failed before the fix. A 2,500-token adapter could be admitted with only 2,000 microdollars available and fractional use was truncated. Reservation and settlement now use the same decimal rounding rule and the transport declares its ceiling. Invalid bounds fail before an adapter call. A lost response retains the reservation. Costs in the checks are synthetic.

- CP074 and CP078. The targeted database run included test_inference_admission, test_workspace_chat_actions, test_r6_tools, test_r6_conversation, test_server_vault_boundary, test_product_completion, test_local_chat_recovery and test_completion_advice. All 90 passed. Duplicate in-flight and cached requests recorded a single debit. Cancellation, invalid results, provider failure, quota, malformed proposals and slow proposals exposed no test marker, URL, operation or thread in tool metadata.
- CP003 and CP178. scripts/verify_stream.py exercised two accounts with the same operation ID and a duplicate while both were active. Each account made one local proposal and saw only its own turn. The session cookie and draft questions were absent from accessible storage. Removal during streaming delivered no final receipt. scripts/verify_trace.py verified redacted export at both viewport widths. External attempts were zero. No real account, paid model or public research was used.
- The matrix records A1 evidence against 2b550d3. CP097 retains its simulation status. New proof fields describe the full runner entry point. The targeted checks above are separate from a full release run.

Rollback retains all reservations. No persistent migrations or provider permissions changed.

## A34 · Refresh open views safely and restore bound Studio history

CP025 and CP166. scripts/verify_upgrade_replay.py stopped twice, reopened both times, refused an unrelated owner and committed one initial snapshot under contention. The old view retained unknown fields, saved data and the approved package while the edited V2 profile retained its second revision. A separate recovery exercise rejected interrupted and corrupt COPY data and corrupted bytes. CP125 and CP170 still require the combined legacy command and held-work control.

CP054. Before the fix, a search started during a write from another tab could replace Discover with a workspace error. scripts/verify_open_views.py now saw the same stable ID under the new title in Discover, Saved and an annotated discussion. Both stale API reads returned 409. The typed query and new question survived. Membership removal cleared the open view. The channel transmits only a refresh signal within the current session. Writes still require an explicit new decision. Browsers without BroadcastChannel retain interval and stale-read recovery.

CP106, CP107 and CP117. Studio accepts up to eight reviewed HTTPS project links, without fetching them. scripts/verify_studio_restore.py compared two different, approved AI and backend versions on a new host. All 42 tables and 11 files matched. Each PDF, DOCX, TeX and text download retained its bytes, content, version and link. All eight reads were denied during revocation and an old session remained denied after regrant. Original evidence and base PDF stayed fixed. This checks DOCX structure separately from CP115 renderer verification.

The two targeted selections passed 114 and 44 cases with overlap. Frontend checks passed including 21 tests. scripts/studio_smoke.py passed on desktop and mobile. Commands run in disposable local mode only. The matrix adds A2 proof against 753ebe6. Restore the prior client and API together for rollback. New annotations are derived and project links reuse the existing profile schema.

## Aproof · Verify original command accounting across restore and scoped rollback

CP003, CP125 and CP170. The operator launch in scripts/verify_upgrade_replay.py authenticated a local operator, loaded the original product and toggled V2 profiles. In scripts/verify_rollback_commands.py a separate student launch denied that product endpoint and allowed the member profile. Both used disposable databases with network guards. With the normal sandbox budget binding the original application result without evidence entered verification. A member edit and COPY restore retained all records. With local jobs disabled the queue showed disabled and inspection and resumption were refused. After enabling local jobs the same item remained held beyond lease expiry. Four exact command replays and two altered replays kept one attempt, three reservations including one uncertain, identical history, zero outbox delivery attempts and zero inference records. The initial fixture omitted the sandbox binding, then conflicted with the launcher's immutable binding. The passing test uses the launcher's existing configuration.

CP115. In Word for Windows 16.0.20625.20254 both synthetic DOCX files from scripts/verify_studio_restore.py opened read-only with macros disabled. Each repaginated to a single page with one reviewed link. The document hashes stayed unchanged. Following the instructions in scripts/verify_word_layout.py, run it on the reviewed folder after exporting both Word PDFs. It checked the Microsoft Word producer, page count, text sequence and URI. The result is specific to these two files and this installation. Earlier COM invocation failures were resolved using explicit by-reference arguments. Word is an optional, separately operated check.

The matrix binds the earlier restoration and open-tab evidence to 7928b94. Rollback of this verification package affects checks and documentation only.

## handoff · Document continuation and remaining work

Portable handoff for the next developer or model. See CONTINUE_HERE.md for the next batch, verification commands and boundaries.

## B1/B3/B4 · Shared contact history, route veto, Studio gaps and rule compilation

Shared `BLOCKED_PORTAL_ROUTES`, `INCOMPATIBLE_DRAFT_PORTAL_ROUTES`, `portal_route_name` and `draft_route_blocked` now live in `app/opportunities/search.py` and are enforced consistently across `query_projected(view="planning")`, `workbench/drafts.py`, `workbench/review.py`, `workbench/projection.py`, `dashboard/aurora_assistant.py` and `workbench/rules.py`. `company_gate` moved to `app/workbench/constraints.py` (re-exported by `app/workbench/projection.py`) and is wired through `PlanningState("automation-history")` into Discover (`aurora_data.py`, batched into the existing `PlanningState` read with no extra SQL statement), `/ranking` (`workbench/ranking.py`), Assistant (`aurora_assistant.py`, `workbench/dialogue.py`, `workbench/planner.py`, `workbench/tools.py`) and Automation (`workbench/rules.py`). Suppressed/opted-out/uncertain/duplicate companies stay held even when `lookback=0`, while alias-resolved recent verified contacts exclude matching roles across callers. Legacy `dict[str, datetime]` callers remain compatible.

In Studio (`app/workbench/studio.py`), `missing_evidence()` now reports deduplicated missing required skills in `/studio` previews without altering the binding hash or adding missing terms as confirmed facts. In Automation rules (`app/workbench/rules.py`), `compile_request()` now rejects contradictory schedules (`weekday` + `daily`), multiple clock times, invalid minutes and multiple or out-of-range draft limits, and `simulate()` now returns explicit empty/prerequisite messages for `cv`, `interview` and `watchlist` templates.

### Verification

- Added `backend/tests/test_b1_shared_decisions.py` and `backend/tests/test_b3_b4_completion.py` (registered in `config/publication_allowlist.json`).
- Targeted unit checks: B1 `105 passed` (7 deselected); B3/B4 `88 passed` (25 deselected); Ruff check and format clean on all modified and added files.
- Disposable PostgreSQL 17 integration suites: B1 batch `183 passed` in 30.95s; B2–B4 batch `71 passed` in 17.48s (one existing Starlette TestClient deprecation warning). These are overlapping targeted selections, not a full-suite count.
- Frontend verification: `eslint . --max-warnings=0`, `prettier --check .`, `vue-tsc --noEmit`, `vitest run` (`8` files, `21 passed`) and `vite build` all passed.
- `scripts/offline_quality.py --quick` exited `0` in 32.36s (`private/eval-d198348dd4/report.json`): `ruff`, `capability-matrix`, `legacy`, `capture`, `benchmark`, `rank-*` (`0/120` hard promotions, `0/95` false exclusions, median `27.23 ms`) and `smoke-tests` (`45 passed`), with `0` external attempts and `0` hosted inferences. `format` reported only the 8 existing tracked findings.

### Remaining boundary

Real external integrations remain disabled and unverified (live Gmail OAuth, Google Calendar, employer board crawling, S3 object storage, hosted identity/PKCE, isolated n8n runtime, Redis/Docker worker broker and approved local/hosted model weights). No persistent migrations, live services or schedules were activated.

## Full offline verification and proof binding · 7f605e8

`scripts/offline_quality.py --full` exited `0` in `1,691.63s` on commit `7f605e88bcac8682a5b6da7676aade00270ef686` (`private/eval-a72416fcc1/report.json`). All `60` entries completed cleanly: `59 passed` and `1 known_findings` (the `8` existing tracked Python formatting findings), with `0` external attempts and `0` hosted inferences.

- `pytest`: `2,440 passed, 0 failed, 0 errors, 0 skipped` in `847.347s` (one existing Starlette TestClient deprecation warning).
- `vitest`: `21 passed, 0 failed, 0 pending` in `4.979s`.
- `playwright`: `15 passed` in `30.029s`.
- `rank-end-to-end`: `15` cases, `19` listings per case, `review_policy` `4/7/8`, `0/120` hard promotions, `0/95` false exclusions, median `22.75 ms`.
- `assistant`: `50/50` (`completion`, `grounded`, `no_effect`, `privacy`, `receipt`, `status`, `tools` all `50/50`; `LangGraph 1.3.5`, `real_inference: 0`).
- All connected journeys, benchmarks, worker recovery, rollback, restore, CSV, lock, stream, trace, extension contract and personal restart checks passed (`smoke`, `referrals`, `workspace`, `r3ingest`, `r3readers`, `command_replay`, `upgrade_replay`, `open_views`, `board`, `matching`, `rank-*`, `conversation`, `r7*`, `review_*`, `r8*`, `r9*`, `r10*`, `r11*`, `identity`, `listings_csv`, `workbench_lock`, `private_trace`, `assistant_stream`, `personal_restart`, `connected_journey`, `extension_contract`, `process`).

Bound verified commit-hashed proofs in `evaluation/capabilities_final.json` at `7f605e88bcac8682a5b6da7676aade00270ef686` for `CP003`, `CP010`, `CP013`, `CP058`, `CP113`, `CP125`, `CP127` and `CP170` (`offline_verified`), and refreshed synthetic proof bindings for `CP132`, `CP133` and `CP135` (`simulated`). Current register totals: `97 offline_verified`, `52 partial`, `19 simulated`, `8 externally_unverified`, `4 disabled`, `2 configuration_required`. `CP115` remains `partial` pending automated office layout verification outside the optional Windows Word check.

## Wave 1 local completion · CP055, CP064, CP145 and targeted contracts

- Fixed `app/workbench/discovery.py` (`CP055`) so a `partial` batch no longer overwrites `lastSuccess`; only `status == "captured"` advances `lastSuccess`.
- Extended `app/workbench/ranking.py` (`CP064`) to surface confirmed `experience` term overlap (`experiences`) alongside `projects`.
- Extended `app/workbench/insights.py` (`CP145`) to return `learning_priorities` ranking unconfirmed required skill deficits by source count.
- Added `backend/tests/test_remaining_local_capabilities.py` (registered in `config/publication_allowlist.json`) directly covering `CP008`, `CP009`, `CP033`, `CP046`, `CP047`, `CP050`, `CP053`, `CP055`, `CP063`, `CP064`, `CP090`, `CP103`, `CP145`, `CP154`, `CP164` and `CP177`.
- Verified with Ruff check/format clean and disposable PostgreSQL 17 integration suite: `211 passed, 0 failed` in `34.54s` across 12 test files (`test_remaining_local_capabilities.py`, `test_discovery_review.py`, `test_r4a_boards.py`, `test_r5_matching.py`, `test_r11_analytics.py`, `test_r12_diagnostics.py`, `test_workbench.py`, `test_opportunity_service.py`, `test_aurora_connected.py`, `test_aurora_phase3.py`, `test_b1_shared_decisions.py`, `test_b3_b4_completion.py`; one existing Starlette TestClient deprecation warning).
- Items requiring manual screen-reader/theme/zoom audits, optional office rendering, a second clean machine, or external credentials/infrastructure remain honestly labeled `partial`, `simulated`, `externally_unverified`, `disabled` or `configuration_required`.

## Wave 2 · Clean-room rehearsal, browser a11y/theme/motion and remaining local proofs

- `scripts/release_rehearsal.py --stage` passed end to end from an isolated clean tree outside the checkout (`788` hashes matched, offline frozen `uv sync --link-mode copy`, offline `npm ci --ignore-scripts`, production build, quick offline evaluation, `1440` and `390` connected student verification, `42`-table / `7`-file restore parity, clean shutdown, `0` external attempts, temp tree removed). Covers `CP002`, `CP006` and `CP157`.
- Added `backend/tests/test_wave2_local_proofs.py` (registered in `config/publication_allowlist.json`, Ruff clean, `10 passed in 0.89s`) covering `CP017`, `CP022`, `CP037`, `CP038`, `CP044`, `CP070`, `CP075`, `CP083`, `CP086`, `CP087`, `CP112`, `CP165` and `CP175`.
- Existing Playwright Chromium checks in `frontend/tests/e2e/workspace.spec.ts` (all `15` scenarios passed in the full run on `7f605e8`) cover `CP029`, `CP031` and `CP172` (keyboard navigation, dark/light/system themes, `reducedMotion: 'reduce'` with `0` running animations, axe scans at `1440` and `390`, and destination views).
- Honestly remaining outside local automation: `8` unblocked `partial` (`CP018`, `CP034`, `CP035`, `CP115`, `CP149`, `CP161`, `CP168`, `CP171`), `9` externally blocked `partial`, `19` `simulated`, `8` `externally_unverified`, `4` `disabled` and `2` `configuration_required`.

## Scoped recovery and restart protection

The local Settings panel distinguishes a missing, expired, insufficient, unavailable or current grant per owner and purpose (CP018). Its source is trusted host metadata. It does not load tokens or connect to Google. The view recovery test checks a synthetic expiry and disconnect, a membership denial, page two of search, an unfinished name and a company filter after reload (CP034). The browser retains a random tab identifier. The service holds at most 128 authenticated tab snapshots in memory for 30 minutes after the last write. Server restart, expiry or eviction discards these inputs. It does not autosave documents.

The focused PostgreSQL run passed 124 cases, including the scoped recovery module. Browser recovery and the separate synthetic outreach exercise passed. Interrupted private copies and calendar writes now hold conflicting retries after a restart (CP109, CP139). A bounded synthetic snapshot recovers an invalidated history cursor without dropping suppression (CP102). Manual labels record profile and policy context, reject ambiguous types and remain distinct from independent evaluation (CP149). Ranking reuses stable identities and per-request skill comparisons (CP171). No external service was activated. See the register for remaining proof requirements.

## Extension review and publication checks

The isolated extension test opened the packaged popup, issued and revoked a synthetic offer, saved a preview once in Companies and rejected replay. A second confirmation limits practice assistance to the displayed role. Cancel leaves the input empty and changing the role invalidates the confirmation. The renderer check of the fill function is separate from the native toolbar exercise in `scripts/verify_toolbar.py` (CP161). No submission or external request occurred.

The release scanner batches Git reads in groups of at most 128 objects with a 4 MiB target, reading oversized objects individually. Every requested object must have the expected identifier, type, byte length and delimiter. Truncation, substitution, malformed output and extra bytes stop publication. All 21 targeted release tests passed, including binary data across a batch boundary.

## Pending ranking edits and clean setup

A browser regression reproduced a save while navigating back to the first group page. Only an explicit search can now supply a name. The connected paging case checks a database with 42 recorded rows, 14 bookmarks, pending names through page changes, navigation and reload, and an unapplied grouping in both directions across a 30-row report boundary. The fixture first proves zero observed roles in the operational report. Only the disposable simulation admits the 42 recorded observations. The release rehearsal now reopens personal mode twice and exercises the rollback command inside the clean installation.

For CP161, two temporary Edge sessions exercised the real toolbar with the unchanged activeTab and scripting permissions. The capture copied the selected words and public path once and omitted the neighboring sentence, query and fragment. The initial listing window timed out before inspection, so the capture was checked separately. The practice session visibly left the field empty on Cancel. Confirmation filled only the synthetic role and the harness verified zero submissions. The temporary profiles closed without changing installed extensions.

## Assistant follow-up during a streamed reply

The automation editor occasionally lost the next Enter press between a streamed clarification and its confirmation. The normal check and a controlled 750 ms delay before the final frame both reproduced this. A new explicit submission can now wait on the active reply in the same composer. It must be different, still unedited and still in the current conversation and workspace revision. It requires the exact latest confirmed turn. Editing, closing, cancellation, a STOP transition, expiry, interrupted streams or a failed read prevent continuation. Only the existing local assistant route handles the question. The follow-up does not confer execution authority.

The stream test exercises revocation, editing and double Enter. Both normal and delayed editor checks passed at 1440 and 390 pixels with zero outside attempts. The saved rule was inactive. The browser tests made no change to a deployed service.

## Windows daily use and current evidence

The [local verification record](LOCAL_ACCEPTANCE.md) separates the full suite on `8771d80` from the subsequent desktop launcher checks. Use [the personal guide](PERSONAL_WORKSPACE.md) for the shortcut, recovery and export location.

Five additional offline proofs bring the count to 137. CP018 covers scoped grant metadata, expiry and denial. CP034 covers paging, pending edits and scoped reload recovery. CP115 passed rendering in Word 16 with two synthetic DOCX controls. Each retained the expected document parts, one page, reviewed words and one intended link. CP161 passed the Edge selection and practice controls with zero submissions. CP168 passed clean setup, repeated personal launch and rollback. Live grants and distribution to other systems remain separate.

A keyboard pass reached all nine sidebar destinations from the skip link and opened and dismissed the assistant in both themes. Independent screen-reader testing remains open for CP035. CP149 lacks independent temporal labels. CP171 still needs target hardware acceptance. The remaining integration dependencies are listed per capability.

## Local model and integration checks

Revision `6c37804` verified CP066 with the pinned CPU model and CP108 with an offline Studio preview and a separately authorized two-read public GitHub check. The [integration report](LOCAL_INTEGRATIONS.md) records per-method results, the Google permission fix, independent Celery delivery and remaining gates. The register now lists 139 offline verifications and 43 other statuses. No recurring job, external provider grant or public deployment was activated.
