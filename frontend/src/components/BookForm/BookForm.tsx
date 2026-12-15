import { type FormEvent, useState } from 'react'
import type { AgeRange, ArtStyle, CreateBookRequest } from '../../types'

// Keep the hints in sync with AGE_RULES in backend/ehon/models/age_rules.py.
const AGE_OPTIONS: { value: AgeRange; label: string; hint: string }[] = [
  { value: '0-2', label: '0〜2歳', hint: '1ページに1文、20文字まで。ひらがなだけで、擬音やくり返しを中心に書きます。' },
  { value: '3-5', label: '3〜5歳', hint: '1ページに1〜2文、50文字まで。ひらがなとカタカナで書きます。' },
  { value: '6-8', label: '6〜8歳', hint: '1ページに2〜3文、100文字まで。やさしい漢字にふりがなを付けて書きます。' },
  { value: '9-11', label: '9〜11歳', hint: '1ページに3〜4文、150文字まで。漢字にふりがなを付けて書きます。' },
  { value: '12+', label: '12歳〜', hint: '1ページに4〜5文、200文字まで。漢字を使い、ふりがなは難しい語だけに付けます。' },
]

const STYLE_OPTIONS: { value: ArtStyle; label: string }[] = [
  { value: 'watercolor', label: '水彩' },
  { value: 'crayon', label: 'クレヨン' },
  { value: 'colored_pencil', label: '色鉛筆' },
  { value: 'paper_cutout', label: '切り絵' },
  { value: 'anime', label: 'アニメ風' },
  { value: 'oil', label: '油絵風' },
]

const EMPTY_MESSAGE = '作りたい絵本を入力してください'
const FAILED_MESSAGE = '絵本を作れませんでした。サーバーの状態を確かめてください'

type Props = {
  onSubmit: (request: CreateBookRequest) => Promise<void>
}

function BookForm({ onSubmit }: Props) {
  const [requestText, setRequestText] = useState('')
  const [ageRange, setAgeRange] = useState<AgeRange>('3-5')
  const [artStyle, setArtStyle] = useState<ArtStyle>('watercolor')
  const [narration, setNarration] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const ageHint = AGE_OPTIONS.find((o) => o.value === ageRange)?.hint

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    const text = requestText.trim()
    if (!text) {
      setError(EMPTY_MESSAGE)
      return
    }
    setError(null)
    setSubmitting(true)
    try {
      await onSubmit({ request_text: text, age_range: ageRange, art_style: artStyle, narration })
    } catch {
      setError(FAILED_MESSAGE)
      setSubmitting(false)
    }
  }

  return (
    // noValidate: the empty check shows our own message instead of the browser's.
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
        <label htmlFor="age-range">対象年齢</label>
        <select
          id="age-range"
          aria-describedby="age-range-hint"
          value={ageRange}
          onChange={(e) => setAgeRange(e.target.value as AgeRange)}
        >
          {AGE_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
        <p id="age-range-hint">{ageHint}</p>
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
      <button type="submit" disabled={submitting}>
        絵本を作る
      </button>
    </form>
  )
}

export default BookForm
