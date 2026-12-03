import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { Blob as NodeBlob, File as NodeFile } from 'node:buffer'
import { afterAll, afterEach, beforeAll, beforeEach } from 'vitest'
import { server } from './msw'

// jsdom replaces FormData, File and Blob with its own classes, which Node's fetch (and so
// MSW's interceptor) cannot serialise: a multipart upload dies inside FormData.forEach.
// Real browsers have no such split. Put Node's matching trio back so uploads can be tested.
// Node's own FormData is not exported anywhere once jsdom has shadowed it, but a Response
// parses one into existence, and it must be Node's (a second copy of undici fails fetch's
// brand check).
const NodeFormData = (
  await new Response('a=1', { headers: { 'content-type': 'application/x-www-form-urlencoded' } }).formData()
).constructor as typeof FormData
Object.assign(globalThis, { FormData: NodeFormData, File: NodeFile, Blob: NodeBlob })

// 'error', not 'warn': a request no handler covers is a route the client got wrong, and
// must fail loudly rather than fall through to a network that is not there.
beforeAll(() => server.listen({ onUnhandledRequest: 'error' }))
beforeEach(() => {
  sessionStorage.clear()
})
afterEach(() => {
  cleanup() // globals are off, so testing-library cannot register this itself
  server.resetHandlers()
  sessionStorage.clear()
})
afterAll(() => server.close())
