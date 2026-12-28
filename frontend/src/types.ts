// Mirrors backend/ehon/schemas.py and the request/response bodies of the API.

export type AgeRange = '0-2' | '3-5' | '6-8' | '9-11' | '12+'

export type ArtStyle = 'watercolor' | 'crayon' | 'colored_pencil' | 'paper_cutout' | 'anime' | 'oil'

export type Aspect = 'landscape' | 'portrait'

export type PageStatus = 'pending' | 'running' | 'done' | 'failed' | 'canceled'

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
  page_count: number
  aspect: Aspect
  title: string
  character_sheet: string
  synopsis: string
  reference_image: string | null
  // True while the synopsis is checked before the pages are made.
  draft: boolean
  created_at: string
  pages: Page[]
  // The job making the synopsis of a draft. Only GET /books/{id} gives it.
  plan_job_id?: string | null
}

export type BookSummaryStatus = 'draft' | 'making' | 'done' | 'failed' | 'canceled'

export type BookSummary = {
  id: string
  title: string
  request_text: string
  age_range: AgeRange
  art_style: ArtStyle
  page_count: number
  cover: string | null
  status: BookSummaryStatus
  created_at: string
}

export type CreateBookRequest = {
  request_text: string
  age_range: AgeRange
  art_style: ArtStyle
  narration: boolean
  page_count: number
  aspect: Aspect
  // A draft opens the synopsis screen before the pages are made. Its request_text may be empty.
  draft?: boolean
}

// The title, character name and synopsis lines of a draft, saved as they are typed.
export type SavePlanRequest = {
  title: string
  character_name: string
  synopsis: string[]
}

// Mirrors backend/ehon/pipeline/progress.py.
export type ProgressStage =
  | 'plan'
  | 'story'
  | 'reading'
  | 'scene'
  | 'image'
  | 'textlayer'
  | 'tts'
  | 'loading'
  | 'download'
  | 'done'
  | 'failed'
  | 'canceled'

export type ProgressEvent = {
  stage: ProgressStage
  label: string
  stage_percent: number
  overall_percent: number
  message: string
  // Optional, so the events of other jobs can leave them out.
  page?: number | null
  pages?: number | null
}

export type RegenerateTarget = 'image' | 'image_prompt' | 'text' | 'audio' | 'all'

export type JobResponse = {
  job_id: string
}

// Mirrors DictionaryEntry in backend/ehon/reading/dictionary.py.
export type DictionaryEntry = {
  surface: string
  kana: string
  note: string
}

// Mirrors desktop/src/setup.ts: the first-run setup of the desktop app.
export type SetupStepId = 'check' | 'python' | 'models' | 'launch'
export type SetupStepStatus = 'pending' | 'running' | 'done' | 'failed'

export type SetupStep = {
  id: SetupStepId
  label: string
  status: SetupStepStatus
  percent: number | null
  message: string
}

export type SetupState = {
  steps: SetupStep[]
  warnings: string[]
  error: string | null
  logFile: string | null
  finished: boolean
}

// Set by desktop/src/preload.ts while the first-run setup is needed.
export type SetupBridge = {
  getState: () => Promise<SetupState | null>
  onState: (listener: (state: SetupState) => void) => () => void
  retry: () => void
}
