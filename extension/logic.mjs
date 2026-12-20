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
