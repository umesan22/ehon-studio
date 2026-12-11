// Mirrors backend/ehon/schemas.py and the request/response bodies of the API.

export type AgeRange = '0-2' | '3-5' | '6-8' | '9-11' | '12+'

export type ArtStyle = 'watercolor' | 'crayon' | 'colored_pencil' | 'paper_cutout' | 'anime' | 'oil'

export type PageStatus = 'pending' | 'running' | 'done' | 'failed'

export type Ruby = {
  surface: string
  kana: string
}

export type Page = {
  index: number
  text: string
  reading: string
  ruby: Ruby[]
  warnings: string[]
  image_prompt: string
  image: string | null
  image_with_text: string | null
  narration: boolean
  audio: string | null
  tts_engine: string | null
  status: PageStatus
  failed_stage: string | null
}

export type Book = {
  id: string
  request_text: string
  age_range: AgeRange
  art_style: ArtStyle
  narration: boolean
  character_sheet: string
  synopsis: string
  reference_image: string | null
  created_at: string
  pages: Page[]
}

export type CreateBookRequest = {
  request_text: string
  age_range: AgeRange
  art_style: ArtStyle
  narration: boolean
}

export type AddPageResponse = {
  job_id: string
  page_index: number
}
