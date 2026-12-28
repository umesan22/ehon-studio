// The synopsis is saved in book.json as one "N. ..." line for each page
// (backend/ehon/pipeline/book.py).

// The same limit of a line as the server, counted in code points as the server does.
export const MAX_SYNOPSIS_LINE = 100

// One line for each of ``count`` pages, without the page numbers. Empty when it is missing.
export function synopsisLines(synopsis: string, count: number): string[] {
  const lines = synopsis ? synopsis.split('\n').map((line) => line.replace(/^\d+\.\s?/, '')) : []
  return Array.from({ length: count }, (_, i) => lines[i] ?? '')
}

// Line ``pageIndex`` (from 1) without its page number, or undefined when the synopsis has no such line.
export function synopsisLine(synopsis: string, pageIndex: number): string | undefined {
  const lines = synopsis ? synopsis.split('\n') : []
  const line = lines[pageIndex - 1]
  return line === undefined ? undefined : line.replace(/^\d+\.\s?/, '')
}

// A synopsis line is one line: a typed or pasted line break becomes a space.
export function oneLine(text: string): string {
  return text.replace(/\r\n|\r|\n/g, ' ')
}

// Puts oneLine(field's value) in the field with the caret where it was, and returns it.
// Changed in the field first: React then has nothing to write back, which would move
// the caret to the end.
export function oneLineInField(field: HTMLTextAreaElement): string {
  const typed = field.value
  const value = oneLine(typed)
  if (value !== typed) {
    const caret = oneLine(typed.slice(0, field.selectionStart)).length
    field.value = value
    field.setSelectionRange(caret, caret)
  }
  return value
}
