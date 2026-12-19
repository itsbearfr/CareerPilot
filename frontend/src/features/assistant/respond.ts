import type { WorkspaceData, Opportunity, Turn } from '@/types/demo'
export const prompts = [
  'Show remote internships',
  'Explain my fit',
  'Next interview',
  'Draft an enquiry',
  'Show saved opportunities',
]
export function answer(
  question: string,
  data: WorkspaceData,
  saved: string[],
  context?: Opportunity,
): Turn {
  const turn: Turn = { question, text: '', context: context?.id }
  const role = context ?? data.roles[0]!
  const q = question.toLowerCase()
  if (/saved|bookmark/.test(q)) {
    turn.text = saved.length
      ? 'Here are your saved demo opportunities.'
      : 'You have no saved demo opportunities yet. Use the bookmark beside a role.'
    turn.roles = [...saved]
  } else if (/interview|schedule/.test(q)) {
    const meeting = data.activities.find((a) => a.kind === 'Interview')
    const job = data.roles.find((j) => j.id === meeting?.jobId)
    turn.text =
      meeting && job
        ? `Your next interview is with ${job.company} for ${job.title} today at ${meeting.time}. ${meeting.note}`
        : 'No interviews are scheduled.'
  } else if (/draft|enquir|inquir|email/.test(q)) {
    turn.text = 'Here is a sample enquiry for ' + role.company + '.'
    turn.draft = `Hello ${role.company} team,\n\nI’m interested in the ${role.title} position. Could you share more about the day-to-day work and the next steps in the selection process?\n\nThank you,\nAlex`
  } else if (/fit|skill|match/.test(q)) {
    const overlap = role.skills.filter((s) => data.skills.includes(s))
    turn.text =
      `${role.title} at ${role.company} lists ${role.skills.join(', ')}. ` +
      (overlap.length
        ? `Your sample profile includes ${overlap.join(', ')}. Prepare an example of how you used ${overlap[0]}.`
        : 'There is no exact skill overlap in the sample profile. Check your projects for related experience.') +
      ' The match score is illustrative.'
    turn.roles = [role.id]
  } else if (/remote/.test(q)) {
    turn.text =
      'Here are three remote internships from the demo. Check location restrictions separately.'
    turn.roles = data.roles
      .filter((r) => r.mode === 'Remote')
      .slice(0, 3)
      .map((r) => r.id)
  } else {
    turn.text =
      'This local demo can show remote or saved roles, explain a fit, check your next interview or preview an enquiry. Try a suggestion below.'
  }
  return turn
}
