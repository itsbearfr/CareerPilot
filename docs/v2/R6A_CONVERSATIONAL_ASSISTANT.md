# R6A · Conversational assistant

Starting revision `b52d2fc5ddc66483a2a45be473cf0e809a51eb7b` on careerpilot-v2, directly after R5A. All exercises used private synthetic data. No schema, credential, consent, schedule, provider or operational database changes.

## Owners and before measurements

- The connected overview LocalCommand and opportunity actions call the Pinia conversation store. ConversationPanel owns the dock, full dialog and mobile view. The sample AssistantPanel stays separate. Search continues through the existing workspace controls. Ask assistant sends the text into the current thread. New conversation explicitly clears the prior target.
- GET and POST /api/v2/aurora/assistant live in dashboard/aurora_assistant.py. The existing Workspace.change_in locks the operator planning row in the authenticated owner's database. The verified host binds account and workspace and revalidates commits and responses. The existing 60-turn chat log, conversation.history window, local titles, legacy protection and delete controls remain. There is no separate archive operation to activate. The panel pages older messages and conversations within that retained log.
- R5 used workbench/planner.interpret, planner.resolve and ranking.rank. Position follow-ups checked the last answer and reconstructed the full catalogue lookup. The selected CV used studio.build on confirmed non-demo facts. The local enquiry path created only an answer preview with no recipient. Neither had execution authority. workbench.rules uses the shared Spec for inactive previews. [R5 admission and scoring](R5A_MATCHING_CONTRACT.md) remain authoritative.
- The legacy operator entry point /api/product/assistant/chat calls assistant/api.py and service.Workspace.chat. conversation.resolve scopes context and intents.intent parses explicit commands. Workspace.request_outreach validates the request and delegates through outreach_bridge to existing operation controls only when separately authorized. operations.snapshot, private document sources and retrieval.retrieve run before legacy chat decides its route. intelligence.runtime and the separate typed-chat grant remain outside the new preview interface. Public research has its own payload contract. No text from Aurora, a model, an uploaded file or a retrieved record is forwarded as an execution command.
- Before editing, 2,120 Python identities matched the previous full run. Vitest and Playwright listed 11 and 15. Four board journeys and two matching journeys are separate runners. Three authenticated tests failed on the unchanged runtime. Asking for unknowns and Python lost the original matches, including unknown pay produced zero roles, and the API rejected a turn operation ID.
- At 10,000 fictional listings the original chat API made 21 SQL calls per search, comparison or CV request. It built a complete dashboard snapshot, loaded application cases, projected the catalogue and read it again for the actual question. Comparison and CV ran no fresh rank pass but did rebuild global lookups. A separate transcript GET could load all listings. The planning JSON still contains private document metadata and local state. Avoiding dashboard projection does not make reading that JSON free. The connected route does not synchronize a mailbox.

## Current interaction and data contract

Each authenticated question is bound to the current workspace and profile versions. A client-generated operation ID and a server-generated turn ID distinguish delivery retries from new questions. Receipts store a payload digest and result in the same owner's assistant record, bounded at 120. A retry with identical content returns its old acknowledgement. Reusing the operation ID with different content or sending a stale write returns 409. No external task can resume. Legacy callers may omit the operation ID and retain their revision checks.

The server keeps a typed memory per retained thread with a validated Spec, preceding filter edit, current page, origin turn, ordered reference groups, selected role and evidence revisions. It stores bounded results and provenance, without full catalogue copies. One rank pass builds a request-local key index. A position is only a lookup hint. Both canonical identity and the listing fingerprint are checked before reuse. A changed order can require rebuilding an authorized index. Board alias and visibility checks still run for configured boards. A changed profile, vanished role or changed evidence requires fresh review. An employer ordinal counts normalized distinct companies. An empty group cannot borrow an item from another page.

“Only remote ones”, “Include unknown pay”, “Require Python”, “Undo filter”, “Reset filters” and page navigation update only the active conversation. Personal preferences and facts remain unchanged. Review and excluded rows keep reasons, pay uncertainty, technical overlap, project signals, preference and separate readiness. Python mentions are tested on listing text. The comparison uses overlap with confirmed project wording and labels that inference. Check evidence reads a referenced record inside the authenticated application. The evidence endpoint checks the turn, key and current fingerprint. Review profile evidence opens the existing profile screen. The conversation remains selectable on return.

A CV preview uses confirmed studio evidence. The local enquiry has no recipient, attachment or delivery state. Portal-only routes block the enquiry. Aggregator leads require original-source review. The printed binding identifies a historical preview, never an approval. The assistant does not infer prior Redis experience from a vacancy. Closing the panel stops waiting and aborts the browser request. An already committed private history entry may remain. Inspect history before starting a new turn. Stale replies cannot switch the visible thread.

## Windows demo and verification

From Windows PowerShell with the existing locked tools and PostgreSQL runtime, run the following. No installation is needed.

```powershell
Set-Location -LiteralPath D:\CareerPilot-V2
$env:PYTHONUTF8 = '1'
$env:npm_config_offline = 'true'
$env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path private/phase5/browsers).Path
& npm.cmd --prefix frontend run build
& .\.venv\Scripts\python.exe scripts\conversation_smoke.py
```

Append `--demo` to the last command for a headed session in the installed Chrome. Click Ask assistant on the prepared overview question. Close its tab to discard the fixture. The automated command also reorders the catalogue, spawns a fresh application process and verifies reopening. It exercises desktop dark and mobile light with reduced motion, scoped axe, keyboard and width checks.

1. Find remote AI or backend internships paying at least ₹25,000 a month and open to 2028 graduates in India.
2. Show the ones with unknown pay separately. Which roles actually mention Python?
3. Compare the first two matches and explain which one fits my projects better.
4. Prepare a CV for the second one and draft an enquiry about the start date. Don't send anything.
5. Where did you get that claim about my Redis experience?
6. After reopening the named thread in History, ask “What’s still missing before I can apply?”

The second role is Example monthly. The listing pays ₹30,000/month, lacks a start date and mentions Redis. Confirmed Python, FastAPI and SQL support the preview. Redis remains unconfirmed. The separate Example threshold fixture is portal-only. An independent R5 catalogue reset checks exact identities and reasons against ranked search. Default 4/7/8, including unknown compensation 9/2/8, requiring Python 4/7/8 and raising the minimum to ₹55,000 0/4/15. Both exclusion pages are checked.

For rollback set CAREERPILOT_AURORA_CONVERSATION to 0 before launching an isolated backend. The original connected answer path and protected legacy history remain usable. No migration, history rewrite or execution grant is required. Re-enable only in the intended local process.
