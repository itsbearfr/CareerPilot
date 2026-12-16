"use strict";


let assistantState={}, assistantBusy=false;


const A='/api/product/assistant';


const aLink=(url,title)=>{const a=el('a',title);if(/^https:\/\//.test(url||'')||/^\/api\/product\//.test(url||'')){a.href=url;a.target='_blank';a.rel='noopener noreferrer';}return a;};


function details(title,value){const d=el('details');d.append(el('summary',title));const p=el('pre',typeof value==='string'?value:JSON.stringify(value,null,2));d.append(p);return d;}


function sources(parent,items){const list=el('ul',undefined,'source-list');(items||[]).forEach(s=>{const li=el('li');li.append(aLink(s.url,s.title||s.id),el('span',' Â· '+(s.status||'backend record')+' Â· '+(s.reference||'')+' Â· '+(s.freshness||s.version||''),'caption'));list.append(li);});parent.append(list);}


function answerCard(question,result){const c=el('article',undefined,'card assistant-answer');c.append(el('p',question,'eyebrow'),el('p',result.text),el('p','Checked at '+fmt(result.checked_at)+' Â· '+label(result.mode),'caption'));


 if(result.records){const r=result.records;c.append(el('p',`Requested ceiling: ${r.requested_ceiling}/weekday. Effective ceiling: ${r.effective_ceiling??'unavailable'}. Gmail-accepted today: ${r.accepted_today??'unknown'}. Portal submissions: ${r.portal_submitted}.`));c.append(el('p',`CareerPilot accepted total: ${r.accepted_total??'unavailable'}; follow-ups: ${r.followups_sent??'unknown'}; bounces: ${r.bounces??'unknown'}; uncertain sends: ${r.uncertain_total??'unknown'}.`));c.append(el('p',r.weekday_sending_day?'Weekday sending schedule applies.':'Weekend: outbound outreach is not permitted today.'));c.append(el('p',r.fresh_monitoring?'Recent monitoring recorded.':'Monitoring is stale, incomplete or unverified. Absence of synchronized replies is not proof of no reply.','banner'));c.append(el('p','Data current through '+fmt(r.data_current_through)+' Â· expiry '+fmt(r.expiry)));if(r.hold_reason)c.append(el('p',r.hold_reason));c.append(el('p','Eligible queued contacts: '+(r.eligible_queued_contacts??'unknown / not pre-cleared')+'. '+r.eligible_queue_reason));c.append(details('Contact verification holds',r.contact_holds||[]));c.append(details('Companies and message status',(r.outreach_records||[]).map(x=>({company:x.company,kind:x.kind,status:x.status,delivery:x.delivery,at:x.accepted_at,reference:x.id}))),details('Follow-up schedule',r.followups||[]));for(const m of r.messages||[]){const d=el('details');d.append(el('summary',label(m.category)+': '+m.subject),el('p',m.body),aLink(m.url,'Open original message'));c.append(d);}if(!r.messages?.length)c.append(el('p','No synchronized campaign replies in this bounded result. See monitoring coverage above.'));}


 for(const p of result.model_result?.paragraphs||[]){c.append(el('p',p.text),el('p',p.source_ids.join(', '),'caption'));}


 if(result.model_result?.missing_evidence?.length)c.append(details('Missing evidence',result.model_result.missing_evidence));


 if(result.job_explanation)c.append(jdExplanation(result.job_explanation));


 for(const j of result.opportunities||[]){c.append(aLink(j.application_url,`${j.company} â€” ${j.title}`),el('p',(j.location||'Location unknown')+' Â· captured '+fmt(j.observed_at),'caption'));}


 if(result.generated){const g=result.generated;c.append(aLink(A+'/download/'+g.id+'/pdf','Download tailored PDF'),document.createTextNode(' Â· '),aLink(A+'/download/'+g.id+'/docx','Download editable DOCX'),details('Changes and gaps',{changes:g.change_summary,gaps:g.requirements_and_gaps,model_evidence:g.model_tailoring?.output}));}if(result.prospects?.length)c.append(details('Startup prospects â€” not advertised vacancies',result.prospects));sources(c,result.sources);return c;}


async function assistantReload(){assistantState=await api(A);$('assistant-model').textContent=assistantState.model.available?(assistantState.model.local_only?'Local '+assistantState.model.name+' configured. CV and email prompts stay on this laptop. Counts come from PostgreSQL.':'Approved generative provider configured. Operational counts still come from PostgreSQL.'):'Generative model unavailable. Backend status queries, document comparison and grounded exports work; free-form model answers await activation.';const root=$('document-list');root.replaceChildren();const context=$('chat-context');context.replaceChildren(new Option('No selected JD',''));for(const j of assistantState.job_options||[])context.append(new Option(j.title+(j.full_jd?'':' [JD incomplete]'),j.id));


 for(const d of Object.values(assistantState.documents||{}).reverse()){const c=el('section',undefined,'card');c.append(el('h3',d.filename),el('p',`Version ${d.version} Â· ${d.kind} Â· ${d.extraction_status} Â· ${d.id===assistantState.base_id?'Current approved local base':d.status}`),el('p',d.sha256,'caption'),details('Extracted content and sections',d.sections||d.text));if(d.comparison)c.append(details('Changes from approved CV',d.comparison),details('Compare with approved profile',d.profile_comparison));if(d.kind==='cv'&&d.id!==assistantState.base_id&&d.extraction_status==='readable'){const l=el('label'),check=document.createElement('input');check.type='checkbox';l.append(check,document.createTextNode(' I reviewed new/changed facts. Choose this as my local tailoring base; keep profile and outreach attachment unchanged.'));const b=button('Approve local base',async()=>{await api(A+'/base',{document_id:d.id,sha256:d.sha256,reviewed_changes:check.checked});await assistantReload();notice('Local base approved. External-use authority and outreach attachment unchanged.');});c.append(l,b);}if(d.kind==='jd'){context.append(new Option(d.filename,d.id));c.append(button('Explain JD',async()=>{$('chat-history').append(answerCard('Explain '+d.filename,await api(A+'/chat',{question:'Explain this job description',context_id:d.id})));view('chat');}),button('Generate tailored PDF + DOCX',()=>generateCV(d.id),'primary'));}root.append(c);}


 $('generated-list').replaceChildren();for(const d of Object.values(assistantState.generated||{}).reverse()){const c=el('section',undefined,'card');c.append(el('h3','Tailored CV draft'),el('p',d.status),el('p','Base version '+d.base_version+' Â· '+fmt(d.generated_at)),aLink(A+'/download/'+d.id+'/pdf','Download PDF'),document.createTextNode(' Â· '),aLink(A+'/download/'+d.id+'/docx','Download editable DOCX'),details('Changes',d.change_summary),details('Requirements and gaps',d.requirements_and_gaps),details('Model tailoring evidence',d.model_tailoring?.output||{status:'deterministic fallback'}),el('p','Layout: '+d.artifacts.layout_review+'. Not approved for sending.','caption'));$('generated-list').append(c);}


 await renderCampaignFeed();const history=$('chat-history');history.replaceChildren(...(assistantState.chat||[]).slice(-10).map(x=>answerCard(x.question,x.answer)));}


async function generateCV(key){try{notice('Building private, fact-preserving documentsâ€¦');await api(A+'/generate',{job_id:key,operation_id:crypto.randomUUID()});await assistantReload();notice('Draft PDF and DOCX ready. Outreach attachment unchanged.');}catch(e){notice(e.message);}}


$('chat-form').onsubmit=async e=>{e.preventDefault();if(assistantBusy)return;assistantBusy=true;const b=e.target.querySelector('button[type=submit]');b.disabled=true;try{const q=$('chat-question').value;const r=await api(A+'/chat',{question:q,context_id:$('chat-context').value||null});$('chat-history').append(answerCard(q,r));$('chat-history').scrollTop=$('chat-history').scrollHeight;$('chat-question').value='';}catch(err){notice(err.message);}finally{assistantBusy=false;b.disabled=false;}};


$('chat-upload').onclick=()=>{view('documents');$('document-file').focus();};


$('document-upload').onsubmit=async e=>{e.preventDefault();const f=$('document-file').files[0];if(!f)return;if(f.size>(assistantState.upload_limit_bytes||8*1024*1024))return notice('Maximum upload is 8 MiB.');try{const r=await fetch(A+'/upload',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-Document-Name':encodeURIComponent(f.name),'X-Document-Kind':$('document-kind').value},body:f});const body=await r.json();if(!r.ok)throw Error(body.detail||'Upload failed');await assistantReload();notice(body.extraction_status==='readable'?'Document extracted and compared. Approved facts unchanged.':'Document retained, but text is unreadable/scanned. OCR is not enabled.');}catch(err){notice(err.message);}};


$('jd-form').onsubmit=async e=>{e.preventDefault();try{await api(A+'/jd',{title:$('jd-title').value,text:$('jd-text').value});await assistantReload();notice('JD saved with its source status.');}catch(err){notice(err.message);}};


$('notification-permission').onclick=async()=>{if(!('Notification'in window))return notice('Browser notifications are unavailable. Dashboard alerts remain available.');notice('Browser notification permission: '+await Notification.requestPermission());};


async function refreshAlerts(){const result=await api(A+'/alerts');$('assistant-alerts').replaceChildren();for(const a of result.alerts){const c=el('article',undefined,'card');c.append(el('h3',a.kind),el('p',a.test?'TEST ONLY â€” excluded from campaign statistics':'Source: '+a.source_id,'caption'),el('p',a.source_wording),el('p',a.confirmed_at?'Confirmed source time: '+a.original_time+' Â· IST '+fmt(a.confirmed_at):'Time requires confirmation; no booking or reminder time inferred.'));if(a.source_url)c.append(aLink(a.source_url,'Original message'));c.append(button('Dismiss this alert',async()=>{await api(A+'/alerts',{action:'acknowledge',id:a.id});await refreshAlerts();}));$('assistant-alerts').append(c);


 if('Notification'in window&&Notification.permission==='granted'&&!a.browser_claimed){const claimed=await api(A+'/alerts',{action:'claim',id:a.id});if(claimed.claimed){try{new Notification('CareerPilot: '+a.kind,{body:a.test?'TEST deadline notification â€” no employer action.':'Open the private dashboard to review the source and required action.',tag:a.id});}catch(_){notice('Browser notification unavailable; the persistent alert is shown here.');}}}}


 if(!result.alerts.length)empty($('assistant-alerts'),'No pending local alerts. This does not establish complete mailbox coverage.');}


$('test-notification').onclick=async()=>{await api(A+'/alerts',{action:'test',id:crypto.randomUUID()});await refreshAlerts();notice('TEST deadline alert recorded. No real employer event or email.');};


$('save-reminders').onclick=async()=>{try{await api(A+'/alerts',{action:'preferences',hours:$('reminder-hours').value.split(',').map(Number)});await refreshAlerts();notice('Reminder offsets saved.');}catch(e){notice(e.message);}};


['What happened today?','Which companies did we contact this week?','Show suitable AI internships and startups in Jaipur','Who replied, and what do they want?','Which follow-ups are due?'].forEach(q=>$('assistant-prompts').append(button(q,()=>{$('chat-question').value=q;$('chat-question').focus();})));


(async()=>{for(let i=0;i<50;i++){if(data)break;await new Promise(r=>setTimeout(r,150));}if(!data)return;try{await assistantReload();await refreshAlerts();view('chat');setInterval(()=>refreshAlerts().catch(()=>{}),60000);}catch(e){notice(e.message);}})();



async function renderCampaignFeed(){
 const r=await api(A+'/operations');
 metrics('metrics',[[data.jobs.filter(j=>j.relevant).length,'Captured relevant internships'],[r.accepted_total??'Unknown','Gmail-accepted enquiries'],[r.bounces??'Unknown','Delivery failures'],[r.portal_submitted,'Portal submissions']]);
 $('automation-label').textContent='Portal automation parked';$('last-run').textContent='Campaign data through '+fmt(r.data_current_through);
 $('attention').replaceChildren();entry($('attention'),'Review source-backed alerts','Invitations and requests for availability are not confirmed bookings.');entry($('attention'),'Requested 30 / effective '+(r.effective_ceiling??'unknown'),'Initial enquiries and follow-ups share the weekday limit.',r.hold_reason);
 $('activity').replaceChildren();entry($('activity'),'Existing campaign service',r.outreach_stop?'Outreach STOP active':'Outreach enabled under existing authority','Expiry '+fmt(r.expiry));entry($('activity'),'Monitoring',r.fresh_monitoring?'Recent authorized thread coverage complete':'Stale or incomplete; no zero-replies assumption','Laptop and services must remain available.');
 document.querySelector('#outreach > .banner').textContent=r.outreach_stop?'Outreach STOP is active.':'Authorized outreach continues in the existing service; this workspace only reads its ledger.';metrics('outreach-stats',[[r.accepted_today??'Unknown','Accepted today'],[r.followups_sent??'Unknown','Follow-ups sent'],[r.outreach_remaining??'Unknown','Prospective remaining slots'],[r.effective_ceiling??'Unknown','Effective weekday ceiling']]);
 $('contacts').replaceChildren();for(const x of r.outreach_records||[])entry($('contacts'),x.company,label(x.status)+' / delivery '+x.delivery,x.kind+' Â· '+fmt(x.accepted_at));
 $('integrations').replaceChildren();entry($('integrations'),'Scheduler',r.data_current_through?'Canonical campaign receipt '+fmt(r.data_current_through):'No receipt observed','No manual tick from this workspace.');entry($('integrations'),'Discovery',r.source_status,'Captured official/source records; refresh runs through the existing scheduler.');entry($('integrations'),'Gmail',r.fresh_monitoring?'Monitoring current for selected campaign threads':'Coverage stale or incomplete','No unrelated mailbox access.');
 $('permissions').replaceChildren();entry($('permissions'),'Portal automation','Parked; application STOP active');entry($('permissions'),'Outreach health',r.hold_reason);entry($('permissions'),'Legacy uncertainty','Preserved; prospective CareerPilot budgets are not global accounting.');entry($('permissions'),'Private workspace','Documents/chat are local; external-use authority and outreach attachment are unchanged.');
 $('limits').replaceChildren();[[200,'Evaluations'],[50,'Preparations'],[30,'Application attempts (parked)'],[r.requested_ceiling,'Requested outreach'],[r.effective_ceiling,'Effective outreach']].forEach(([n,t])=>entry($('limits'),t,n));
 $('planning-toggle').closest('.card').hidden=true;
}

function jdExplanation(j){const root=el('section');root.append(el('h3',j.job.title),aLink(j.job.url,'Original job source'),el('p','Captured '+fmt(j.job.captured_at)+' Â· '+j.method,'caption'));for(const [key,value]of Object.entries(j.outline||{})){if(value)root.append(el('h4',label(key)),el('p',value));}const ul=el('ul');for(const r of j.requirements||[])ul.append(el('li',`${label(r.priority||r.kind)}: ${r.value}${r.evidence?' â€” '+label(r.evidence):''}`));root.append(el('h4','Requirements and evidence'),ul,el('p','Unknown: '+j.unknown.join(', ')),el('p',j.gap_note),el('p',j.next_action),details('Technical terms',j.glossary));return root;}
