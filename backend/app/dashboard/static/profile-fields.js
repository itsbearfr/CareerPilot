"use strict";
// UI controls only. The server owns validation, evidence and search decisions.
window.ProfileFields = (() => {
  const roles = ["AI Engineering", "Machine Learning", "Backend Development",
    "Software Engineering", "Data Science", "Full Stack", "Data Engineering", "Research"];
  const tracks = ["summer_2027", "six_month_remote", "summer", "winter", "research",
    "semester", "part_time", "three_month", "six_month", "custom"];
  const modes = ["remote", "hybrid", "onsite"];
  const groups = [
    ["Roles and skills", [
      ["target_roles","Target roles","list",roles], ["excluded_roles","Excluded roles","list"],
      ["technologies","Preferred technologies","list"], ["track","Availability track","text",tracks],
      ["duration_months","Duration in months","number"], ["joining_date","Can join from","date"],
      ["weekly_hours","Preferred weekly hours","number"], ["notice_days","Notice in days","number"],
      ["graduation_year","Graduation eligibility year","number"]]],
    ["Location and work mode", [
      ["cities","Preferred cities","list"], ["countries","Preferred countries","list"],
      ["excluded_locations","Excluded locations","list"],
      ["geographic_restrictions","Allowed work countries","list"],
      ["modes","Work modes","checks",modes], ["relocate","Willing to relocate","bool"]]],
    ["Compensation", [
      ["amount","Minimum stipend","decimal"], ["currency","Currency code","text",["INR","USD","EUR","GBP"]],
      ["period","Pay period","select",["hour","day","week","month","year","total"]],
      ["paid_only","Paid roles only","check"],
      ["unknown_pay","Unknown or incomparable pay","select",["include","exclude","review"]],
      ["unpaid","Unpaid internships","select",["include","exclude","review"]]]],
    ["Companies", [
      ["preferred_companies","Preferred companies","list"], ["excluded_companies","Excluded companies","list"],
      ["company_types","Company types","list",["Startups","Established companies","Product companies","Research organisations"]],
      ["company_sizes","Company sizes","list"], ["industries","Industries","list"],
      ["funding_stages","Funding stages","list"]]],
    ["Required filters", [["required","Require a match for","checks",
      ["roles","locations","modes","companies","duration","technologies"]]]]
  ];
  const windowFields = [
    ["track","Track name","text",tracks], ["work_mode","Work mode","select",modes],
    ["start","Start date","date"],["end","End date","date"],
    ["duration_months","Duration in months","number"],["locations","Geographic restrictions","list"],
    ["max_hours_per_week","Maximum weekly hours","number"],
    ["max_hours_per_day","Maximum daily hours","number"],
    ["confirmed","I confirm this availability","check"]
  ];
  const project = [
    ["description","Description","long"], ["domain","Domain"],
    ["technologies","Technologies and linked skills","list"],
    ["responsibilities","Your responsibilities","long"],["contributions","Technical contributions","long"],
    ["links","Project links","list"],["github","GitHub repository","url"],
    ["achievements","Achievements","list"],["metrics","Numerical claims","list"],
    ["supporting_evidence","Supporting evidence including exact metrics","long"],
    ["completion","Completion","select",["unknown","planned","in_progress","completed"]]
  ];
  const fields = {
    personal: [["full_name","Full name"],["contact_email","Email","email"],
      ["residence_country","Country of residence"],["work_permission","Where you may work","list"],
      ["github","GitHub URL","url"],["portfolio","Portfolio URL","url"]],
    education: [["education","Institution and degree"],["graduation_year","Graduation year"]],
    skills: [["skill","Skill name"],["category","Category"],["proficiency","Proficiency"]],
    projects: [["project","Project title"],...project],
    experience: [["experience","Experience","long"],["certification","Certification"],
      ["achievement","Achievement"]]
  };
  function el(tag, text, cls) {
    const e = document.createElement(tag);
    if (text !== undefined) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  }
  const pretty = value => String(value).replaceAll("_"," ").replace(/^./, c => c.toUpperCase());
  let serial = 0;
  function inputs(root, definitions, current={}) {
    const grid = el("div",undefined,"grid");
    const reads = [];
    for (const [key,title,type="text",options=[]] of definitions) {
      const value = current[key];
      if (type === "checks") {
        const group = el("div",undefined,"wide");
        group.append(el("h3",title));
        const row = el("div",undefined,"row");
        const boxes = options.map(option => {
          const box = el("input");
          box.type = "checkbox"; box.value = option; box.checked = (value || []).includes(option);
          const label = el("label",pretty(option),"check"); label.prepend(box); row.append(label);
          return box;
        });
        group.append(row); grid.append(group);
        reads.push(() => [key,boxes.filter(b => b.checked).map(b => b.value)]);
        continue;
      }
      const label = el("label",title,type==="check"?"check":type==="long"?"wide":"");
      const input = el(type==="long"?"textarea":["select","bool"].includes(type)?"select":"input");
      input.name = key;
      if (type==="select" || type==="bool") {
        if (type==="bool" || !value || ["work_mode","period"].includes(key)) {
          input.add(new Option("No preference",""));
        }
        for (const option of type==="bool"?["yes","no"]:options) input.add(new Option(pretty(option),option));
        input.value = type==="bool" ? (value==null?"":value?"yes":"no") : value || "";
      } else if (type==="check") {
        input.type="checkbox"; input.checked=Boolean(value);
      } else {
        if (input.tagName==="INPUT") input.type=["date","email","url","number"].includes(type)?type:type==="decimal"?"number":"text";
        if (input.type==="number") {input.step="any";input.min="0";}
        if (type==="list") input.placeholder="Separate with commas";
        if (options.length) {
          const data = el("datalist"); data.id = "options-"+(++serial);
          for (const option of options) data.append(new Option(option,option));
          input.setAttribute("list",data.id); grid.append(data);
        }
        input.value = Array.isArray(value) ? value.join(", ") : value ?? "";
      }
      label.append(input); grid.append(label);
      reads.push(() => {
        const raw = input.value.trim();
        if (type==="check") return [key,input.checked];
        if (type==="list") return [key,raw.split(",").map(v=>v.trim()).filter(Boolean)];
        if (!raw) return [key,null];
        return [key,type==="number"?Number(raw):type==="bool"?raw==="yes":raw];
      });
    }
    root.append(grid);
    return () => Object.fromEntries(reads.map(read => read()));
  }
  return {el,inputs,pretty,fields,groups,windowFields,project};
})();
