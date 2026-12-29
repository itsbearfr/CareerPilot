import {listing,fillPractice,selectedListing} from './logic.mjs'
const el = id => document.getElementById(id)
const run = async (func,args=[]) => {
  const [tab] = await chrome.tabs.query({active:true,currentWindow:true})
  const [response] = await chrome.scripting.executeScript({target:{tabId:tab.id},func,args})
  return response.result
}
document.addEventListener('input',()=>{ el('output').value='' })
el('read').onclick=async()=>{
  el('output').value=''
  try {
    const capture=await run(selectedListing)
    if(!capture) throw new Error()
    el('address').value=capture[0]
    el('selection').value=capture[1]
    el('notice').textContent='Review this selection. Query strings and fragments were omitted.'
  } catch { el('notice').textContent='Choose a public HTTPS listing or paste it manually.' }
}
el('save').onclick=()=>{
  try {
    el('output').value=listing(...['address','company','role','selection'].map(id=>el(id).value))
    el('output').select()
    el('notice').textContent='Copy the selection and confirm the preview in Companies.'
  } catch { el('notice').textContent='Use a public HTTPS URL without a query and enter a company and role.' }
}
function resetPractice(){
  el('confirm').hidden=true
  el('preview').textContent=''
}
document.addEventListener('input',resetPractice)
el('read').addEventListener('click',resetPractice)
el('assist').onclick=()=>{
  const role=el('role').value.trim()
  if (!role) {
    el('notice').textContent='Enter a role first.'
    el('role').focus()
    return
  }
  el('preview').textContent=role
  el('notice').textContent=''
  el('confirm').hidden=false
  el('cancel').focus()
}
el('cancel').onclick=()=>{
  resetPractice()
  el('notice').textContent='Cancelled. No field was changed.'
  el('assist').focus()
}
el('apply').onclick=async()=>{
  const role=el('preview').textContent
  if (el('confirm').hidden || !role || role!==el('role').value.trim()) return
  resetPractice()
  el('assist').focus()
  let ok=false
  try { ok=await run(fillPractice,[role]) } catch { ok=false }
  el('notice').textContent=ok?'Practice field filled.':'Requires the local practice page.'
}

function clearLink(){
  if (el('link').value) void chrome.runtime.sendMessage({type:'revoke'}).catch(()=>{})
  el('link').value=''
}
document.addEventListener('input',clearLink)
el('read').addEventListener('click',clearLink)
el('issue').onclick=async()=>{
  try {
    const raw=listing(...['address','company','role','selection'].map(id=>el(id).value))
    if (!el('output').value || raw!==el('output').value) throw new Error()
    const {code}=await chrome.runtime.sendMessage({type:'offer',job:JSON.parse(raw)[0]})
    if (!code || raw!==el('output').value) {
      await chrome.runtime.sendMessage({type:'revoke'})
      throw new Error()
    }
    el('link').value=code
    el('link').select()
    el('notice').textContent='Copy once. In Companies, choose Receive from extension. Review before saving.'
  } catch { el('notice').textContent='Prepare a reviewed import first.' }
}
el('revoke').onclick=async()=>{
  el('link').value=''
  try {
    await chrome.runtime.sendMessage({type:'revoke'})
    el('notice').textContent='Unused handoff discarded. Cancel any preview already received in Companies.'
  } catch { el('notice').textContent='Could not check the handoff. Close the browser to discard it.' }
}
