import { describe, expect, it } from 'vitest'
import { AGE_LABELS, MAX_CHARS, countChars } from '@/ageRules'

describe('MAX_CHARS', () => {
  it('has the max_chars of AGE_RULES', () => {
    expect(MAX_CHARS).toEqual({ '0-2': 20, '3-5': 50, '6-8': 100, '9-11': 150, '12+': 200 })
  })
})

describe('AGE_LABELS', () => {
  it('has the labels of AGE_RULES', () => {
    expect(AGE_LABELS).toEqual({
      '0-2': '0〜2歳',
      '3-5': '3〜5歳',
      '6-8': '6〜8歳',
      '9-11': '9〜11歳',
      '12+': '12歳〜',
    })
  })
})

describe('countChars', () => {
  it('does not count spaces, tabs and line breaks', () => {
    expect(countChars('きつね が　もり\tを\nあるく\r\n。')).toBe(11)
  })

  it('counts an emoji as one character', () => {
    expect(countChars('きつね🦊')).toBe(4)
    expect(countChars('𠮷')).toBe(1)
  })

  it('takes the same spaces as Python', () => {
    expect(countChars('あ\u{feff}い')).toBe(3)
    expect(countChars('あ\u{85}\u{1c}\u{1d}\u{1e}\u{1f}い')).toBe(2)
  })

  it('counts nothing in an empty text', () => {
    expect(countChars('')).toBe(0)
    expect(countChars(' 　\n')).toBe(0)
  })
})
