import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router-dom'
import { RequireAuth } from './components/RequireAuth'
import { PRODUCT_NAME } from './lib/product'

// The console is a separate chunk: students on classroom wifi never download it.
const Teacher = lazy(() => import('./features/teacher'))

// Placeholders: Task 4 replaces the sign-in page, Task 12 the student's lesson.
function SignInPlaceholder() {
  return (
    <main className="login">
      <h1>{PRODUCT_NAME}</h1>
      <p className="muted">Sign-in comes next.</p>
    </main>
  )
}

function LearnPlaceholder() {
  return (
    <main className="login">
      <h1>{PRODUCT_NAME}</h1>
      <p className="muted">Your lesson comes next.</p>
    </main>
  )
}

export default function App() {
  return (
    <Suspense fallback={null}>
      <Routes>
        <Route path="/" element={<SignInPlaceholder />} />
        <Route path="/learn" element={<RequireAuth scope="student"><LearnPlaceholder /></RequireAuth>} />
        <Route path="/teacher/*" element={<Teacher />} />
      </Routes>
    </Suspense>
  )
}
