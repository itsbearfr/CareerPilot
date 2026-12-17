"use strict";

const $ = id => document.getElementById(id);
const A = "/api/product/assistant";
let data = {}, assistant = {}, operations = {}, alerts = [], portalRoutes = [];
let currentView = "chat", currentPage = 1, jobScope = "active", busy = false;
let conversationId = crypto.randomUUID();
let mutation = Promise.resolve(), noticeTimer, catalogPolling = false, pendingChat = null;
const icons = {
  chat: "M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9H13a8.5 8.5 0 0 1 8 8v.5Z",
  search: "M21 21l-5-5M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0Z",
  file: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8l-6-6Zm0 0v6h6M8 13h8M8 17h5",
  bell: "M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4",
  spark: "m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5L12 3Z",
  lock: "M6 11h12v10H6V11Zm3 0V7a3 3 0 0 1 6 0v4M12 15v2",
  settings: "M9 3h6l.7 3 2.6 1.5 2.9-.9 3 5.2-2.2 2.1v3l2.2 2.1-3 5.2-2.9-.9-2.6 1.5-.7 3H9l-.7-3-2.6-1.5-2.9.9-3-5.2L2 16v-3L-.2 10.9l3-5.2 2.9.9L8.3 5 9 3M15 14a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
  refresh: "M20 7v5h-5M4 17v-5h5M6 6a8 8 0 0 1 13 3M5 15a8 8 0 0 0 13 3",
  close: "m6 6 12 12M6 18 18 6", plus: "M12 5v14M5 12h14",
  arrow: "M12 19V5m-6 6 6-6 6 6", link: "m10 13 4-4M8 15l-1 1a4 4 0 0 1-6-6l5-5a4 4 0 0 1 6 0M16 9l1-1a4 4 0 0 1 6 6l-5 5a4 4 0 0 1-6 0",
  clock: "M12 8v5l3 2M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z",
  sun: "M12 2v2M12 20v2M2 12h2M20 12h2m-3-9-1.5 1.5M6.5 17.5 5 19m14 0-1.5-1.5M6.5 6.5 5 5M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0Z",
  bookmark: "M6 3h12v19l-6-4-6 4V3Z", mail: "M3 5h18v14H3V5Zm0 1 9 7 9-7"
};
// Fixed local icon paths only; user/source content is always inserted as text.
function icon(name) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", name === "settings" ? "-2 1 28 28" : "0 0 24 24");
  s.setAttribute("class", "icon"); s.setAttribute("aria-hidden", "true");
  const p = document.createElementNS(s.namespaceURI, "path"); p.setAttribute("d", icons[name] || icons.file); s.append(p); return s;
}
document.querySelectorAll("[data-icon]").forEach(n => n.replaceChildren(icon(n.dataset.icon)));
function el(tag, text, cls) { const n = document.createElement(tag); if (text !== undefined) n.textContent = String(text); if (cls) n.className = cls; return n; }
const label = s => String(s || "Unknown").replaceAll("_", " ").replace(/^./, x => x.toUpperCase());
function fmt(value, short = false) {
  if (!value) return "Not recorded";
  if (!/^\d{4}-\d{2}-\d{2}(T.*)?$/.test(String(value))) return String(value) + " (time unconfirmed)";
  const d = new Date(value.length === 10 ? value + "T00:00:00+05:30" : value);
  return Number.isNaN(d.getTime()) ? "Time unconfirmed" : new Intl.DateTimeFormat("en-IN", {dateStyle: short ? "medium" : "medium", ...(!short && value.length > 10 ? {timeStyle: "short"} : {}), timeZone: "Asia/Kolkata"}).format(d) + (!short && value.length > 10 ? " IST" : "");
}
function notice(message) { clearTimeout(noticeTimer); $("notice").textContent = message; $("notice").hidden = false; noticeTimer = setTimeout(() => $("notice").hidden = true, 6500); }
async function api(path, body) {
  const r = await fetch(path, {method: body === undefined ? "GET" : "POST", headers: body === undefined ? {} : {"Content-Type": "application/json"}, body: body === undefined ? undefined : JSON.stringify(body)});
  if (r.status === 401) throw Error("Your session expired. Reopen the private CareerPilot launcher.");
  const d = await r.json(); if (!r.ok) throw Error(typeof d.detail === "string" ? label(d.detail) : "Please check the entered information."); return d;
}
function button(text, fn, cls) { const b = el("button", text, cls); b.type = "button"; b.onclick = async () => { b.disabled = true; try { await fn(); } catch (e) { notice(e.message); } finally { b.disabled = false; } }; return b; }
function link(url, text, cls) {
  const a = el("a", text, cls);
  try { const u = new URL(url, location.origin); if ((u.protocol === "https:" || u.origin === location.origin && /^\/api\/product\//.test(u.pathname)) && !u.username && !u.password) { a.href = u.href; a.target = "_blank"; a.rel = "noopener noreferrer"; } } catch {}
  return a;
}
function detail(title, ...children) { const d = el("details"); d.append(el("summary", title), ...children); return d; }
function empty(root, text) { root.replaceChildren(el("div", text, "empty")); }
function lines(values) { const ul = el("ul"); (values || []).forEach(v => ul.append(el("li", typeof v === "string" ? v : v.value || v.text || label(v.kind)))); return ul; }
function technical(title, value) { return detail(title, el("pre", typeof value === "string" ? value : JSON.stringify(value, null, 2))); }
const reasonNames = {
  candidate_exact_dates: "Your exact start or end date still needs confirmation.",
  candidate_weekly_hours: "Your maximum weekly hours for this campaign are not yet confirmed.",
  employer_exact_dates: "The employer has not confirmed the internship dates.",
  employer_hours: "The employer has not confirmed working hours or time-zone overlap.",
  mandatory_employer_terms_not_fully_reviewed: "Some mandatory employer requirements still need review.",
  stipend_unconfirmed: "Pay has not been confirmed.",
  summer_2027_intake_unconfirmed: "Summer 2027 availability has not been confirmed by the employer.",
  six_month_duration_unconfirmed: "A six-month duration has not been confirmed.",
  work_mode_unconfirmed: "The employer has not confirmed remote, hybrid or onsite working.",
  remote_country_unconfirmed: "The employer has not confirmed whether this remote role accepts applicants in India.",
  remote_exception_requires_employer_confirmation: "Remote work from India needs the employer's confirmation.",
  onsite_or_relocation_confirmation: "The onsite location needs checking against your preferences.",
  work_authorization_and_sponsorship_unconfirmed: "Work authorization or sponsorship requirements need checking.",
  mandatory_skills_need_confirmation: "Some required skills are not established in your verified profile.",
  verified_matching_resume_missing: "A verified résumé for this type of role is still needed.",
  graduation_year_mismatch: "The required graduation year does not match your profile.",
  advanced_degree_required: "The role requires an advanced degree that is not in your profile.",
  required_foreign_work_authorization_absent: "The role requires foreign work authorization you do not have.",
  remote_country_excluded: "The employer's remote-work locations do not include India.",
  start_before_available: "The required start date is earlier than your availability.",
  end_exceeds_availability: "The required end date is later than your confirmed availability.",
  hours_per_week_exceeds_availability: "The required weekly hours exceed your availability.",
  hours_per_day_exceeds_availability: "The required daily hours exceed your availability.",
  duration_months_exceeds_availability: "The required duration exceeds your confirmed availability.",
  six_month_duration_mismatch: "The advertised duration differs from your six-month preference.",
  six_month_campaign_requires_remote: "This college-time campaign needs a remote role.",
  past_season: "This listing is for an earlier internship season.",
  winter_not_summer: "This is a winter intake, rather than Summer 2027.",
  deadline_passed: "The advertised application deadline has passed.",
  closed: "The posting is marked closed.",
  exact_visible_and_mailto_required: "The exact email address is not confirmed in both the page text and its email link.",
  contact_batch_get_limit: "The website-check budget ran out before verification finished.",
  contact_host_limit: "The per-site request limit was reached.",
  redirect_host_policy_unverified: "A website redirect still needs its destination's access-policy check.",
  unsupported_robots_rule: "The site's access rules need review before automated checks can continue.",
  robots_denied: "The site's access policy blocks this check.",
  automated_access_restricted: "The site restricts automated access.",
  specific_candidate_alignment_unverified: "The available page does not establish a match with your verified skills.",
  company_technical_relevance_unverified: "The available page does not establish relevant technical work.",
  no_published_hiring_contact: "No suitable published hiring contact was found.",
  http_404: "The source page was not found.", http_403: "The site denied access.",
  http_401: "The source requires authentication.", http_451: "The source is unavailable due to an access restriction.",
  dns_failed: "The website address could not be resolved.",
  request_deadline: "The website did not respond within the time limit.",
  TimeoutError: "The website did not respond within the time limit.",
  SSLCertVerificationError: "The website's secure connection could not be verified.",
  unsupported_content_type: "The source did not return a supported page format.",
  unsafe_canonical_redirect: "The redirect did not meet the approved destination rules.",
  http_307: "A temporary redirect needs review.", http_302: "A temporary redirect needs review.",
  response_size: "The page exceeded the safe download size.",
  official_contact_evidence_stale: "The contact's official source needs a fresh check.",
  existing_company_correspondence_hold: "Existing company correspondence needs review before another email.",
};
function reasonText(value) {
  const code = String(value || "");
  if (code === "candidate_exact_dates") {
    const av = data.profile?.availability?.[$("track").value];
    if (av?.start?.status === "verified" && av?.end?.status !== "verified") return "Your final end date is not yet confirmed.";
  }
  return reasonNames[code] || label(code);
}
const readableText = value => String(value || "").replaceAll("\\n", "\n").replaceAll("\\t", " ");
function requirementsView(j = {}) {
  const root = el("div");
  const headings = {employer_and_team: "About the company", role: "The role", responsibilities: "What you would do", required_qualifications: "Required experience", preferred_qualifications: "Helpful experience"};
  for (const [k, v] of Object.entries(j.outline || {})) if (v) root.append(detail(headings[k] || label(k), el("p", readableText(v), "safe-text")));
  if (j.requirements?.length) root.append(el("h4", "Details found in the listing"), lines(j.requirements.map(r => {
    const kind = {date: "Date mentioned (purpose needs checking)", required_skill: "Skill mentioned", preferred_skill: "Preferred skill"}[r.kind] || label(r.kind);
    const evidence = r.evidence === "not_established" ? " — not established in your CV" : r.evidence === "supported_term" ? " — also mentioned in your CV; proficiency still needs checking" : "";
    return kind + ": " + readableText(r.value) + evidence;
  })));
  if (j.unknown?.length) root.append(el("p", "Not stated: " + j.unknown.map(label).join(", ") + ".", "caption"));
  root.append(el("p", "Missing employer details do not automatically rule out a role. Your answers must still use confirmed facts.", "caption"));
  return root;
}
function comparisonView(title, value) {
  return detail(title, el("p", (value.unchanged_lines ?? 0) + " text lines unchanged."), detail("Added or changed wording", lines(value.new_or_changed)), detail("Removed or reworded", lines(value.removed_or_reworded)), el("p", "Text differences need review; they do not by themselves prove a factual conflict.", "caption"));
}
function metrics(root, values) { root.replaceChildren(...values.map(([n, text]) => { const c = el("div"); c.append(el("strong", n), el("small", text)); return c; })); }
function setting(root, title, value) { const r = el("div", undefined, "setting-row"); r.append(el("span", title), el("strong", value)); root.append(r); }
const titles = {chat: "Your assistant", discover: "Opportunities", documents: "My CV", updates: "Updates"};
function view(name) {
  if (!titles[name]) return;
  currentView = name;
  document.querySelectorAll(".view").forEach(n => n.hidden = n.id !== name);
  document.querySelectorAll("[data-view]").forEach(n => { const selected = n.dataset.view === name; n.classList.toggle("active", selected); selected ? n.setAttribute("aria-current", "page") : n.removeAttribute("aria-current"); });
  $("title").textContent = titles[name]; window.scrollTo(0, 0);
}
document.querySelectorAll("[data-view]").forEach(n => n.onclick = () => view(n.dataset.view));
document.querySelectorAll("[data-open]").forEach(n => n.onclick = () => $(n.dataset.open).showModal());
document.querySelectorAll("[data-close]").forEach(n => n.onclick = () => $(n.dataset.close).close());
document.querySelectorAll("dialog").forEach(d => d.addEventListener("click", e => { if (e.target === d) { const r = d.getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) d.close(); } }));
function action(name, payload) {
  mutation = mutation.catch(() => {}).then(async () => { await api("/api/product/actions", {action: name, expected_version: data.version, payload}); data = await api("/api/product"); renderDiscover(); renderProfile(); }); return mutation;
}
function match(j) {
  const m = j.matching?.find(x => x.track === $("track").value)?.application_policy;
  const r = portalRoutes.find(x => x.url === j.application_url);
  return m && r?.eligibility_conflicts?.length ? {...m, eligibility: "ineligible", preparation_permitted: false, eligibility_allows_authorized_submission: false, hard_conflicts: [...new Set([...(m.hard_conflicts || []), ...r.eligibility_conflicts])]} : m;
}
function selectContext(id, title) {
  for (const key of ["chat-context", "tailor-context"]) { const c = $(key); if (!Array.from(c.options).some(o => o.value === id)) c.append(new Option(title, id)); c.value = id; }
  $("context-panel").hidden = false; $("context-toggle").setAttribute("aria-expanded", "true"); $("context-toggle").replaceChildren(icon("link"), document.createTextNode("Job added"));
}
function jobCard(j) {
  const m = match(j), c = el("article", undefined, "job"), top = el("div", undefined, "company-row");
  top.append(el("span", j.company.slice(0, 2).toUpperCase(), "company-mark"), el("span", j.company));
  const saved = (data.saved || []).includes(j.key);
  const save = button("", async () => { if (!saved) { await action("save", {key: j.key}); notice("Saved to your opportunities."); } else notice("This opportunity is already saved."); }, "icon-button" + (saved ? " saved" : ""));
  save.append(icon("bookmark")); save.setAttribute("aria-label", (saved ? "Saved: " : "Save: ") + j.title); top.append(save);
  c.append(top, el("h3", j.title), el("p", j.location || "Location not specified", "job-location"));
  const chips = el("div", undefined, "chips");
  const names = {eligible: "Eligible", potentially_eligible: "Details to confirm", ineligible: "Not eligible"};
  chips.append(el("span", names[m?.eligibility] || "Not evaluated", "pill " + (m?.eligibility === "eligible" ? "good" : m?.eligibility === "ineligible" ? "danger" : "")));
  chips.append(el("span", j.stipend === "paid" ? "Paid" : j.stipend === "unpaid" ? "Unpaid" : "Pay not listed", "pill"));
  if (typeof m?.score === "number") chips.append(el("span", m.score + "/100 match", "pill"));
  c.append(chips);
  const explanation = !m ? "Eligibility has not yet been checked." : m.hard_conflicts?.length ? "A stated requirement conflicts with your confirmed profile or availability." : "Some details still need checking. Missing employer information alone does not rule out this role.";
  const more = detail("Role details", el("p", explanation), lines((m?.hard_conflicts?.length ? m.hard_conflicts : m?.information_gaps || []).map(reasonText)), el("p", "Captured " + fmt(j.observed_at) + "."));
  more.append(button((data.dismissed || []).includes(j.key) ? "Restore opportunity" : "Hide opportunity", () => action((data.dismissed || []).includes(j.key) ? "restore" : "dismiss", {key: j.key}), "job-dismiss")); c.append(more);
  const acts = el("div", undefined, "job-actions"); acts.append(link(j.application_url, "Open application ↗", "primary"), button("Ask about this role", () => { selectContext(j.application_url, j.company + " · " + j.title); $("chat-question").value = "Explain this job description"; view("chat"); $("chat-question").focus(); }, "text-button")); c.append(acts); return c;
}
function renderDiscover() {
  const status = data.catalog_status;
  $("catalog-freshness").textContent = status?.state === "database_read" ? "Auto-updates · Checked " + fmt(status.checked_at) : status?.state === "unavailable" ? "Database unavailable · showing last snapshot" : "Captured listings · details may change";
  const q = $("job-search").value.toLowerCase().trim();
  let rows = (data.jobs || []).filter(j => j.relevant);
  rows = rows.filter(j => $("hidden-filter").value === "only" ? (data.dismissed || []).includes(j.key) : !(data.dismissed || []).includes(j.key) && (jobScope !== "saved" || (data.saved || []).includes(j.key)));
  rows = rows.filter(j => (!q || [j.company, j.title, j.location].join(" ").toLowerCase().includes(q)) && (!$("eligibility-filter").value || match(j)?.eligibility === $("eligibility-filter").value) && (!$("stipend-filter").value || (j.stipend || "unknown") === $("stipend-filter").value) && (!$("mode-filter").value || (j.work_mode || "unknown") === $("mode-filter").value) && (!$("duration-filter").value || String(j.duration_months ?? "unknown") === $("duration-filter").value) && (match(j)?.score ?? 0) >= Number($("score-filter").value || 0));
  rows.sort((a, b) => Number(match(b)?.preparation_permitted || false) - Number(match(a)?.preparation_permitted || false) || (match(b)?.score || 0) - (match(a)?.score || 0));
  const pages = Math.max(1, Math.ceil(rows.length / 8)); currentPage = Math.max(1, Math.min(currentPage, pages));
  $("result-count").textContent = rows.length + " opportunities"; $("page-number").textContent = currentPage + " of " + pages; $("previous").disabled = currentPage === 1; $("next").disabled = currentPage === pages;
  $("discover-list").replaceChildren(...rows.slice((currentPage - 1) * 8, currentPage * 8).map(jobCard)); if (!rows.length) empty($("discover-list"), "No matches here yet. Try a broader search or different filters.");
}
function sources(items) {
  const ul = el("ul", undefined, "source-list");
  (items || []).forEach((s, i) => { const li = el("li"); li.append(link(s.url, s.title || s.reference || "Source " + (i + 1)), el("small", [label(s.status || "record"), s.reference, s.freshness || s.version].filter(Boolean).join(" · "))); ul.append(li); }); return detail("Sources & details", ul);
}
function jobExplanation(j) {
  const root = el("div"); if (j.job?.title) root.append(el("h3", j.job.title)); root.append(requirementsView(j));
  if (j.job?.url) root.append(link(j.job.url, "Original listing ↗"), el("p", "Captured " + fmt(j.job.captured_at), "caption")); return root;
}
function draftLinks(g) { const a = el("div", undefined, "actions"); a.append(link(A + "/download/" + g.id + "/pdf", "Download PDF", "download-link primary"), link(A + "/download/" + g.id + "/docx", "Word document", "download-link")); return a; }
function chatProse(text) {
  const root = el("div", undefined, "safe-text");
  // Model text is never HTML. Support simple lists/emphasis using text nodes only.
  let value = String(text || "");
  if ((value.match(/ \* /g) || []).length > 1) value = value.replace(/ \* /g, "\n• ");
  let list = null;
  for (const line of value.split(/\n+/).filter(x => x.trim())) {
    const bullet = line.match(/^\s*(?:[-*•]|\d+[.)])\s+(.+)$/);
    let node;
    if (bullet) { if (!list) { list = el("ul"); root.append(list); } node = el("li"); list.append(node); }
    else { list = null; node = el("p"); root.append(node); }
    const parts = (bullet ? bullet[1] : line).split(/(\*\*[^*\n]+\*\*)/);
    for (const part of parts) node.append(part.startsWith("**") && part.endsWith("**") ? el("strong", part.slice(2, -2)) : document.createTextNode(part));
  }
  return root;
}
function answerCard(question, result) {
  const c = el("article", undefined, "conversation"), a = el("div", undefined, "answer"); c.append(el("p", question, "question")); const brand = el("div", undefined, "answer-brand"); brand.append(icon("spark"), document.createTextNode("CareerPilot")); a.append(brand);
  if (result.outreach_action) {
    const r = result.outreach_action, box = el("div", undefined, "action-summary");
    const explanation = r.status === "held" && r.reason === "no_fresh_enrolled_contact_or_capacity" ? "No unsent company currently passes the contact-freshness and campaign capacity checks. No email was sent; scheduled verification continues." : result.text;
    box.append(el("h3", r.status === "completed" ? "Email request completed" : r.status === "reconciliation_required" ? "Check the outcome before retrying" : r.status === "preview" ? "Send through your campaign" : "Email request on hold"), el("p", explanation));
    if (r.candidates?.length) box.append(lines(r.candidates.map(x => x.company + " · " + x.recipient)));
    if (r.outcomes?.length) box.append(lines(r.outcomes.map(x => label(x.status))));
    box.append(el("p", "Your approved résumé, company history, opt-outs and daily limit are checked by the existing executor. No portal application is submitted.", "caption"));
    if (r.status === "preview") box.append(button("Ask to send 1 email", () => { $("chat-question").value = "Send 1 verified internship email"; $("chat-question").focus(); }, "primary"));
    a.append(box);
  } else if (result.records) {
    const r = result.records, m = el("div", undefined, "summary-metrics");
    a.append(chatProse(result.text || "Here’s what your campaign records show."));
    metrics(m, [[r.accepted_today ?? "—", "Sent today"], [r.effective_ceiling ?? "—", (r.outreach_weekdays_only === false ? "Daily limit" : "Weekday limit")], [r.followups_sent ?? "—", "Follow-ups, all time"]]); a.append(m);
    a.append(el("p", r.outreach_stop ? "Outreach is paused." : "Outreach is enabled. Each company still needs fresh contact and duplicate checks."));
    if (!r.fresh_monitoring) a.append(el("p", "Reply monitoring needs a fresh check. The absence of a recorded reply is not confirmation of no reply.", "caption"));
    const names = [...new Set((r.outreach_records || []).map(x => x.company))];
    if (names.length) a.append(el("p", "Companies in this view: " + names.slice(0, 10).join(", ") + "."));
    a.append(button("See email activity", () => { view("updates"); updateTab("email"); }, "text-button"));
    a.append(detail("Full activity details", el("p", "Sent means Gmail acceptance, not confirmed delivery. Application submissions: " + (r.portal_submitted ?? "unknown") + "."), el("p", "Daily limit includes follow-ups. Verified contact records are not a cleared sending queue."), lines((r.outreach_records || []).map(x => x.company + " · " + (x.status === "accepted" ? "Sent" : label(x.status)) + " · " + (x.delivery === "unknown" ? "Delivery unconfirmed" : label(x.delivery))))));
  } else if (result.model_result?.paragraphs?.length) {
    result.model_result.paragraphs.forEach(p => a.append(chatProse(p.text)));
    if (result.model_result.missing_evidence?.length) a.append(detail("What still needs checking", lines(result.model_result.missing_evidence)));
  } else a.append(chatProse(result.text || "Please review the source information below."));
  if (result.privacy_note) a.append(el("p", result.privacy_note, "caption"));
  if (result.job_explanation) a.append(detail("Job breakdown", jobExplanation(result.job_explanation)));
  if (result.opportunities?.length) { const list = el("div", undefined, "inline-results"); result.opportunities.slice(0, 5).forEach(j => { const row = el("div", undefined, "inline-result"); row.append(link(j.application_url, j.company + " · " + j.title), el("p", j.location || "Location unconfirmed"), el("small", (j.open_status || "Current opening not rechecked") + " · Seen " + fmt(j.observed_at, true))); if (j.requirements_to_check?.length) row.append(detail("Before you apply", lines(j.requirements_to_check.map(reasonText)))); row.append(link(j.application_url, "Open employer application ↗", "caption"), button("Discuss this role", () => { selectContext(j.application_url, j.company + " · " + j.title); $("chat-question").value = "Explain this role"; $("chat-question").focus(); }, "text-button")); list.append(row); }); a.append(list); }
  if (result.generated) a.append(draftLinks(result.generated), detail("Changes in this draft", lines(result.generated.change_summary)), el("p", "Draft for your review. Your outreach attachment is unchanged.", "caption"));
  if (result.prospects?.length) a.append(detail("Companies to explore (not advertised vacancies)", lines(result.prospects.map(x => x.company || x.name || x.official_website || "Company details unconfirmed"))));
  a.append(sources(result.sources), el("small", "Checked " + fmt(result.checked_at))); c.append(a); return c;
}
function showConversation(question, answer) { $("chat").classList.add("chat-compact"); $("chat-new").hidden = false; $("chat-history").append(answerCard(question, answer)); }
function renderHistory() {
  const root = $("history-list"); root.replaceChildren();
  const seen = new Set();
  [...(assistant.chat || [])].reverse().filter(item => { const id = item.conversation_id || "legacy"; if (seen.has(id)) return false; seen.add(id); return true; }).forEach(item => { const b = button("", () => { conversationId = item.conversation_id || "legacy"; $("chat-context").value = item.answer.context_id || ""; $("chat-history").replaceChildren(); (assistant.chat || []).filter(t => (t.conversation_id || "legacy") === conversationId).forEach(t => showConversation(t.question, t.answer)); $("history-dialog").close(); view("chat"); }, "history-item"); b.append(el("span", item.question), el("small", fmt(item.answer.checked_at))); root.append(b); });
  if (!root.children.length) empty(root, "Your conversations will appear here.");
}
function renderDocuments() {
  const docs = Object.values(assistant.documents || {}), base = assistant.documents?.[assistant.base_id];
  const root = $("base-summary"); root.replaceChildren(); const symbol = el("div", undefined, "document-symbol"); symbol.append(icon("file")); const body = el("div", undefined, "base-description");
  body.append(el("p", "YOUR CURRENT CV", "overline"), el("h3", base?.filename || "Add your CV to get started"), el("p", base ? "Version " + base.version + " · Private tailoring source" : "Upload a PDF or Word document, then review it.", "muted")); root.append(symbol, body, el("span", base ? "Approved base" : "No base selected", "pill " + (base ? "good" : "warn")));
  const chosen = $("chat-context").value, tailored = $("tailor-context").value;
  for (const key of ["chat-context", "tailor-context"]) { const c = $(key); c.replaceChildren(new Option(key === "chat-context" ? "No job selected" : "Select a job", "")); (assistant.job_options || []).forEach(j => c.append(new Option(j.title + (j.full_jd ? "" : " · description incomplete"), j.id))); docs.filter(d => d.kind === "jd").forEach(d => c.append(new Option(d.filename, d.id))); }
  if (chosen) selectContext(chosen, chosen); if (tailored) { if (![...$("tailor-context").options].some(o => o.value === tailored)) $("tailor-context").append(new Option(tailored, tailored)); $("tailor-context").value = tailored; }
  $("document-list").replaceChildren(); $("library-summary").textContent = "All files & versions (" + docs.length + ")";
  docs.reverse().forEach(d => {
    const row = el("div", undefined, "file-entry"); row.append(el("h3", d.filename), el("p", "Version " + d.version + " · " + (d.kind === "cv" ? "CV" : d.kind === "jd" ? "Job description" : "Research") + " · " + (d.id === assistant.base_id ? "Current base" : label(d.status)), "caption"));
    if (d.kind === "cv") row.append(link(A + "/download/" + d.id + "/original", "Download original", "download-link"));
    if (d.comparison) row.append(comparisonView("Compare with current CV", d.comparison));
    if (d.profile_comparison) row.append(comparisonView("Compare with approved facts", d.profile_comparison));
    row.append(technical("Extracted text", d.text || d.sections), technical("File details", {sha256: d.sha256, extraction: d.extraction_status}));
    if (d.kind === "cv" && d.id !== assistant.base_id && d.extraction_status === "readable") {
      const choices = detail("Use this version for tailoring"), choice = el("label", undefined, "approval-choice"), check = document.createElement("input"); check.type = "checkbox"; choice.append(check, document.createTextNode("I reviewed the changed facts. Use this as my local base only; keep approved profile facts and the outreach attachment unchanged."));
      const b = button("Use as local base", async () => { await api(A + "/base", {document_id: d.id, sha256: d.sha256, reviewed_changes: check.checked}); await refreshAssistant(); notice("Local tailoring base updated. Outreach attachment unchanged."); }); b.disabled = true; check.onchange = () => b.disabled = !check.checked; choices.append(choice, b); row.append(choices);
    }
    if (d.kind === "jd") row.append(button("Tailor to this job", () => { selectContext(d.id, d.filename); $("tailor-panel").hidden = false; $("tailor-panel").scrollIntoView({block: "nearest"}); }));
    $("document-list").append(row);
  });
  const generated = Object.values(assistant.generated || {}).sort((a, b) => b.generated_at.localeCompare(a.generated_at));
  const list = $("generated-list"); list.replaceChildren();
  const draftCard = d => { const c = el("article", undefined, "document-row"); c.append(el("h3", d.jd?.title || "Tailored CV"), el("p", "Draft · " + fmt(d.generated_at, true) + " · Base version " + d.base_version, "caption"), draftLinks(d), detail("What changed", lines(d.change_summary)), detail("Job details to review", requirementsView(d.requirements_and_gaps)), el("p", "Compare the downloaded draft with your original CV before using it. Your approved email attachment has not changed.", "caption")); return c; };
  generated.slice(0, 3).forEach(d => list.append(draftCard(d)));
  if (generated.length > 3) list.append(detail("Older versions (" + (generated.length - 3) + ")", ...generated.slice(3).map(draftCard)));
  if (!generated.length) empty(list, "Your tailored versions will appear here. Choose a job to create your first draft.");
}
function renderProfile() {
  const p = data.profile || {}, candidate = p.candidate || {}, root = $("profile-facts"), dl = el("dl", undefined, "facts");
  const fact = f => f?.status === "verified" ? (Array.isArray(f.value) ? f.value.join(", ") : String(f.value ?? "Unconfirmed")) : "Unconfirmed";
  for (const [key, name] of [["full_name", "Name"], ["degree", "Education"], ["graduation_year", "Graduation"], ["residence_country", "Based in"], ["skills", "Skills"]]) dl.append(el("dt", name), el("dd", fact(candidate[key])));
  root.replaceChildren(dl); $("availability").replaceChildren();
  for (const [key, value] of Object.entries(p.availability || {})) $("availability").append(detail(label(key), el("p", "Start: " + fact(value.start) + " · End: " + fact(value.end)), el("p", "Weekly hours: " + fact(value.max_hours_per_week))));
  $("profile-answers").replaceChildren(detail("Approved screening answers", ...(p.answers || []).map(a => detail(a.question, el("p", fact(a.answer))))));
  for (const [key, value] of Object.entries(data.preferences || {})) if ($("preferences").elements[key]) $("preferences").elements[key].value = value;
}
function renderOperations() {
  const r = operations, active = r.outreach_stop === false && r.expiry && new Date(r.expiry) > new Date();
  $("campaign-short").replaceChildren(el("span", undefined, "dot " + (active ? "live" : "warn")), document.createTextNode(active ? "Your outreach is active" : "Outreach needs attention"));
  $("campaign-caption").textContent = (r.accepted_today ?? "—") + " / " + (r.effective_ceiling ?? "—") + " emails today · " + (r.fresh_monitoring ? "Replies checked recently" : "Reply monitoring needs a check");
  metrics($("outreach-stats"), [[r.accepted_today ?? "—", "Sent today"], [r.effective_ceiling ?? "—", (r.outreach_weekdays_only === false ? "Daily limit" : "Weekday limit")], [r.accepted_total ?? "—", "Sent, all time"]]);
  $("email-summary").textContent = (r.outreach_remaining ?? "Unknown") + " slots remaining today, including follow-ups. This is capacity, not a list of cleared recipients.";
  let verification = $("contact-readiness");
  if (!verification) { verification = el("div", undefined, "card"); verification.id = "contact-readiness"; $("email-summary").after(verification); }
  const checks = Object.values(r.contact_verification || {}), held = checks.filter(x => x.status === "held"), reasons = new Map();
  held.forEach(x => reasons.set(x.reason, (reasons.get(x.reason) || 0) + 1));
  verification.replaceChildren(el("h3", "Why a company may not be ready"), el("p", "An available email slot is not a verified recipient. Each company needs current official contact evidence, a relevant reason to contact them, and fresh history and opt-out checks."));
  if (checks.length) verification.append(el("p", checks.length + " saved contact checks · " + held.length + " awaiting verification. Previously verified evidence also needs refreshing before use.", "caption"), detail("What is holding contact checks", lines([...reasons].sort((a, b) => b[1] - a[1]).map(([reason, count]) => count + " · " + reasonText(reason)))));
  verification.append(el("p", "Scheduled checks continue automatically. Your approved résumé remains attached to suitable enquiries; the daily limit includes follow-ups.", "caption"));
  const root = $("contacts"); root.replaceChildren();
  [...(r.outreach_records || [])].sort((a, b) => (b.accepted_at || "").localeCompare(a.accepted_at || "")).forEach(x => {
    const row = el("div", undefined, "activity-row"), symbol = el("div", undefined, "company-mark"); symbol.append(icon("mail")); const body = el("div", undefined, "activity-body");
    body.append(el("h3", x.company), el("p", (x.kind === "followup" ? "Follow-up" : "Internship enquiry") + " · " + fmt(x.accepted_at)));
    const status = x.delivery === "bounced" ? "Bounced" : x.status === "accepted" ? "Sent" : label(x.status);
    body.append(el("p", x.delivery === "unknown" ? "Delivery not confirmed" : "Delivery: " + label(x.delivery)));
    if (x.url && !x.url.endsWith("#all/")) body.append(link(x.url, "View message ↗", "caption"));
    row.append(symbol, body, el("span", status, "pill " + (status === "Bounced" ? "danger" : status === "Sent" ? "good" : "warn"))); root.append(row);
  }); if (!root.children.length) empty(root, "No recorded email activity yet.");
  const messages = $("response-list"); messages.replaceChildren();
  (r.messages || []).slice(0, 12).forEach(m => { const d = detail(m.subject || label(m.category), el("p", label(m.category) + " · " + fmt(m.received_at), "caption"), el("p", m.body, "safe-text"), link(m.url, "Open original email ↗")); d.className = "message-row"; messages.append(d); });
  if (!messages.children.length) empty(messages, "No synchronized responses to show. Monitoring coverage appears in Settings.");
  $("followup-list").replaceChildren();
  (r.followups || []).forEach(f => { const parent = (r.outreach_records || []).find(x => x.id === f.parent_operation_id); const blocked = parent?.delivery === "bounced" || parent?.monitoring?.followup_stop; setting($("followup-list"), (parent?.company || "Company") + " · Follow-up " + f.sequence, blocked ? "Stopped — response or suppression" : fmt(f.due_at) + " · " + label(f.status)); });
  $("drafts").replaceChildren(el("p", "Drafts require explicit approval before dispatch.", "caption"));
  const settings = $("campaign-settings"); settings.replaceChildren(); setting(settings, "Outreach", active ? "Active" : "Paused / unavailable"); setting(settings, r.outreach_weekdays_only === false ? "Daily email limit" : "Weekday email limit", r.effective_ceiling ?? "Unknown"); setting(settings, "Campaign ends", fmt(r.expiry)); setting(settings, "Application automation", r.application_stop ? "Paused" : "Check campaign service"); setting(settings, "Last recorded cycle", fmt(r.data_current_through));
  const tech = $("technical-details"); tech.replaceChildren(el("p", modelLabel()), el("p", "Operational totals come from the campaign ledgers. History and unknown legacy activity are preserved."), el("p", r.fresh_monitoring ? "Current coverage for monitored campaign threads is complete." : "Monitoring is stale or incomplete; unseen replies may exist."), technical("Current safeguards", {application_stop: r.application_stop, outreach_stop: r.outreach_stop, scope: r.budget_scope, holds: r.hold_reason, source_status: r.source_status}));
}
function updateTab(name) {
  $("attention-panel").hidden = name !== "attention"; $("email-panel").hidden = name !== "email";
  document.querySelectorAll("[data-update-tab]").forEach(n => { const active = n.dataset.updateTab === name; n.classList.toggle("active", active); n.setAttribute("aria-pressed", String(active)); });
}
function renderAlerts() {
  const real = alerts.filter(a => !a.test), root = $("assistant-alerts"); root.replaceChildren();
  $("updates-badge").textContent = real.length; $("updates-badge").hidden = !real.length; $("attention-count").textContent = real.length ? "(" + real.length + ")" : "";
  real.forEach(a => {
    const c = el("article", undefined, "alert-card"), full = readableText(a.source_wording) || "Review the original message for details.";
    const wording = full.replace(/\[image:[^\]]*\](?:\s*<https?:\/\/[^>]*>)?/gi, "").replace(/\n{3,}/g, "\n\n").trim();
    c.append(el("span", label(a.kind), "pill warn"), el("p", wording.length > 220 ? wording.slice(0, 220).trimEnd() + "…" : wording, "safe-text alert-preview"));
    if (wording.length > 220 || wording !== full) c.append(detail("Read full message", el("p", full, "safe-text")));
    const timed = ["interview_invitation", "availability_request", "confirmed_meeting", "reschedule", "assessment_deadline", "application_deadline", "reminder"].includes(a.kind);
    if (timed) c.append(el("p", a.confirmed_at ? "Time stated in the message: " + fmt(a.confirmed_at) : "Check the message for the date and time. Nothing has been booked automatically.", "caption"));
    else if (a.source_received_at) c.append(el("p", "Received " + fmt(a.source_received_at), "caption"));
    const actions = el("div", undefined, "actions"); if (a.source_url) actions.append(link(a.source_url, "Read original message ↗")); actions.append(button("Dismiss", async () => { await api(A + "/alerts", {action: "acknowledge", id: a.id}); await refreshAlerts(); }, "text-button")); c.append(actions); root.append(c);
  });
  if (!real.length) empty(root, "You’re all caught up on saved alerts. We’ll show new requests and deadlines here.");
}
function notificationStatus() { $("notification-status").textContent = !("Notification" in window) ? "Notifications unavailable in this browser." : Notification.permission === "granted" ? "Enabled while this dashboard is open." : Notification.permission === "denied" ? "Blocked in browser settings. Updates remain available here." : "Optional. Your dashboard keeps updates even without popups."; }
async function refreshAlerts() {
  alerts = (await api(A + "/alerts")).alerts; renderAlerts(); notificationStatus();
  if (!("Notification" in window) || Notification.permission !== "granted") return;
  for (const a of alerts.filter(x => !x.test && !x.browser_claimed)) { const claim = await api(A + "/alerts", {action: "claim", id: a.id}); if (claim.claimed) { try { new Notification("CareerPilot: " + label(a.kind), {body: "Open your private workspace to review the request.", tag: a.id}); } catch { notice("Browser popup unavailable. The update is saved here."); } } }
}
function modelLabel() { return assistant.model?.available ? (assistant.model.local_only ? "Local AI · Private documents stay on this laptop" : assistant.model.typed_chat_authorized ? "Groq · Typed chat shared · Stored CV and emails stay local" : "Groq · Public job explanations only · Typed chat, CV and emails stay local") : "AI setup pending · Updates, internship links and saved documents still work"; }
async function refreshAssistant() { assistant = await api(A); $("assistant-model").textContent = modelLabel(); renderDocuments(); renderHistory(); }
async function reload() {
  const values = await Promise.all([api("/api/product"), api(A), api(A + "/operations"), api("/static/portal-routes.json")]);
  [data, assistant, operations, portalRoutes] = values; $("login").hidden = true; $("workspace").hidden = false;
  $("assistant-model").textContent = modelLabel();
  renderDiscover(); renderDocuments(); renderHistory(); renderProfile(); renderOperations(); await refreshAlerts();
}
async function refreshLiveData() {
  if (document.hidden || catalogPolling || busy) return;
  catalogPolling = true;
  try {
    const [fresh, activity] = await Promise.all([api("/api/product"), api(A + "/operations")]);
    data = fresh; operations = activity;
    renderDiscover(); renderOperations();
    // Keep selected context and form edits intact while adding newly discovered jobs.
    for (const key of ["chat-context", "tailor-context"]) {
      const select = $(key), ids = new Set([...select.options].map(o => o.value));
      for (const j of fresh.jobs.filter(j => j.relevant).slice(0, 200)) {
        if (!ids.has(j.application_url)) { select.append(new Option(j.company + " · " + j.title, j.application_url)); ids.add(j.application_url); }
      }
    }
  } catch { $("catalog-freshness").textContent = "Update unavailable · showing last snapshot"; }
  finally { catalogPolling = false; }
}
// Only authenticated workspace APIs; model output never chooses an execution endpoint.
$("chat-form").onsubmit = async e => {
  e.preventDefault(); if (busy || !$("chat-question").value.trim()) return;
  busy = true; const b = e.target.querySelector("button[type=submit]"); b.disabled = true; $("chat-busy").hidden = false;
  try { const q = $("chat-question").value; if (!pendingChat || pendingChat.question !== q) pendingChat = {question: q, operation_id: crypto.randomUUID()}; const request = {question: q, context_id: $("chat-context").value || null}; if (assistant.conversation_context_enabled && conversationId !== "legacy") request.conversation_id = conversationId; if (assistant.chat_outreach_connected) request.operation_id = pendingChat.operation_id; const r = await api(A + "/chat", request); pendingChat = null; showConversation(q, r); $("chat-question").value = ""; assistant.chat = [...(assistant.chat || []), {question: q, answer: r, conversation_id: r.conversation_id || conversationId}].slice(-60); renderHistory(); if (r.generated) await refreshAssistant(); $("chat-history").lastElementChild.scrollIntoView({block: "start", behavior: "smooth"}); } catch (err) { notice(err.message); } finally { busy = false; b.disabled = false; $("chat-busy").hidden = true; }
};
$("chat-question").onkeydown = e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("chat-form").requestSubmit(); } };
$("chat-new").onclick = () => { if (busy) return; conversationId = crypto.randomUUID(); pendingChat = null; $("chat-context").value = ""; $("context-toggle").replaceChildren(icon("link"), document.createTextNode("Add a job")); $("chat-history").replaceChildren(); $("chat").classList.remove("chat-compact"); $("chat-new").hidden = true; $("chat-question").value = ""; $("chat-question").focus(); };
$("chat-history-open").onclick = () => $("history-dialog").showModal();
$("context-toggle").onclick = () => { $("context-panel").hidden = !$("context-panel").hidden; $("context-toggle").setAttribute("aria-expanded", String(!$("context-panel").hidden)); };
$("chat-context").onchange = () => $("context-toggle").replaceChildren(icon("link"), document.createTextNode($("chat-context").value ? "Job added" : "Add a job"));
$("quick-find").onclick = () => { $("chat-context").value = ""; $("chat-question").value = "Which internships have application links I can open and apply to manually?"; $("chat-form").requestSubmit(); };
$("quick-email").onclick = () => { if (!assistant.chat_outreach_connected) { notice("Chat email commands await workspace activation. Scheduled outreach is unchanged."); return; } $("chat-question").value = "Send internship emails"; $("chat-form").requestSubmit(); };
$("quick-tailor").onclick = () => { view("documents"); $("tailor-panel").hidden = false; $("tailor-context").focus(); };
$("quick-update").onclick = () => { $("chat-question").value = "What happened today?"; $("chat-form").requestSubmit(); };
$("peek-updates").onclick = () => { view("updates"); updateTab("email"); };
$("chat-upload").onclick = () => { view("documents"); $("upload-panel").hidden = false; $("document-file").focus(); };
$("upload-toggle").onclick = () => { $("upload-panel").hidden = !$("upload-panel").hidden; if (!$("upload-panel").hidden) $("document-file").focus(); };
$("tailor-toggle").onclick = () => { $("tailor-panel").hidden = !$("tailor-panel").hidden; if (!$("tailor-panel").hidden) $("tailor-context").focus(); };
$("generate-cv").onclick = async () => { const key = $("tailor-context").value; if (!key) return notice("Choose a job or paste a description first."); const b = $("generate-cv"); b.disabled = true; b.textContent = "Creating your draft…"; try { await api(A + "/generate", {job_id: key, operation_id: crypto.randomUUID()}); await refreshAssistant(); $("tailor-panel").hidden = true; notice("Your PDF and Word draft are ready to review."); } catch (e) { notice(e.message); } finally { b.disabled = false; b.textContent = "Create CV draft"; } };
$("document-upload").onsubmit = async e => { e.preventDefault(); const f = $("document-file").files[0]; if (!f) return; if (f.size > (assistant.upload_limit_bytes || 8 * 1024 * 1024)) return notice("This file is too large. Maximum size is 8 MB."); const b = e.target.querySelector("button[type=submit]"); b.disabled = true; try { const r = await fetch(A + "/upload", {method: "POST", headers: {"Content-Type": "application/octet-stream", "X-Document-Name": encodeURIComponent(f.name), "X-Document-Kind": $("document-kind").value}, body: f}); const result = await r.json(); if (!r.ok) throw Error(label(result.detail || "Upload failed")); await refreshAssistant(); $("upload-panel").hidden = true; $("document-list").parentElement.open = true; notice(result.extraction_status === "readable" ? "File saved privately. Review its comparison below." : "File saved, but its text could not be read. Scanned documents need a text version."); } catch (err) { notice(err.message); } finally { b.disabled = false; } };
$("jd-form").onsubmit = async e => { e.preventDefault(); const b = e.target.querySelector("button[type=submit]"); b.disabled = true; try { const r = await api(A + "/jd", {title: $("jd-title").value, text: $("jd-text").value}); await refreshAssistant(); selectContext(r.id, r.filename); notice("Job saved. You can now create a CV draft."); } catch (err) { notice(err.message); } finally { b.disabled = false; } };
$("preferences").onsubmit = async e => { e.preventDefault(); const payload = Object.fromEntries([...new FormData(e.target)].filter(([, v]) => v !== "")); try { await action("preferences", payload); notice("Proposal saved for review. Live campaign facts are unchanged."); } catch (err) { notice(err.message); } };
$("notification-permission").onclick = async () => { if (!("Notification" in window)) return notice("Browser notifications are unavailable. Updates remain here."); await Notification.requestPermission(); notificationStatus(); };
$("save-reminders").onclick = async () => { try { await api(A + "/alerts", {action: "preferences", hours: $("reminder-hours").value.split(",").map(Number)}); notice("Reminder timing saved."); } catch (e) { notice(e.message); } };
document.querySelectorAll("[data-job-scope]").forEach(b => b.onclick = () => { jobScope = b.dataset.jobScope; document.querySelectorAll("[data-job-scope]").forEach(x => { const a = x === b; x.classList.toggle("active", a); x.setAttribute("aria-pressed", String(a)); }); currentPage = 1; renderDiscover(); });
document.querySelectorAll("[data-update-tab]").forEach(b => b.onclick = () => updateTab(b.dataset.updateTab));
document.querySelectorAll("#discover input,#discover select").forEach(n => n.oninput = () => { currentPage = 1; renderDiscover(); });
$("previous").onclick = () => { currentPage--; renderDiscover(); }; $("next").onclick = () => { currentPage++; renderDiscover(); };
$("reload").onclick = async () => { const b = $("reload"); b.disabled = true; try { await reload(); notice("Workspace refreshed. No new crawl or email was triggered."); } catch (e) { notice(e.message); } finally { b.disabled = false; } };
(async () => {
  try { const token = location.hash.slice(1); if (token) { history.replaceState(null, "", "/"); await api("/login", {token}); } await reload(); view("chat"); setInterval(() => { refreshAlerts().catch(() => {}); refreshLiveData(); }, 60000); document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshLiveData(); }); }
  catch (e) { $("login").hidden = false; $("login-message").textContent = e.message; }
})();
