import { describe, expect, it } from 'vitest'
import { oneLine, oneLineInField, synopsisLine, synopsisLines } from '@/synopsis'

describe('synopsisLines', () => {
  it('gives one line for each page without the page numbers', () => {
    expect(synopsisLines('1. きつねが あるく。\n2. うさぎに あう。', 2)).toEqual([
      'きつねが あるく。',
      'うさぎに あう。',
    ])
  })

  it('gives empty lines for the pages it does not have', () => {
    expect(synopsisLines('1. きつねが あるく。', 3)).toEqual(['きつねが あるく。', '', ''])
    expect(synopsisLines('', 2)).toEqual(['', ''])
  })
})

describe('oneLine', () => {
  it('turns every kind of line break into a space', () => {
    expect(oneLine('あ\nい\r\nう\rえ')).toBe('あ い う え')
  })
})

describe('oneLineInField', () => {
  it('keeps the caret where it was', () => {
    const field = document.createElement('textarea')
    document.body.append(field)
    field.value = 'あい\nうえ'
    field.setSelectionRange(3, 3)

    expect(oneLineInField(field)).toBe('あい うえ')
    expect(field.value).toBe('あい うえ')
    expect(field.selectionStart).toBe(3)
    field.remove()
  })
})

describe('synopsisLine', () => {
  it('gives the line of the page without its page number', () => {
    expect(synopsisLine('1. きつねが あるく。\n2. ', 1)).toBe('きつねが あるく。')
    expect(synopsisLine('1. きつねが あるく。\n2. ', 2)).toBe('')
  })

  it('gives undefined for a page the synopsis has no line of', () => {
    expect(synopsisLine('1. きつねが あるく。', 2)).toBeUndefined()
    expect(synopsisLine('', 1)).toBeUndefined()
  })
})
