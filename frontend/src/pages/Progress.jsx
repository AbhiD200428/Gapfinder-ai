import { useState } from 'react'
import { Link } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Button, Empty, ErrorNote, Loading, PageHeader } from '../components/ui'
import { useApi } from '../lib/useApi'

// Distinct, colour-blind-friendly line colours (Okabe–Ito based); overall score is ink.
const LINE_COLORS = ['#0072B2', '#D55E00', '#009E73', '#CC79A7', '#E69F00', '#56B4E9', '#8E6C8A', '#4D7F2E']

export default function Progress() {
  const { data, loading, error } = useApi('/dashboard')
  const [focused, setFocused] = useState(null)

  if (loading) return <Loading />
  if (error) return <ErrorNote>{error}</ErrorNote>
  if (!data.attempts.length)
    return (
      <Empty title="No attempts yet" action={<Link to="/quiz"><Button>Take a quiz</Button></Link>}>
        Your scores across attempts will be charted here, overall and per topic.
      </Empty>
    )

  const s = data.summary
  const rows = data.chart_rows.map((r) => ({ ...r, label: `Attempt ${r.attempt}` }))

  return (
    <>
      <PageHeader title={s.improvement != null ? `${s.improvement >= 0 ? 'Up' : 'Down'} ${Math.abs(Math.round(s.improvement))} points since your first quiz` : 'Your first result is in'}>
        {s.attempts} attempt{s.attempts > 1 ? 's' : ''}. First {Math.round(s.first_score)}%, latest {Math.round(s.latest_score)}%, best {Math.round(s.best_score)}%.
      </PageHeader>

      <section className="rounded-2xl bg-sheet p-5">
        <h2 className="mb-4 font-bold">Score by attempt</h2>
        <div className="h-80">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: -12 }}>
              <CartesianGrid stroke="#dde1e8" vertical={false} />
              <XAxis dataKey="label" tick={{ fill: '#5b6475', fontSize: 13 }} tickLine={false} axisLine={{ stroke: '#dde1e8' }} />
              <YAxis domain={[0, 100]} unit="%" tick={{ fill: '#5b6475', fontSize: 13 }} tickLine={false} axisLine={false} />
              <Tooltip formatter={(v) => `${Math.round(v)}%`} />
              {data.topic_series.map((t, i) => (
                <Line key={t.name} dataKey={t.name} stroke={LINE_COLORS[i % LINE_COLORS.length]} strokeWidth={focused === t.name ? 3 : 1.5}
                  strokeOpacity={focused && focused !== t.name ? 0.15 : 0.9} dot={{ r: 3 }} connectNulls isAnimationActive={false} />
              ))}
              <Line dataKey="overall" name="Overall" stroke="#1b2333" strokeWidth={focused ? 2 : 3.5}
                strokeOpacity={focused && focused !== 'overall' ? 0.25 : 1} dot={{ r: 4 }} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
        <ul className="mt-4 flex flex-wrap gap-2 text-sm" aria-label="Highlight a line">
          {[{ name: 'overall', label: 'Overall', color: '#1b2333' }, ...data.topic_series.map((t, i) => ({ name: t.name, label: t.name, color: LINE_COLORS[i % LINE_COLORS.length] }))].map((l) => (
            <li key={l.name}>
              <button onClick={() => setFocused((f) => (f === l.name ? null : l.name))} aria-pressed={focused === l.name}
                className={`flex items-center gap-2 rounded-full border px-3 py-1 ${focused === l.name ? 'border-ink' : 'border-rule'}`}>
                <span className="size-2.5 rounded-full" style={{ background: l.color }} aria-hidden /> {l.label}
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="mt-10">
        <h2 className="text-xl font-bold">Topic by topic</h2>
        <table className="mt-3 w-full text-left text-sm">
          <thead className="border-b border-rule text-graphite">
            <tr>
              <th className="py-2 font-normal">Topic</th>
              {data.attempts.map((a) => <th key={a.attempt_number} className="py-2 text-right font-normal">Attempt {a.attempt_number}</th>)}
            </tr>
          </thead>
          <tbody className="divide-y divide-rule">
            {data.topic_series.map((t) => (
              <tr key={t.name}>
                <td className="py-2.5 font-bold">{t.name}</td>
                {data.attempts.map((a) => {
                  const pt = t.points.find((p) => p.attempt_number === a.attempt_number)
                  return <td key={a.attempt_number} className="py-2.5 text-right tabular-nums">{pt ? `${Math.round(pt.accuracy)}%` : '–'}</td>
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  )
}
