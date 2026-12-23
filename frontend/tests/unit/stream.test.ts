import { expect, it } from 'vitest'
import { readReply } from '@/api/stream'

const end = JSON.stringify({ result: { version: 3, id: 'a', external_action: false } }) + '\n'
const frame = JSON.stringify({ delta: '₹25,000\n日本語' }) + '\n'

function reply(value: string) {
  const bytes = new window.TextEncoder().encode(value)
  const stream = new window.ReadableStream<Uint8Array>({
    start(controller) {
      for (const b of bytes) controller.enqueue(new Uint8Array([b]))
      controller.close()
    },
  })
  return new window.Response(stream, { headers: { 'content-type': 'application/x-ndjson' } })
}

it('checks split Unicode data before revealing it and requires the final receipt', async () => {
  const steps: string[] = []
  const result = await readReply(
    reply(frame + frame + end),
    new AbortController().signal,
    (s) => steps.push(s),
    async () => {
      steps.push('checked')
    },
  )
  expect(result.id).toBe('a')
  expect(steps).toEqual(['checked', '₹25,000\n日本語', 'checked', '₹25,000\n日本語₹25,000\n日本語'])
})
it('stops on a truncated or malformed stream and never accepts a second receipt', async () => {
  for (const part of [
    frame,
    end + end,
    frame + '{',
    frame.repeat(17) + end,
    '{"tool":"send"}\n' + end,
  ]) {
    await expect(
      readReply(
        reply(part),
        new AbortController().signal,
        () => {},
        async () => {},
      ),
    ).rejects.toThrow()
  }
})
it('discards buffered text when the workspace changes during a read', async () => {
  const abort = new AbortController()
  const steps: string[] = []
  await expect(
    readReply(
      reply(frame + end),
      abort.signal,
      (s) => steps.push(s),
      async () => abort.abort(),
    ),
  ).rejects.toThrow()
  expect(steps).toEqual([])
})
