import {transfers} from './logic.mjs'

// Volatile by design. Browser suspension can shorten a grant but never extends it.
const vault = transfers()
chrome.runtime.onMessage.addListener((msg,sender,respond)=>{
  if (sender.id !== chrome.runtime.id || sender.url !== chrome.runtime.getURL('capture.html')) return
  if (msg?.type === 'revoke') {
    vault.revoke()
    respond({revoked:true})
  } else if (msg?.type === 'offer') {
    try { respond({code:chrome.runtime.id+'.'+vault.offer(msg.job)}) }
    catch { respond(null) }
  }
})
chrome.runtime.onMessageExternal.addListener((msg,sender,respond)=>{
  if (msg?.type !== 'claim' || typeof msg.code !== 'string') return
  respond(vault.claim(msg.code,sender))
})
