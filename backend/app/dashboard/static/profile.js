"use strict";
(() => {
  const {el,inputs,pretty,fields,groups,windowFields,project} = window.ProfileFields;
  const content = document.querySelector("#content"), rail = document.querySelector("#rail");
  const status = document.querySelector("#status");
  const steps = ["personal","education","skills","projects","experience","availability","preferences","review"];
  const names = {start:"Résumé",personal:"Personal information",review:"Review facts",
    complete:"My matches",history:"Version history",readiness:"Integrations"};
  const title = key => names[key] || pretty(key);
  let view, ready, page, busy=false, saveCurrent, dirty=false;
  const suggestions = {
    stale_profile_reload:"This profile changed in another tab. Reload to see the current version.",
    invalid_profile_input:"Check the entries. Use valid dates, HTTPS links, a timezone name and a three-letter currency with a pay period for a minimum.",
    explicit_replacement_required:"That fact is already on your profile. Reject the duplicate, then edit the existing entry to replace it.",
    review_pending_facts:"Confirm or reject each proposal before finishing.",
    invalid_or_unsafe_resume:"Choose a readable PDF or DOCX within the upload limit.",
    resume_text_required:"This file has too little readable text. Try a text-based résumé or add details manually.",
    document_size_limit:"This file is larger than the local document limit.",
    bounded_request_required:"That upload or entry is too large.",
    local_login_required:"Your session has expired. Reopen the private dashboard to sign in.",
    repeat_dry_run:"The previous data changed. Reload and review the migration again."
  };
  async function run(action) {
    if (busy) return;
    busy=true; status.hidden=true; content.setAttribute("aria-busy","true");
    try { await action(); }
    catch (error) {
      status.textContent=suggestions[error.message] || "Could not save or load this step. Check the entries and reload if needed.";
      status.hidden=false; status.scrollIntoView({block:"nearest"});
    } finally { busy=false; content.removeAttribute("aria-busy"); }
  }
  function button(label,action,cls="") {
    const b=el("button",label,cls); b.type="button";
    b.addEventListener("click",()=>run(action)); return b;
  }
  function panel(heading,copy,parent=content) {
    const card=el("section",undefined,"card");
    if (heading) card.append(el("h2",heading));
    if (copy) card.append(el("p",copy));
    parent.append(card); return card;
  }
  function row(parent,cls="") {
    const r=el("div",undefined,"row "+cls); parent.append(r); return r;
  }
  function details(parent,label) {
    const d=el("details"); d.append(el("summary",label)); parent.append(d); return d;
  }
  async function request(path,method="GET",body,headers={}) {
    const options={method,headers,cache:"no-store"};
    if (body instanceof File) options.body=body;
    else if (body) {headers["Content-Type"]="application/json";options.body=JSON.stringify(body);}
    const response=await fetch("/api/v2/"+path,options);
    const result=await response.json();
    if (!response.ok) throw new Error(result.detail);
    return result;
  }
  async function write(path,body,method="POST") {
    view=await request(path,method,{...body,expected_version:view.version});
    dirty=false;
  }
  function displayTime(instant) {
    return new Intl.DateTimeFormat(undefined,{dateStyle:"medium",timeStyle:"short",timeZone:view.timezone}).format(new Date(instant));
  }
  function info(root,label,value) {
    if (value!==null && value!==undefined && String(value)!=="") {
      const p=el("p"); p.append(el("strong",label+" · "),document.createTextNode(Array.isArray(value)?value.join(", "):String(value))); root.append(p);
    }
  }
  function factInfo(root,f) {
    root.append(el("span",pretty(f.kind)+" · "+pretty(f.status)+" · "+pretty(f.source),"tag"),el("h3",f.value));
    info(root,"Category",f.category); info(root,"Proficiency",f.proficiency);
    if (f.project) for (const [k,v] of Object.entries(f.project)) info(root,pretty(k),v);
    if (f.quote) root.append(el("blockquote",f.quote));
    if (f.reference) root.append(el("small","Source · "+f.reference));
    if (f.replaces) info(root,"Proposed replacement for",view.facts.find(item=>item.id===f.replaces)?.value);
  }
  function heading(key,help) {
    const n=steps.indexOf(key);
    if (n>=0) content.append(el("p","Step "+(n+1)+" of "+steps.length,"kicker"));
    const h=el("h1",title(key)); h.tabIndex=-1; content.append(h);
    if (help) content.append(el("p",help));
  }
  async function move(next,confirm=false) {
    if (steps.includes(next) || ["start","complete"].includes(next)) {
      if (next!=="complete" || confirm) await write("onboarding",{step:next,confirm});
    }
    await render(next);
  }
  async function go(next) {
    if (dirty && !window.confirm("Leave without saving the entries on this screen?")) return;
    await move(next);
  }
  function controls() {
    const idx=steps.indexOf(page);
    const actions=row(content,"actions");
    if (idx>0) actions.append(button("Back",()=>go(steps[idx-1]),"quiet"));
    if (idx>=0 && page!=="review") actions.append(button("Save and continue",async()=>{
      await saveCurrent?.(); await move(steps[idx+1]);
    },"primary"));
    if (page==="review") actions.append(button("Finish setup",()=>move("complete",true),"primary"));
    actions.append(button("Save and exit",async()=>{
      if (dirty && !saveCurrent && !window.confirm("Leave without saving this correction?")) return;
      await saveCurrent?.(); window.location.assign("/");
    },"quiet"));
  }
  function sidebar() {
    rail.hidden=false; rail.replaceChildren();
    const summary=el("div",undefined,"summary"); rail.append(summary);
    const c=view.completeness;
    summary.append(el("strong",c.percent+"% complete"));
    const progress=el("progress"); progress.max=100;progress.value=c.percent;progress.setAttribute("aria-label","Profile completeness");
    summary.append(progress,el("p",c.pending+" proposals to review"));
    if (c.missing.length) summary.append(el("p","Still to add · "+c.missing.map(pretty).join(", ")));
    if (view.onboarding.origin==="demo") summary.append(el("strong","Synthetic demo"));
    const nav=el("nav"); nav.setAttribute("aria-label","Profile steps");rail.append(nav);
    const picker=el("select",undefined,"step-picker");
    picker.setAttribute("aria-label","Jump to a profile step");
    for (const k of [...steps,"start","complete","history","readiness"]) {
      picker.add(new Option(title(k),k));
      const b=button(title(k),()=>go(k),"quiet");
      if (k===page) b.setAttribute("aria-current","step");
      nav.append(b);
    }
    picker.value=page;
    picker.onchange=()=>run(async()=>{
      try { await go(picker.value); } finally { picker.value=page; }
    });
    rail.append(picker);
  }
  async function welcome() {
    rail.hidden=true;
    content.append(el("p","Your CareerPilot profile","kicker"),el("h1","What would you like to work on?"),
      el("p","Build your profile at your own pace. You can search locally without connecting any accounts."));
    const choices=el("div",undefined,"choices"); content.append(choices);
    for (const [mode,icon,name,copy,label] of [
      ["blank","＋","Start fresh","Enter your background, skills and availability one step at a time.","Start blank"],
      ["resume","↑","Use a résumé","Upload a PDF or DOCX. Review extracted text before adding it.","Upload résumé"],
      ["demo","✦","Synthetic demo","Explore with a fictional student. This saves a labelled demo profile here.","Explore demo"]
    ]) {
      const card=el("section",undefined,"choice");
      card.append(el("span",icon),el("h2",name),el("p",copy),button(label,async()=>{
        view=await request("profile","POST",{mode,timezone:Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"});
        await render(view.onboarding.step);
      },mode==="blank"?"primary":""));
      choices.append(card);
    }
    const dry=await request("migration","POST",{});
    if (["ready","pending"].includes(dry.state)) {
      const card=panel("Existing local information","Import a copy without changing your prior records. Review this option before creating a new profile.");
      for (const [key,value] of Object.entries(dry.counts)) info(card,pretty(key),value);
      if (dry.issues.length) card.append(el("p","The source has changed. Review this new plan before resuming."));
      card.append(button("Import existing profile",async()=>{
        await request("migration","POST",{apply:true,source_sha256:dry.source_sha256});
        view=await request("profile"); await render(view.onboarding.step);
      }));
    } else if (dry.state!=="empty") panel("Import needs review","Check the existing local data before migrating. The dashboard remains available.");
  }
  function upload() {
    heading("start","Your previous versions and approved résumé stay in place. This device extracts readable text without external AI.");
    const box=panel("Choose a document","PDF or DOCX · Up to "+(ready.upload_limit/1048576).toFixed(1)+" MiB");
    const input=el("input"); input.type="file";input.accept=".pdf,.docx";input.setAttribute("aria-label","Résumé file");
    box.append(input);
    row(box,"actions").append(button("Extract for review",async()=>{
      const file=input.files[0];
      if (!file) throw new Error("invalid_or_unsafe_resume");
      view=await request("resumes?expected_version="+view.version,"POST",file,{"X-Document-Name":encodeURIComponent(file.name)});
      await render("review");
    },"primary"),button("Enter manually",()=>move("personal")));
    for (const d of [...view.resumes].reverse()) {
      const card=panel("Résumé "+d.version,displayTime(d.created_at));
      info(card,"SHA-256",d.sha256);
    }
  }
  function editFacts() {
    heading(page,"Entries become proposals. Confirm or correct them at Review facts. You can leave optional fields blank.");
    const defs=fields[page];
    const form=panel("Add information",page==="projects"?"Separate technologies and links with commas. A repository link alone cannot verify contributions.":undefined);
    const read=inputs(form,defs);
    const timezone=page==="personal"?inputs(form,[["timezone","Display timezone"]],view):null;
    saveCurrent=async()=>{
      const data=read();
      let claims=[];
      if (page==="skills" && data.skill) claims=[{kind:"skill",value:data.skill,category:data.category,proficiency:data.proficiency}];
      else if (page==="projects" && data.project) {
        const {project:value,...detail}=data;
        detail.completion=detail.completion || "unknown";
        claims=[{kind:"project",value,project:detail}];
      } else if (!["skills","projects"].includes(page)) {
        for (const [kind,value] of Object.entries(data)) {
          for (const item of Array.isArray(value)?value:[value]) if (item) claims.push({kind,value:item});
        }
      } else if (Object.values(data).some(v=>Array.isArray(v)?v.length:v)) throw new Error("invalid_profile_input");
      const zone=timezone?.().timezone;
      if (claims.length || (zone && zone!==view.timezone)) await write("profile",{claims,timezone:zone},"PUT");
    };
    row(form,"actions").append(button("Save and add another",async()=>{ await saveCurrent();await render(page); }));
    for (const f of view.facts.filter(f=>defs.some(([key])=>key===f.kind) && !["superseded","rejected"].includes(f.status))) {
      const card=panel();factInfo(card,f);
      if (f.status==="proposed") row(card,"actions").append(button("Review",()=>go("review")));
      else {
        const edit=details(card,"Propose a change");
        const editDefs=f.kind==="project"?[["value","Project title"],...project]:f.kind==="skill"?
          [["value","Skill name"],["category","Category"],["proficiency","Proficiency"]]:[["value",pretty(f.kind)]];
        const values=inputs(edit,editDefs,{...f,...f.project});
        row(edit,"actions").append(button("Save proposed change",async()=>{
          const {value,...extras}=values();
          const claim={kind:f.kind,value,...(f.kind==="project"?{project:extras}:extras)};
          await write("profile",{claims:[claim],replaces:f.id},"PUT");await move("review");
        }));
      }
    }
    controls();
  }
  function availability() {
    heading("availability","Add independent windows for seasonal, semester, part-time or custom tracks. No window starts a campaign.");
    const root=el("div"),entries=new Map();content.append(root);
    function add(values={}) {
      const box=panel("Availability window",undefined,root);
      entries.set(box,inputs(box,windowFields,values));
      row(box,"actions").append(button("Remove window",()=>{entries.delete(box);box.remove();dirty=true;},"quiet"));
    }
    view.windows.forEach(add);
    if (!view.windows.length) add();
    content.append(button("Add another window",()=>{add();dirty=true;}));
    saveCurrent=async()=>{
      const windows=Array.from(entries.values(),read=>read()).filter(w=>
        Object.values(w).some(v=>Array.isArray(v)?v.length:v));
      await write("availability",{windows},"PUT");
    };
    controls();
  }
  function preferences() {
    heading("preferences","Changes apply to local search. Exclusions and minimums are filters. Other choices show as signals unless required. Use commas for multiple entries.");
    const reads=[];
    for (const [label,defs] of groups) {
      const box=panel(label);
      if (label==="Compensation") box.append(el("p","Choose a currency and period with a minimum. Unknown or incomparable pay follows its own rule."));
      if (label==="Location and work mode") box.append(el("p","Remote work may have country limits. Unclear geographic restrictions go to review."));
      if (label==="Required filters") box.append(el("p","Choose only criteria with values above. Some employers do not provide these details."));
      reads.push(inputs(box,defs,view.preferences));
    }
    saveCurrent=()=>write("preferences",{preferences:Object.assign({},...reads.map(read=>read()))},"PUT");
    row(content,"actions").append(button("Save and see matches",async()=>{await saveCurrent();await render("complete");}));
    controls();
  }
  function review() {
    heading("review","Check each source. Confirming adds a personal statement to your profile. Only previously verified evidence keeps verified status.");
    const pending=view.facts.filter(f=>f.status==="proposed");
    if (pending.length) content.append(el("p","Review one entry at a time. Save a correction with Confirm before editing the next entry."));
    if (!pending.length) panel("All proposals reviewed","Finish now or return to any step. Missing optional details can be added later.");
    for (const f of pending) {
      const box=panel();factInfo(box,f);
      const read=inputs(box,[["value","Review "+pretty(f.kind)]],f);
      box.querySelector("input").addEventListener("input",()=>{
        dirty=true;
        for (const other of content.querySelectorAll(".card")) {
          if (other===box) continue;
          for (const control of other.querySelectorAll("input,button")) control.disabled=true;
        }
      });
      const decide=async action=>{
        const decision={id:f.id,action};
        const {value}=read();
        if (action==="confirm" && value!==f.value) decision.correction={kind:f.kind,value,
          project:f.project,category:f.category,proficiency:f.proficiency};
        await write("profile/review",{decisions:[decision]});await render("review");
      };
      row(box,"actions").append(button("Confirm",()=>decide("confirm"),"primary"),button("Reject",()=>decide("reject")));
    }
    const active=view.facts.filter(f=>["confirmed","verified"].includes(f.status));
    if (active.length) {
      const checked=details(content,"Confirmed and verified facts · "+active.length);
      for (const f of active) factInfo(panel(null,null,checked),f);
    }
    const pref=details(content,"Search preferences · version "+view.preference_version);
    for (const [name,value] of Object.entries(view.preferences)) info(pref,pretty(name),value);
    panel("Campaign approval is separate","Approved packages, résumé hashes and facts used for existing campaigns stay unchanged. This profile cannot authorize any action.");
    controls();
  }
  async function history() {
    heading("history","Restoring creates a new revision of facts, timezone and availability. Preferences and résumé versions stay current.");
    const [versions,prefs]=await Promise.all([request("profile/versions"),request("preferences/versions")]);
    for (const v of versions) {
      const box=panel("Revision "+v.revision+" · "+pretty(v.reason),displayTime(v.created_at));
      if (v.revision===view.revision) box.append(el("span","Current","tag"));
      else row(box).append(button("Compare with current",async()=>{
        const diff=await request("profile/compare?first="+v.revision+"&second="+view.revision);
        const before=details(box,"Earlier profile"),after=details(box,"Current profile");
        for (const [root,snapshot] of [[before,diff.before],[after,diff.after]]) {
          root.open=true;info(root,"Timezone",snapshot.timezone);
          for(const w of snapshot.windows) for (const [key,val] of Object.entries(w)) info(root,pretty(key),val);
          for(const f of snapshot.facts) factInfo(panel(null,null,root),f);
        }
      }),button("Restore revision "+v.revision,async()=>{
        if (!window.confirm("Copy this revision into a new profile version?")) return;
        await write("profile/restore",{revision:v.revision});await move("review");
      }));
    }
    for (const v of prefs) {
      const box=details(content,"Preferences "+v.version+" · "+displayTime(v.created_at));
      for (const [k,value] of Object.entries(v.preferences)) info(box,pretty(k),value);
    }
  }
  function readiness() {
    heading("readiness","You can finish setup and search your local catalogue with no external integrations.");
    const card=panel("Local services");
    info(card,"Captured listings",ready.listings);
    info(card,"AI model",ready.model_available?"Configured":"Optional · not connected");
    info(card,"Gmail","Optional · not connected in this workspace");
    info(card,"Campaign","No execution authority in profile setup");
    info(card,"Approved profile projection",ready.approved_projection?"Retained separately":"None supplied");
    card.append(button("Explore local matches",()=>go("complete")));
  }
  async function matches(bucket="matches",number=1,text="") {
    heading("complete",view.onboarding.completed?
      "Profile saved. Revisit your preferences whenever you like.":"You can search while setting up. Finish setup on Review facts.");
    if (view.onboarding.origin==="demo") content.append(el("p","Synthetic demo profile · example data only.","tag"));
    const read=inputs(content,[["text","Search roles, companies or locations"]],{text});
    const actions=row(content,"actions");
    for (const [label,key] of [["Find matches","matches"],["Needs review","review"]]) {
      actions.append(button(label,()=>render("complete",key,1,read().text || ""),bucket===key?"primary":""));
    }
    actions.append(button("Edit preferences",()=>move("preferences")));
    const result=await request("search","POST",{text,bucket,page:number,expected_version:view.version});
    content.append(el("p",result.total+" opportunities · Preferences "+result.preference_version));
    if (!result.total) panel("No listings here",ready.listings?
      "Check the other results tab or broaden your filters.":"Your local catalogue is empty. You can still complete setup.");
    for (const job of result.items) {
      const box=panel(job.title,job.company+" · "+(job.location || "Location unknown"));
      info(box,"Compensation",pretty(job.pay));info(box,"Search signals",job.signals.map(pretty));
      info(box,"Skills mentioned",job.skills); info(box,"Catalogue eligibility",job.eligibility);
      if (job.company_observed) box.append(el("p","Recorded in company discovery."));
      for (const note of job.considerations) box.append(el("p",note));
      const preview=el("div");
      row(box).append(button("Review preparation",async()=>{
        const advice=await request("preview","POST",{key:job.key,expected_version:view.version});
        preview.replaceChildren(el("p","Read-only review · no package created"));
        info(preview,"Matching review",advice.eligibility);
        info(preview,"Verified skills",advice.verified_skills);
        info(preview,"Missing evidence",advice.missing_evidence);
        info(preview,"Preparation checks",advice.blockers.map(pretty));
        info(preview,"Original projection hash",advice.campaign_projection_hash);
      }));
      box.append(preview);
    }
    const pages=row(content);
    if (number>1) pages.append(button("Previous",()=>render("complete",bucket,number-1,text)));
    if (number<result.pages) pages.append(button("Next",()=>render("complete",bucket,number+1,text)));
  }
  async function render(next,...args) {
    page=next;content.replaceChildren();saveCurrent=null;dirty=false;
    if (!view) await welcome();
    else {
      sidebar();
      if (fields[next]) editFacts();
      else await ({start:upload,availability,preferences,review,complete:matches,history,readiness})[next](...args);
    }
    content.querySelector("h1")?.focus({preventScroll:true});window.scrollTo(0,0);
  }
  content.addEventListener("input",()=>{if (saveCurrent) dirty=true;});
  run(async()=>{
    [view,ready]=await Promise.all([request("profile"),request("readiness")]);
    await render(view?.onboarding.step);
  });
})();
