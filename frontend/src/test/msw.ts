import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'

/** Must equal VITE_API_BASE in vite.config.ts's test block. */
export const ORIGIN = 'http://localhost:8000'

export const server = setupServer()

export interface Seen {
  method: string
  /** Path and query, exactly as sent. */
  url: string
  path: string
  params: Record<string, string>
  authorization: string | null
  contentType: string | null
  /** Parsed JSON body, or null when there is none or it is not JSON. */
  json: unknown
  raw: Request
}

/** Answers every /api/* request with 200 `{}` and records what arrived. Handlers added
 *  later with server.use() win, so a test can override one path and still record the rest. */
export function recordAll(): Seen[] {
  const seen: Seen[] = []
  server.use(
    http.all(`${ORIGIN}/api/*`, async ({ request }) => {
      const url = new URL(request.url)
      let json: unknown = null
      try { json = await request.clone().json() } catch { /* no body, or not JSON */ }
      seen.push({
        method: request.method,
        url: url.pathname + url.search,
        path: url.pathname,
        params: Object.fromEntries(url.searchParams),
        authorization: request.headers.get('authorization'),
        contentType: request.headers.get('content-type'),
        json,
        raw: request,
      })
      return HttpResponse.json({})
    }),
  )
  return seen
}

export const reply = (method: keyof typeof http, path: string, status: number, body?: unknown) =>
  server.use((http[method] as typeof http.get)(`${ORIGIN}${path}`, () =>
    body === undefined
      ? new HttpResponse(null, { status })
      : HttpResponse.json(body as Record<string, unknown>, { status })))
