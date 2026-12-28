import { type FormEvent, useEffect, useId, useState } from 'react'
import type { AgeRange, ArtStyle, Aspect, CreateBookRequest } from '@/types'
import styles from '@/components/BookForm/BookForm.module.scss'

// Keep the hints in sync with AGE_RULES in backend/ehon/models/age_rules.py.
const AGE_OPTIONS: { value: AgeRange; label: string; hint: string }[] = [
  { value: '0-2', label: '0〜2歳', hint: '1ページに1文、20文字まで。ひらがなだけで、擬音やくり返しを中心に書きます。' },
  { value: '3-5', label: '3〜5歳', hint: '1ページに1〜2文、50文字まで。ひらがなとカタカナで書きます。' },
  { value: '6-8', label: '6〜8歳', hint: '1ページに2〜3文、100文字まで。やさしい漢字にふりがなを付けて書きます。' },
  { value: '9-11', label: '9〜11歳', hint: '1ページに3〜4文、150文字まで。漢字にふりがなを付けて書きます。' },
  {
    value: '12+',
    label: '12歳〜',
    hint: '1ページに4〜5文、200文字まで。漢字を使い、ふりがなは難しい語だけに付けます。',
  },
]

const STYLE_OPTIONS: { value: ArtStyle; label: string }[] = [
  { value: 'watercolor', label: '水彩' },
  { value: 'crayon', label: 'クレヨン' },
  { value: 'colored_pencil', label: '色鉛筆' },
  { value: 'paper_cutout', label: '切り絵' },
  { value: 'anime', label: 'アニメ風' },
  { value: 'oil', label: '油絵風' },
]

const ASPECT_OPTIONS: { value: Aspect; label: string }[] = [
  { value: 'landscape', label: '横長（4:3）' },
  { value: 'portrait', label: '縦長（3:4）' },
]

// Mirrors MIN_PAGES, MAX_PAGES and DEFAULT_PAGE_COUNT in the backend (pipeline/book.py, schemas.py).
export const MIN_PAGES = 3
export const MAX_PAGES = 12
const DEFAULT_PAGE_COUNT = 5

const EMPTY_MESSAGE = '作りたい絵本を入力してください'
const PAGE_COUNT_MESSAGE = `ページ数は${MIN_PAGES}から${MAX_PAGES}までの整数で入力してください`
const FAILED_MESSAGE = '絵本を作れませんでした。サーバーの状態を確かめてください'

function parsePageCount(value: string): number | null {
  if (!/^\d+$/.test(value.trim())) return null
  const count = Number(value)
  return count >= MIN_PAGES && count <= MAX_PAGES ? count : null
}

// plan: the model makes the synopsis to check first. write: the synopsis is written by hand.
// now: every page is made at once, without checking the synopsis.
export type BookFormMode = 'plan' | 'write' | 'now'

type Props = {
  onSubmit: (request: CreateBookRequest, mode: BookFormMode) => Promise<void>
}

