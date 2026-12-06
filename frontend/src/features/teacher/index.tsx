import { Link, Outlet, useNavigate, useRoutes, type RouteObject } from 'react-router-dom'
import { RequireAuth } from '../../components/RequireAuth'
import { clearTeacherToken } from '../../lib/auth'
import '../../styles/console.css'
import AccountsPage from './AccountsPage'
import ClassesPage from './ClassesPage'
import ClassPage from './ClassPage'
import HandoutReview from './HandoutReview'
import LessonEditor from './LessonEditor'
import LessonsPage from './LessonsPage'
import LiveNow from './LiveNow'
import LoginPage from './LoginPage'
import { MeProvider, useIsAdmin } from './me'
import PinSheet from './PinSheet'
import PresenterPage from './PresenterPage'
import RunPage from './RunPage'
import { Wordmark } from './Wordmark'

/** The signed-in frame: a header with the way home (and, for the admin, to the teacher
 *  accounts) and out, then the page. */
function Console() {
  const navigate = useNavigate()
  const isAdmin = useIsAdmin()
  return (
    <>
      <header className="console-header no-print">
        <Link to="/teacher" className="wordmark-link"><Wordmark /></Link>
        <nav className="console-nav" aria-label="Console">
          {isAdmin && <Link to="/teacher/accounts">Teachers</Link>}
          <button
            type="button"
            className="btn btn-small"
            onClick={() => { clearTeacherToken(); navigate('/teacher/login') }}
          >
            Sign out
          </button>
        </nav>
      </header>
      <main className="console">
        <Outlet />
      </main>
    </>
  )
}

function Home() {
  return (
    <>
      <div className="page-head"><h1>Your workspace</h1></div>
      <ul className="link-list">
        <li><Link to="/teacher/lessons">Lessons</Link></li>
        <li><Link to="/teacher/classes">Classes</Link></li>
      </ul>
      <LiveNow />
    </>
  )
}

/** The console's routes, relative to `/teacher`. A new page is one more object here. */
export const teacherRoutes: RouteObject[] = [
  { path: 'login', element: <LoginPage /> },
  {
    element: <RequireAuth scope="teacher"><MeProvider><Outlet /></MeProvider></RequireAuth>,
    children: [
      { path: 'classes/:cid/pins', element: <PinSheet /> },
      { path: 'runs/:rid/present', element: <PresenterPage /> },
      {
        element: <Console />,
        children: [
          { index: true, element: <Home /> },
          { path: 'classes', element: <ClassesPage /> },
          { path: 'classes/:cid', element: <ClassPage /> },
          { path: 'lessons', element: <LessonsPage /> },
          { path: 'lessons/:lid', element: <LessonEditor /> },
          { path: 'lessons/:lid/handout', element: <HandoutReview /> },
          { path: 'runs/:rid', element: <RunPage /> },
          { path: 'accounts', element: <AccountsPage /> },
        ],
      },
    ],
  },
]

/** Mounted lazily at /teacher/*, so students never download any of this. */
export default function Teacher() {
  return useRoutes(teacherRoutes)
}
