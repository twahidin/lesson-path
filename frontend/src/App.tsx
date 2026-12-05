import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router-dom'
import { RequireAuth } from './components/RequireAuth'
import StudentApp from './features/student/StudentApp'
import SignInPage from './features/signin/SignInPage'

// The console is a separate chunk: students on classroom wifi never download it.
const Teacher = lazy(() => import('./features/teacher'))

export default function App() {
  return (
    <Suspense fallback={null}>
      <Routes>
        <Route path="/" element={<SignInPage />} />
        <Route path="/learn" element={<RequireAuth scope="student"><StudentApp /></RequireAuth>} />
        <Route path="/teacher/*" element={<Teacher />} />
      </Routes>
    </Suspense>
  )
}
