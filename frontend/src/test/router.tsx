import { render, type RenderResult } from '@testing-library/react'
import type { ReactElement } from 'react'
import { createMemoryRouter, RouterProvider, type RouteObject } from 'react-router-dom'

export interface RenderRouteOptions {
  /** The route pattern the page is mounted at. */
  path?: string
  /** Where the router starts. */
  url?: string
  /** Other routes, so a test can see where a link or a redirect lands. */
  routes?: { path: string; element: ReactElement }[]
}

/** Renders a page through a data router (`createMemoryRouter`), so a page may use
 *  `useBlocker` and the other data-router hooks. */
export function renderRoute(
  ui: ReactElement,
  { path = '/', url = path, routes = [] }: RenderRouteOptions = {},
): RenderResult {
  const objects: RouteObject[] = [{ path, element: ui }, ...routes]
  const router = createMemoryRouter(objects, { initialEntries: [url] })
  return render(<RouterProvider router={router} />)
}
