import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Button, Citation, ErrorNote, Loading, Mark, PageHeader } from '../components/ui'
import { api } from '../lib/api'
import { useApi } from '../lib/useApi'

const PHASE = { learn: 'Learn', review: 'Review', retest: 'Re-test' }

function fmt(min) {
  const h = Math.floor(min / 60)
  const m = min % 60
  return h ? `${h} h${m ? ` ${m} min` : ''}` : `${m} min`
}

export default function RevisionPlan() {
  const { data, loading, error, setData } = useApi('/plan')
  const [days, setDays] = useState(7)
  const [hours, setHours] = useState(2)
  const [busy, setBusy] = useState(false)
  const [formError, setFormError] = useState(null)

  useEffect(() => {
    const s = data?.settings
    if (s?.exam_date) setDays(Math.max(1, Math.round((new Date(s.exam_date) - new Date(new Date().toDateString())) / 864e5)))
    if (s?.hours_per_day) setHours(s.hours_per_day)
  }, [data])

  if (loading) return <Loading />
  if (error) return <ErrorNote>{error}</ErrorNote>

  const make = async (e) => {
    e.preventDefault()
    setBusy(true)
    setFormError(null)
    try {
      const res = await api('/plan', { method: 'POST', body: { days: Number(days), hours_per_day: Number(hours) } })
      setData((d) => ({ ...d, plan: res.plan }))
    } catch (err) {
      setFormError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const p = data.plan
  return (
    <>
      <PageHeader title="Revision plan">
        Time goes to your weakest, most-examined topics first. Big topics are split into a learn session and a review a day
        or more later. Every quiz you take rebuilds this plan.
      </PageHeader>

      <form onSubmit={make} className="mb-10 flex flex-wrap items-end gap-4 rounded-2xl bg-sheet p-5">
        <label>
          <span className="block text-sm font-bold">Days until the exam</span>
          <input type="number" min={1} max={120} value={days} onChange={(e) => setDays(e.target.value)}
            className="mt-1 w-28 rounded-lg border border-rule px-3 py-2 outline-none focus:border-pen" />
        </label>
        <label>
          <span className="block text-sm font-bold">Hours per day</span>
          <input type="number" min={0.5} max={16} step={0.5} value={hours} onChange={(e) => setHours(e.target.value)}
            className="mt-1 w-28 rounded-lg border border-rule px-3 py-2 outline-none focus:border-pen" />
        </label>
        <Button type="submit" busy={busy}>{p ? 'Rebuild plan' : 'Build my plan'}</Button>
        <div className="w-full"><ErrorNote>{formError}</ErrorNote></div>
      </form>

      {!p ? (
        <p className="text-graphite">Enter your time and build a plan. <Link to="/quiz" className="text-pen underline">Taking a quiz first</Link> makes it far more accurate.</p>
      ) : (
        <PlanView plan={p} />
      )}
    </>
  )
}

function PlanView({ plan: p }) {
  const plan = p.plan
  const diff = p.diff || {}
  const changes = [
    ...(diff.removed || []).map((t) => `${t} dropped (now strong)`),
    ...(diff.added || []).map((t) => `${t} added`),
    ...(diff.changed || []).map((c) => `${c.topic} ${fmt(c.from)} to ${fmt(c.to)}`),
  ]
  return (
    <>
      <div className="mb-6 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-xl font-bold">
          {plan.days} day{plan.days > 1 ? 's' : ''}, {fmt(plan.scheduled_minutes)} of study
        </h2>
        <p className="text-sm text-graphite">
          Version {p.version}, {p.trigger === 'quiz_submitted' ? `updated after quiz attempt ${plan.based_on_attempt}` : 'built manually'}
        </p>
      </div>

      {changes.length > 0 && (
        <div className="mb-8 rounded-xl border border-pen/25 bg-pen/5 px-5 py-4 text-sm">
          <strong>What changed since the last version</strong>
          <ul className="mt-1 list-disc pl-5">{changes.map((c) => <li key={c}>{c}</li>)}</ul>
        </div>
      )}
      {plan.not_scheduled.length > 0 && (
        <p className="mb-6 text-sm text-weak-ink">Not enough time for: {plan.not_scheduled.join(', ')}. Add hours or days to include them.</p>
      )}

      <ol className="space-y-8">
        {plan.schedule.map((day) => (
          <li key={day.day} className="grid gap-3 md:grid-cols-[8rem_1fr]">
            <div>
              <h3 className="text-lg font-bold">Day {day.day}</h3>
              <p className="text-sm text-graphite">{new Date(day.date).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })}</p>
              <p className="text-sm text-graphite">{fmt(day.total_minutes)}</p>
            </div>
            <ul className="space-y-2">
              {day.sessions.map((s, i) => (
                <li key={i} className={`rounded-xl px-4 py-3 ${s.phase === 'retest' ? 'border-2 border-dashed border-pen/40' : 'bg-sheet'}`}>
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className="font-bold">
                      {s.status === 'Retest' ? s.topic : <Mark status={s.status}>{s.topic}</Mark>}
                    </span>
                    <span className="text-sm text-graphite">{PHASE[s.phase]}, {fmt(s.minutes)}</span>
                  </div>
                  <p className="mt-1 text-sm">{s.focus}</p>
                  {s.read_from?.length > 0 && (
                    <p className="mt-2 flex flex-wrap items-center gap-1.5 text-sm text-graphite">
                      Read: {s.read_from.map((r) => {
                        const m = r.match(/^(.*), page (\d+)(?:, §(.*))?$/)
                        return m ? <Citation key={r} filename={m[1]} page={m[2]} section={m[3]} /> : <span key={r}>{r}</span>
                      })}
                    </p>
                  )}
                  {s.phase === 'retest' && <Link to="/quiz" className="mt-2 inline-block text-sm font-bold text-pen">Start the re-test</Link>}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
    </>
  )
}
