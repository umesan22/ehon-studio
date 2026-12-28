import { API_BASE } from '@/api/client'
import { getSample, sampleFileUrl, STATIC_SAMPLES } from '@/api/samples'
import type {
  Book,
  BookSummary,
  CreateBookRequest,
  JobResponse,
  Page,
  RegenerateTarget,
  SavePlanRequest,
} from '@/types'

export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export async function createBook(request: CreateBookRequest): Promise<Book> {
  const response = await fetch(`${API_BASE}/books`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  })
  if (!response.ok) {
    throw new Error(`POST /books failed: ${response.status}`)
  }
  return (await response.json()) as Book
}

export async function listBooks(): Promise<BookSummary[]> {
  const response = await fetch(`${API_BASE}/books`)
  if (!response.ok) {
    throw new Error(`GET /books failed: ${response.status}`)
  }
  return (await response.json()) as BookSummary[]
}

export async function getBook(bookId: string): Promise<Book> {
  if (STATIC_SAMPLES) return getSample(bookId)
  const response = await fetch(`${API_BASE}/books/${encodeURIComponent(bookId)}`)
  if (!response.ok) {
    throw new Error(`GET /books/${bookId} failed: ${response.status}`)
  }
  return (await response.json()) as Book
}

// The server serves a page again under the same name, so revision makes the browser fetch it again.
export function bookFileUrl(bookId: string, name: string, revision: number): string {
  if (STATIC_SAMPLES) return sampleFileUrl(bookId, name)
  return `${API_BASE}/books/${encodeURIComponent(bookId)}/files/${encodeURIComponent(name)}?r=${revision}`
}

// The server answers with Content-Disposition: attachment, so a link to it downloads the PDF.
export function bookPdfUrl(bookId: string): string {
  return `${API_BASE}/books/${encodeURIComponent(bookId)}/pdf`
}

export async function editBookTitle(bookId: string, title: string): Promise<Book> {
  const response = await fetch(`${API_BASE}/books/${encodeURIComponent(bookId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  })
  if (!response.ok) {
    throw new ApiError(`PATCH /books/${bookId} failed: ${response.status}`, response.status)
  }
  return (await response.json()) as Book
}

// Changes one synopsis line of a book whose pages are made. No page is made again.
export async function saveSynopsisLine(bookId: string, pageIndex: number, line: string): Promise<Book> {
  const url = `${API_BASE}/books/${encodeURIComponent(bookId)}/synopsis/${pageIndex}`
  const response = await fetch(url, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ line }),
  })
  if (!response.ok) {
    throw new ApiError(`PUT /books/${bookId}/synopsis/${pageIndex} failed: ${response.status}`, response.status)
  }
  return (await response.json()) as Book
}

export async function editPageText(bookId: string, pageIndex: number, text: string): Promise<Page> {
  const response = await fetch(`${API_BASE}/books/${encodeURIComponent(bookId)}/pages/${pageIndex}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }),
  })
  if (!response.ok) {
    throw new Error(`PATCH /books/${bookId}/pages/${pageIndex} failed: ${response.status}`)
  }
  return (await response.json()) as Page
}

export async function generateBook(bookId: string): Promise<JobResponse> {
  const response = await fetch(`${API_BASE}/books/${encodeURIComponent(bookId)}/generate`, {
    method: 'POST',
  })
  if (!response.ok) {
    throw new ApiError(`POST /books/${bookId}/generate failed: ${response.status}`, response.status)
  }
  return (await response.json()) as JobResponse
}

// The job that makes the title, the main character and the synopsis of a draft, all again.
export async function planDraft(bookId: string): Promise<JobResponse> {
  const response = await fetch(`${API_BASE}/books/${encodeURIComponent(bookId)}/plan`, {
    method: 'POST',
  })
  if (!response.ok) {
    throw new ApiError(`POST /books/${bookId}/plan failed: ${response.status}`, response.status)
  }
  return (await response.json()) as JobResponse
}

export async function saveDraftPlan(bookId: string, plan: SavePlanRequest): Promise<Book> {
  const response = await fetch(`${API_BASE}/books/${encodeURIComponent(bookId)}/plan`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(plan),
  })
  if (!response.ok) {
    throw new ApiError(`PUT /books/${bookId}/plan failed: ${response.status}`, response.status)
  }
  return (await response.json()) as Book
}

export async function resumeBook(bookId: string): Promise<JobResponse> {
  const response = await fetch(`${API_BASE}/books/${encodeURIComponent(bookId)}/resume`, {
    method: 'POST',
  })
  if (!response.ok) {
    throw new ApiError(`POST /books/${bookId}/resume failed: ${response.status}`, response.status)
  }
  return (await response.json()) as JobResponse
}

// A queued job ends at once; a running one ends with a canceled event when it stops.
export async function cancelJob(jobId: string): Promise<void> {
  const response = await fetch(`${API_BASE}/jobs/${encodeURIComponent(jobId)}/cancel`, {
    method: 'POST',
  })
  if (!response.ok) {
    throw new ApiError(`POST /jobs/${jobId}/cancel failed: ${response.status}`, response.status)
  }
}

export async function deleteBook(bookId: string): Promise<void> {
  const response = await fetch(`${API_BASE}/books/${encodeURIComponent(bookId)}`, {
    method: 'DELETE',
  })
  if (!response.ok) {
    throw new ApiError(`DELETE /books/${bookId} failed: ${response.status}`, response.status)
  }
}

export async function regeneratePage(
  bookId: string,
  pageIndex: number,
  target: RegenerateTarget,
): Promise<JobResponse> {
  const response = await fetch(`${API_BASE}/books/${encodeURIComponent(bookId)}/pages/${pageIndex}/regenerate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ target }),
  })
  if (!response.ok) {
    throw new Error(`POST /books/${bookId}/pages/${pageIndex}/regenerate failed: ${response.status}`)
  }
  return (await response.json()) as JobResponse
}
