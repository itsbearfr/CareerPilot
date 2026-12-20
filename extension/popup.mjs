import {listing,fillPractice} from './logic.mjs'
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
    const capture=await run(()=>location.protocol==='https:' ? [location.origin+location.pathname, window.getSelection().toString().slice(0,10000)]:null)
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
el('assist').onclick=async()=>{
  let ok=false
  try { ok=await run(fillPractice,[el('role').value]) } catch { ok=false }
  el('notice').textContent=ok?'Practice field filled.':'Requires the local practice page.'
}
