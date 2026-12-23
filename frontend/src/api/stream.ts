/** Only the final frame acknowledges a committed assistant operation. */
type Receipt = { version: number; id: string; external_action: false }

export async function readReply(
  response: Response,
  signal: AbortSignal,
  show: (text: string) => void,
  verify: () => Promise<void>,
): Promise<Receipt> {
  if (!response.body || response.headers.get('content-type')?.split(';')[0] !== 'application/x-ndjson') {
    throw new Error('Missing reply stream')
  }
  const reader = response.body.getReader()
  const decoder = new window.TextDecoder('utf-8', { fatal: true })
  let data = '',
    partial = '',
    count = 0,
    bytes = 0
  let receipt: Receipt | undefined
  try {
    while (true) {
      signal.throwIfAborted()
      const next = await reader.read()
      signal.throwIfAborted()
      if (next.done) break
      bytes += next.value.byteLength
      if (bytes > 131072) throw new Error('Reply too large')
      data += decoder.decode(next.value, { stream: true })
      let end = data.indexOf('\n')
      let changed = false
      while (end >= 0) {
        if (receipt || ++count > 17) throw new Error('Invalid reply frames')
        const row = JSON.parse(data.slice(0, end))
        data = data.slice(end + 1)
        if (!row || typeof row !== 'object' || Object.keys(row).length !== 1)
          throw new Error('Invalid reply frame')
        if (typeof row.delta === 'string' && row.delta.length && count <= 16) {
          partial += row.delta
          changed = true
        } else if (
          typeof row.result?.id === 'string' &&
          row.result.id &&
          row.result.external_action === false &&
          Number.isSafeInteger(row.result.version) &&
          row.result.version > 0
        ) {
          receipt = row.result as Receipt
        } else throw new Error('Invalid reply')
        end = data.indexOf('\n')
      }
      if (changed) {
        await verify()
        signal.throwIfAborted()
        show(partial)
      }
    }
    if (!receipt || data || decoder.decode()) throw new Error('Incomplete reply')
    return receipt
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}
