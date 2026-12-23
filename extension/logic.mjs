export function listing(url, company, title, description) {
  const u = new URL(url)
  if (u.protocol !== 'https:' || u.port || u.username || u.password || u.search || u.hash ||
      !/^(?:[a-z0-9-]+\.)+[a-z]{2,63}$/.test(u.hostname) ||
      /\.(local|internal|localhost)$/.test(u.hostname) || !company.trim() || !title.trim() ||
      description.length > 10000) throw new Error('Review the public URL and listing fields.')
  return JSON.stringify([{application_url:u.href, company:company.trim(), title:title.trim(), description}])
}
// Executed only by the active popup in the selected tab. No shared host privileges.
export function fillPractice(role) {
  if (location.origin !== 'http://127.0.0.1:8017' || location.pathname !== '/mock/careerpilot') return false
  const field = document.querySelector('input[data-careerpilot-practice="role"]')
  if (!role || !field || field.disabled || field.readOnly || field.type !== 'text') return false
  field.value = role
  return true
}

export function transfers(now = Date.now) {
  let pending = null
  function revoke() { pending = null }
  function offer(job) {
    revoke()
    if (!job || Object.keys(job).sort().join(',') !== 'application_url,company,description,title' ||
        !Object.values(job).every(value => typeof value === 'string') ||
        job.company.length > 150 || job.title.length > 240 || job.application_url.length > 2048) throw new Error('Invalid listing')
    const normalized = JSON.parse(listing(job.application_url,job.company,job.title,job.description))[0]
    const key = crypto.randomUUID()
    pending = {job:normalized, key, until:now()+120000}
    return key
  }
  function claim(key, sender) {
    if (!pending || pending.key !== key || sender.frameId !== 0 ||
        sender.origin !== 'http://127.0.0.1:8022' ||
        sender.url !== 'http://127.0.0.1:8022/v2/#/companies') return null
    const {job, until} = pending
    revoke()
    return now() < until ? job : null
  }
  return {offer, claim, revoke}
}

export function selectedListing() {
  if (location.protocol!=='https:' || window.top!==window) return null
  return [location.origin+location.pathname, window.getSelection().toString().slice(0,10000)]
}
