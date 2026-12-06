import { lazy, Suspense } from 'react'
import { createBrowserRouter, type RouteObject } from 'react-router-dom'
import { RequireAuth } from './components/RequireAuth'
import StudentApp from './features/student/StudentApp'
import SignInPage from './features/signin/SignInPage'

// The console is a separate chunk: students on classroom wifi never download it. Its own route
// objects (`teacherRoutes`, in `features/teacher/index.tsx`) are matched under `/teacher/*`.
const Teacher = lazy(() => import('./features/teacher'))

export const routes: RouteObject[] = [
  { path: '/', element: <SignInPage /> },
  { path: '/learn', element: <RequireAuth scope="student"><StudentApp /></RequireAuth> },
  { path: '/teacher/*', element: <Suspense fallback={null}><Teacher /></Suspense> },
]

export const router = createBrowserRouter(routes)
