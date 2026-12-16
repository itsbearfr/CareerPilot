"use strict";
// Presentation only. This module cannot write approvals, reservations or permission state.
globalThis.CPReadiness = (() => {
  const labels = {
    candidate_exact_dates: "Confirm the exact dates for this employer; maximum summer end remains unconfirmed",
    candidate_weekly_hours: "Confirm numeric summer hours if required; preserve the separately approved college availability",
    employer_exact_dates: "Employer start/end dates and acceptance of your window",
    employer_hours: "Employer weekly hours, overlap and examination flexibility",
    stipend_unconfirmed: "Paid compensation terms and any conditions",
    summer_2027_intake_unconfirmed: "Employer Summer 2027 intake",
    six_month_duration_unconfirmed: "Employer six-month duration",
    opening_status_unconfirmed: "Current vacancy acceptance",
    vacancy_acceptance_unverified: "Current vacancy acceptance",
    work_authorization_and_sponsorship_unconfirmed: "Employer country and work-authorization requirements must match verified candidate facts",
    mandatory_skills_need_confirmation: "Mandatory skills need evidence; learning is not verified proficiency",
    onsite_or_relocation_confirmation: "Location compatibility for the selected campaign",
    appropriate_verified_resume_missing: "The matching résumé asset has not been verified",
    cached_profile_requires_freshness_review_before_external_use: "Reconfirm unchanged approved facts before external use"
  };
  const unique = xs => [...new Set(xs.filter(x => typeof x === "string"))];
  const display = xs => unique(xs).map(x => labels[x] || x.replaceAll("_", " "));
  function assess(job, reviews = [], track = "summer_2027") {
    const match = (job.matching || []).find(m => m.track === track);
    const categories = match?.categories || {};
    const review = reviews.find(r => r.url === job.application_url);
    const pack = review?.package;
    const hard = display(categories.explicit_hard_failures || []);
    const availability = display(categories.temporary_availability_mismatches || []);
    const employer = display(categories.missing_employer_information || []);
    const candidate = display(categories.unconfirmed_candidate_information || []);
    if (!match) employer.push("This campaign has not been evaluated; missing evidence is not ineligibility");
    const evaluated = Boolean(match);
    const conflicting = hard.length > 0 || availability.length > 0;
    const resume = pack?.resume;
    const assetVerified = Boolean(resume && resume.status === "verified" &&
      /^[a-f0-9]{64}$/.test(resume.sha256 || "") && resume.family === job.resume_family);
    const currentPackage = Boolean(pack && pack.campaign_ref && /^[a-f0-9]{64}$/.test(pack.package_hash || ""));
    return {
      company: job.company, title: job.title, track,
      evaluated, score: match?.alignment_score ?? null,
      eligibility: conflicting ? "Ineligible under current terms" : evaluated ? "Uncertain — evidence required" : "Not evaluated",
      hard, availability, employer, candidate,
      packageBlockers: display(pack?.blockers || []),
      asset: assetVerified ? `Verified ${resume.family.toUpperCase()} résumé in review package` : "Matching résumé not verified in this package",
      packageHash: currentPackage ? pack.package_hash : null,
      packageVersion: currentPackage ? pack.version : null,
      packageCampaign: pack?.campaign_ref || null,
      observedAt: job.observed_at || "Unknown",
      coverage: job.coverage || "Unknown",
      gates: [
        {name: "Mandatory eligibility", state: conflicting ? "Blocked" : "Pending", detail: "Score does not clear employer or candidate requirements"},
        {name: "Application form", state: "Pending", detail: "Exact current form and mandatory questions not bound to this package"},
        {name: "History and capacity", state: "Unknown", detail: "Fresh application attempts, pending/uncertain reservations and concurrent Bear activity must be reconciled"},
        {name: "Personal confirmations", state: "Pending", detail: "Candidate completes declarations, assessments, authentication and interviews"},
        {name: "Exact submission approval", state: "Not granted", detail: "Review package approval never grants submission authority"},
        {name: "Bear execution permit", state: "Not issued", detail: "Sole owner Bear; one committed reservation and a time-limited, human-attended claim required"}
      ],
      ready: false, liveLimit: 0, owner: "Bear",
      next: conflicting ? "Resolve or exclude the explicit conflict before preparation" :
        "Complete the consolidated read-only verification batch, then reconcile history and review the final package"
    };
  }
  const order = ["Ethereal Softech", "Vestval", "insiderOne AI", "Hevo Data", "Rubrik", "MongoDB", "Databricks"];
  function shortlist(catalog) {
    return catalog.filter(j => /\bintern(?:ship)?\b/i.test(j.title || "") &&
      order.includes(j.company) && (j.score > 0 || /software|data science/i.test(j.title || "")))
      .sort((a,b) => order.indexOf(a.company) - order.indexOf(b.company) || (b.score || 0) - (a.score || 0));
  }
  return {assess, shortlist};
})();
