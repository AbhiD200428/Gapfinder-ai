import { useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { Button, ErrorNote, Mark } from '../components/ui'
import { useAuth } from '../lib/auth'

const DEMO = { email: 'student@demo.com', password: 'demo123' }

export default function Login() {
  const { user, login } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to="/report" replace />

  const submit = async (e, creds = { email, password }) => {
    e?.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await login(creds.email, creds.password)
      navigate('/report')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.2fr_1fr]">
      <section className="flex flex-col justify-center bg-ink px-8 py-16 text-white sm:px-16">
        <h1 className="max-w-xl text-5xl leading-[1.05] font-extrabold sm:text-6xl">
          Find what you <span className="mark mark-Weak text-ink">don't know</span> yet.
        </h1>
        <p className="mt-6 max-w-lg text-lg text-white/75">
          You can't ask about a gap you don't know you have. GapFinder quizzes you from your own syllabus, notes and past
          papers, then tells you exactly where you're weak and what to revise first.
        </p>
        <ol className="mt-10 grid max-w-lg gap-4 text-white/85 sm:grid-cols-2">
          {[
            ['Upload', 'syllabus, notes and past papers'],
            ['Get tested', 'questions cite the page they came from'],
            ['See your gaps', 'weak, medium and strong, with reasons'],
            ['Follow a plan', 'that updates each time you re-test'],
          ].map(([title, text], i) => (
            <li key={title} className="flex gap-3">
              <span className="font-display text-2xl font-extrabold text-white/40">{i + 1}</span>
              <span><strong className="block text-white">{title}</strong>{text}</span>
            </li>
          ))}
        </ol>
      </section>

      <section className="flex items-center justify-center px-8 py-16">
        <form onSubmit={submit} className="w-full max-w-sm space-y-5">
          <h2 className="text-2xl font-bold">Log in</h2>
          <label className="block">
            <span className="text-sm font-bold">Email</span>
            <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email"
              className="mt-1 w-full rounded-lg border border-rule bg-sheet px-3 py-2.5 outline-none focus:border-pen" />
          </label>
          <label className="block">
            <span className="text-sm font-bold">Password</span>
            <input type="password" required value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password"
              className="mt-1 w-full rounded-lg border border-rule bg-sheet px-3 py-2.5 outline-none focus:border-pen" />
          </label>
          <ErrorNote>{error}</ErrorNote>
          <Button type="submit" busy={busy} className="w-full py-2.5">Log in</Button>

          <div className="rounded-xl border border-rule bg-sheet p-4">
            <p className="text-sm">
              <Mark status="Medium">Judges and testers:</Mark> the demo account has Biology material and two quiz attempts loaded.
            </p>
            <p className="mt-2 text-sm text-graphite">{DEMO.email} / {DEMO.password}</p>
            <Button type="button" variant="secondary" className="mt-3 w-full" disabled={busy} onClick={() => submit(null, DEMO)}>
              Use demo account
            </Button>
          </div>
        </form>
      </section>
    </div>
  )
}
