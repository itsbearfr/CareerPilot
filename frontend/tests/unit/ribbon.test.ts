import { expect, it } from 'vitest'
import { backingWidth, draw } from '@/features/overview/ribbon'

it('fits the ribbon to its container and bounds the backing image at high density', () => {
  expect(backingWidth(244, 123, 1)).toBe(610)
  expect(backingWidth(488, 123, 1)).toBe(610)
  expect(backingWidth(244, 123, 2)).toBeGreaterThan(610)
  expect(backingWidth(4096, 2048, 4)).toBe(1464)
  expect(backingWidth(0, 0, 1)).toBe(2)
})

it('finishes in four batches with a transparent margin and a visible ribbon', () => {
  const width = 244
  const height = 123
  const data = new Uint8ClampedArray(width * height * 4)
  const work = draw({ width, height, data } as ImageData)
  expect([work.next().done, work.next().done, work.next().done, work.next().done]).toEqual([
    false,
    false,
    false,
    true,
  ])
  const alpha = data.filter((_, i) => i % 4 === 3)
  expect(alpha[0]).toBe(0)
  expect(alpha.at(-1)).toBe(0)
  expect(alpha.filter((a) => a === 255).length).toBeGreaterThan(width * height * 0.1)
})
