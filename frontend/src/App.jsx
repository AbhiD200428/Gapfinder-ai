import { Navigate, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import { Loading } from './components/ui'
import { useAuth } from './lib/auth'
import GapReport from './pages/GapReport'
import Login from './pages/Login'
import Materials from './pages/Materials'
import Progress from './pages/Progress'
import Quiz from './pages/Quiz'
import RevisionPlan from './pages/RevisionPlan'
import TopicMap from './pages/TopicMap'

function RequireAuth({ children }) {
  const { user, loading } = useAuth()
  if (loading) return <div className="px-10"><Loading /></div>
  return user ? children : <Navigate to="/login" replace />
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<RequireAuth><Layout /></RequireAuth>}>
        <Route index element={<Navigate to="/report" replace />} />
        <Route path="/materials" element={<Materials />} />
        <Route path="/topics" element={<TopicMap />} />
        <Route path="/quiz" element={<Quiz />} />
        <Route path="/quiz/:quizId" element={<Quiz />} />
        <Route path="/report" element={<GapReport />} />
        <Route path="/plan" element={<RevisionPlan />} />
        <Route path="/progress" element={<Progress />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
