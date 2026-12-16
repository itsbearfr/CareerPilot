/* Local synthetic executor controls. No candidate facts or real portal are loaded here. */
const independentDeveloperMode = new URLSearchParams(location.search).get('developer') === 'independent';
function renderIndependent() {
  const root = $('independent-executor'), s = data.independent;
  if (!root || !s) return;
  root.hidden = !independentDeveloperMode;
  if (!independentDeveloperMode) return;
  root.replaceChildren(el('p', 'INDEPENDENT EXECUTOR · LOCAL TEST ONLY', 'eyebrow'),
    el('h2', 'CareerPilot owns the application workflow'),
    el('p', 'Real execution is disabled. Production capacity is unknown. Legacy attempts and duplicate holds remain unresolved.'),
    el('p', 'This separate exercise uses an Ethereal-style reconstruction, a fictional candidate and a synthetic PDF. It does not contact Ethereal or change its real application package.', 'caption'));
  entry(root, 'Local readiness', s.local_blockers.length ? s.local_blockers.map(label).join(' · ') : 'Ready for one explicitly approved synthetic attempt');
  entry(root, 'Local capacity', s.local_remaining_capacity === null ? 'Unknown — no slot can be reserved' : s.local_remaining_capacity + ' slots available in the synthetic budget');
  const actions = el('div', undefined, 'actions');
  actions.append(button(s.stopped ? 'Resume local test worker' : 'STOP local test worker', async () => {
    await api('/api/worker/stop', {stopped: !s.stopped, expected_generation: s.control_generation}); await reload();
  }));
  actions.append(button('Prepare synthetic Ethereal application', async () => {
    await api('/api/independent/prepare', {operation_id: crypto.randomUUID().replaceAll('-', '')}); await reload();
  }));
  root.append(actions);
  const baseline = el('details'); baseline.append(el('summary', 'Synthetic legacy-clearance scenario'));
  const countLabel = el('label', 'Outstanding synthetic legacy attempts (blank = unknown)'), count = el('input');
  count.type = 'number'; count.min = '0'; count.max = '10000'; count.value = s.local_baseline?.outstanding ?? '';
  countLabel.append(count);
  const containedLabel = el('label', ' Synthetic old execution is contained'), contained = el('input');
  contained.type = 'checkbox'; contained.checked = s.local_baseline?.contained === true; containedLabel.prepend(contained);
  baseline.append(countLabel, containedLabel, button('Record synthetic evidence only', async () => {
    const value = {simulated: true, contained: contained.checked, outstanding: count.value === '' ? null : Number(count.value)};
    const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(value)));
    value.evidence_sha256 = [...new Uint8Array(bytes)].map(x => x.toString(16).padStart(2, '0')).join('');
    await api('/api/independent/baseline', value); await reload();
  }), el('p', 'Changing this scenario fences older local claims. It never clears actual Bear history or production capacity.', 'caption'));
  root.append(baseline);
  for (const app of s.applications) {
    const card = el('section', undefined, 'card');
    card.append(el('h3', app.title), el('p', 'Owner: CareerPilot · ' + label(app.status) + ' · Synthetic only'));
    const job = s.jobs.find(j => j.application_id === app.application_id);
    if (app.status === 'prepared') card.append(button('Review exact local package', async () => {
      const preview = await api('/api/independent/preview/' + app.application_id);
      const review = el('div');
      for (const answer of preview.package.answers) entry(review, label(answer.key), answer.text || 'Unresolved');
      entry(review, 'Attachment', 'synthetic-' + preview.package.resume.family + '.pdf', 'SHA-256: ' + preview.resume_sha256);
      entry(review, 'Package', preview.package.package_hash);
      const consentText = preview.schema.fields.find(f => f.key === 'consent').label;
      const consentLabel = el('label', ' ' + consentText), consent = el('input'); consent.type = 'checkbox'; consentLabel.prepend(consent);
      const attendLabel = el('label', ' I am attending and approve exactly one local synthetic submission of this package.'), attend = el('input'); attend.type = 'checkbox'; attendLabel.prepend(attend);
      review.append(consentLabel, attendLabel, button('Approve one local synthetic attempt', async () => {
        if (!consent.checked || !attend.checked) throw Error('Both explicit local approvals are required.');
        // Match the server canonical JSON digest of the literal consent string.
        const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(consentText)));
        const consentHash = [...new Uint8Array(bytes)].map(x => x.toString(16).padStart(2, '0')).join('');
        await api('/api/independent/approve/' + app.application_id, {expected_version: app.version, attended: {
          action: 'attended_local_submission', owner: 'careerpilot', application_id: app.application_id,
          package_hash: app.package_hash, preview_hash: preview.preview_sha256,
          consent_sha256: consentHash, consent_accepted: true, human_attended: true,
          simulated: true, max_submissions: 1, expires_at: new Date(Date.now() + 5 * 60000).toISOString()
        }}); await reload();
      }, 'primary'));
      card.append(review);
    }));
    if (job?.state === 'queued') card.append(button('Run approved local attempt', async () => {
      await api('/api/independent/run/' + encodeURIComponent(job.id), {}); await reload();
    }, 'primary'));
    if (job?.result) {
      entry(card, 'Local result', label(job.result.kind), 'Synthetic evidence only — never proof of an employer submission.');
      if (job.result.evidence) entry(card, 'Synthetic receipt', job.result.evidence.receipt_id, job.result.evidence.confirmation_text);
      if (job.result.final_preview) entry(card, 'Final checked preview', job.result.final_preview.sha256);
      if (job.result.kind === 'uncertain') card.append(el('p', 'Capacity is retained. No retry is available; manual evidence reconciliation is required.', 'pill amber'));
    }
    root.append(card);
  }
}
