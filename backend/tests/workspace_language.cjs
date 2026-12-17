/* Offline rendering checks: no browser, service, private data or network access. */
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const source = fs.readFileSync(path.join(__dirname, "../app/dashboard/static/workspace-ui.js"), "utf8");
class Element {
  constructor(tag) { this.tag = tag; this.children = []; this.value = "summer_2027"; }
  set textContent(v) { this.children = []; this.text = String(v); }
  get textContent() { return (this.text || "") + this.children.map(x => x.textContent ?? String(x)).join("\n"); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.text = ""; this.children = nodes; }
  setAttribute() {}
}
const elements = new Map();
const context = vm.createContext({assert, console, URL, Intl, Date, setTimeout, clearTimeout,
  document: {createElement: tag => new Element(tag), createTextNode: text => ({textContent:text})},
  $: id => { if (!elements.has(id)) elements.set(id, new Element("div")); return elements.get(id); },
  location: {origin:"http://localhost"}, icon: () => new Element("svg"),
  data: {saved:[],dismissed:[], profile:{availability:{summer_2027:{start:{status:"verified"},end:{status:"unconfirmed"}}}}},
  match: j => j.matching, alerts: [], refreshAlerts: () => { throw Error("Mutation prohibited"); },
  fetch: () => { throw Error("Network prohibited"); },
});
function section(start, end) {
  assert(source.includes(start) && source.includes(end));
  return source.slice(source.indexOf(start), source.indexOf(end));
}
vm.runInContext(section("function el(", "const titles ="), context);
vm.runInContext(section("function jobCard(", "function renderDiscover("), context);
vm.runInContext(section("function renderAlerts(", "function notificationStatus("), context);
vm.runInContext(section("function chatProse(", "function answerCard("), context);
vm.runInContext(`
const rich = chatProse("Skills: * Python * **SQL** * <script>alert(1)</script>");
assert(rich.children[1].tag === "ul");
assert(rich.textContent.includes("<script>alert(1)</script>"));
assert(!rich.textContent.includes("**SQL**"));
const codes = ["candidate_exact_dates", "candidate_weekly_hours", "employer_exact_dates", "employer_hours", "mandatory_employer_terms_not_fully_reviewed", "stipend_unconfirmed", "summer_2027_intake_unconfirmed"];
const card = jobCard({company:"Example Labs", title:"AI Intern", application_url:"https://example.invalid/job", matching:{information_gaps:codes}, observed_at:"2026-12-16"});
assert(codes.every(code => !card.textContent.includes(code)));
assert(card.textContent.includes("Your final end date is not yet confirmed."));
assert(card.textContent.includes("Pay has not been confirmed."));
const jd = requirementsView({method:"deterministic_source_extraction", requirements:[{kind:"date",value:"2025-08-06"},{kind:"required_skill",value:"<script>alert(1)</script>",evidence:"not_established"}], outline:{employer_and_team:"Team\\\\nDetails"}, unknown:["compensation"]});
assert(!jd.textContent.includes("deterministic_source_extraction"));
assert(!jd.textContent.includes('"requirements"'));
assert(jd.textContent.includes("Date mentioned (purpose needs checking): 2025-08-06"));
assert(jd.textContent.includes("<script>alert(1)</script> — not established in your CV"));
assert(!jd.textContent.includes("\\\\n"));
const compare = comparisonView("Compare", {unchanged_lines:2, new_or_changed:["Python"], removed_or_reworded:[]});
assert(compare.textContent.includes("2 text lines unchanged."));
assert(!compare.textContent.includes("new_or_changed"));
alerts = [{id:"reply",kind:"recruiter_question",source_wording:"Please visit our careers page.",source_received_at:"2026-12-16T12:00:00Z"}, {id:"interview",kind:"interview_invitation",source_wording:"Choose an interview time."}];
renderAlerts();
const cards = $("assistant-alerts").children;
assert(cards[0].textContent.includes("Received"));
assert(!cards[0].textContent.includes("booked"));
assert(cards[1].textContent.includes("Nothing has been booked automatically."));
assert(reasonText("contact_batch_get_limit").includes("budget ran out"));
assert(reasonText("redirect_host_policy_unverified").includes("access-policy check"));
console.log("Offline dashboard rendering checks passed: plain labels, job details, date uncertainty, escaped text, CV comparisons and reply timing. No browser/layout claim.");
`, context);