function BookForm({ onSubmit }: Props) {
  const [requestText, setRequestText] = useState('')
  const [ageRange, setAgeRange] = useState<AgeRange>('3-5')
  const [artStyle, setArtStyle] = useState<ArtStyle>('watercolor')
  const [narration, setNarration] = useState(true)
  const [aspect, setAspect] = useState<Aspect>('landscape')
  // Kept as typed, so a wrong value can be shown and checked on submit.
  const [pageCount, setPageCount] = useState(String(DEFAULT_PAGE_COUNT))
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [ageHelpOpen, setAgeHelpOpen] = useState(false)
  const ageHelpId = useId()

  // Esc closes the tooltip whether it was opened by the mouse or by focus.
  useEffect(() => {
    if (!ageHelpOpen) return
    function handleKeyDown(event: KeyboardEvent): void {
      if (event.key === 'Escape') setAgeHelpOpen(false)
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [ageHelpOpen])

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    await submit('plan')
  }

  async function submit(mode: BookFormMode): Promise<void> {
    const text = requestText.trim()
    // A synopsis written by hand needs no theme.
    if (!text && mode !== 'write') {
      setError(EMPTY_MESSAGE)
      return
    }
    const pages = parsePageCount(pageCount)
    if (pages === null) {
      setError(PAGE_COUNT_MESSAGE)
      return
    }
    setError(null)
    setSubmitting(true)
    try {
      await onSubmit(
        {
          request_text: text,
          age_range: ageRange,
          art_style: artStyle,
          narration,
          page_count: pages,
          aspect,
          draft: mode !== 'now',
        },
        mode,
      )
    } catch {
      setError(FAILED_MESSAGE)
      setSubmitting(false)
    }
  }

  return (
    // noValidate: the checks show our own messages instead of the browser's.
    <form onSubmit={handleSubmit} noValidate>
      <div>
        <label htmlFor="request-text">作りたい絵本</label>
        <textarea
          id="request-text"
          required
          placeholder="例: キツネの絵本"
          value={requestText}
          onChange={(e) => setRequestText(e.target.value)}
        />
      </div>
      <div>
        <div className={styles.heading}>
          <label htmlFor="age-range">対象年齢</label>
          {/* The tooltip is inside the hover area, so the mouse can move onto it to read it. */}
          <div
            className={styles.help}
            onMouseEnter={() => setAgeHelpOpen(true)}
            onMouseLeave={() => setAgeHelpOpen(false)}
          >
            <button
              type="button"
              className={styles.helpButton}
              aria-label="対象年齢の説明"
              aria-describedby={ageHelpId}
              onFocus={() => setAgeHelpOpen(true)}
              onBlur={() => setAgeHelpOpen(false)}
            >
              ?
            </button>
            <div id={ageHelpId} role="tooltip" className={styles.tooltip} hidden={!ageHelpOpen}>
              <ul>
                {AGE_OPTIONS.map((o) => {
                  const line = `${o.label}: ${o.hint}`
                  return <li key={o.value}>{o.value === ageRange ? <strong>{line}</strong> : line}</li>
                })}
              </ul>
            </div>
          </div>
        </div>
        <select id="age-range" value={ageRange} onChange={(e) => setAgeRange(e.target.value as AgeRange)}>
          {AGE_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      </div>
      <div>
        <label htmlFor="art-style">絵のタッチ</label>
        <select id="art-style" value={artStyle} onChange={(e) => setArtStyle(e.target.value as ArtStyle)}>
          {STYLE_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      </div>
      <div>
        <label htmlFor="page-count">ページ数</label>
        <input
          id="page-count"
          type="number"
          min={MIN_PAGES}
          max={MAX_PAGES}
          step={1}
          value={pageCount}
          onChange={(e) => setPageCount(e.target.value)}
        />
      </div>
      <fieldset>
        <legend>絵の向き</legend>
        {ASPECT_OPTIONS.map((o) => (
          <label key={o.value}>
            <input type="radio" name="aspect" checked={aspect === o.value} onChange={() => setAspect(o.value)} />
            {o.label}
          </label>
        ))}
      </fieldset>
      <fieldset>
        <legend>読み上げ</legend>
        <label>
          <input type="radio" name="narration" checked={narration} onChange={() => setNarration(true)} />要
        </label>
        <label>
          <input type="radio" name="narration" checked={!narration} onChange={() => setNarration(false)} />
          不要
        </label>
      </fieldset>
      {error && <p role="alert">{error}</p>}
      <p className={styles.note}>あらすじを先に確かめて直してから、絵本を作れます。</p>
      <div className={styles.actions}>
        <button type="submit" disabled={submitting}>
          あらすじを作る
        </button>
        <button type="button" disabled={submitting} onClick={() => void submit('write')}>
          あらすじを自分で書く
        </button>
        <button type="button" disabled={submitting} onClick={() => void submit('now')}>
          すぐ絵本を作る
        </button>
      </div>
    </form>
  )
}

export default BookForm
