import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ChevronRight, Search } from 'lucide-react'
import { Button, Citation, Empty, ErrorNote, Loading, PageHeader } from '../components/ui'
import { api } from '../lib/api'
import { useApi } from '../lib/useApi'

export default function TopicMap() {
  const { data, loading, error, reload } = useApi('/topics')
  const [rebuilding, setRebuilding] = useState(false)

  if (loading && !data) return <Loading />
  if (error) return <ErrorNote>{error}</ErrorNote>
  if (!data.topics.length)
    return (
      <Empty title="No topic map yet" action={<Link to="/materials"><Button>Upload a syllabus</Button></Link>}>
        Upload your syllabus and GapFinder will turn it into a list of topics and subtopics.
      </Empty>
    )

  const maxFreq = Math.max(1, ...data.topics.map((t) => t.past_paper_frequency))
  const rebuild = async () => {
    setRebuilding(true)
    try { await api('/topics/build', { method: 'POST' }); await reload() } finally { setRebuilding(false) }
  }

  return (
    <>
      <PageHeader
        title="Topic map"
        action={<Button variant="secondary" busy={rebuilding} onClick={rebuild}>Rebuild from syllabus</Button>}
      >
        Built from your syllabus. Each past-paper question is matched to its closest topic by meaning, which shows what
        examiners ask about most.
      </PageHeader>

      <ol className="divide-y divide-rule border-y border-rule">
        {data.topics.map((t, i) => (
          <TopicRow key={t.id} topic={t} index={i + 1} maxFreq={maxFreq} />
        ))}
      </ol>

      {data.unmapped_questions.length > 0 && (
        <section className="mt-8">
          <h2 className="text-lg font-bold">Past-paper questions that didn't match a topic</h2>
          <ul className="mt-2 space-y-1 text-sm text-graphite">
            {data.unmapped_questions.map((q) => <li key={q.id}>{q.text}</li>)}
          </ul>
        </section>
      )}

      <RetrievalInspector />
    </>
  )
}

function TopicRow({ topic, index, maxFreq }) {
  const [open, setOpen] = useState(false)
  return (
    <li className="py-5">
      <div className="grid gap-3 sm:grid-cols-[2rem_1fr_12rem] sm:items-start">
        <span className="font-display text-2xl font-extrabold text-rule">{index}</span>
        <div>
          <h2 className="text-lg font-bold">{topic.name}</h2>
          <ul className="mt-1 text-sm text-graphite">
            {topic.subtopics.map((s) => <li key={s}>{s}</li>)}
          </ul>
        </div>
        <div className="text-sm">
          <div className="flex items-center justify-between">
            <span className="text-graphite">In past papers</span>
            <strong>{topic.past_paper_frequency}×</strong>
          </div>
          <div className="mt-1.5 h-2 rounded-full bg-paper" aria-hidden>
            <div className="h-2 rounded-full bg-ink" style={{ width: `${(topic.past_paper_frequency / maxFreq) * 100}%` }} />
          </div>
          {topic.past_questions.length > 0 && (
            <button onClick={() => setOpen((v) => !v)} className="mt-2 inline-flex items-center gap-1 text-pen" aria-expanded={open}>
              <ChevronRight className={`size-4 transition-transform ${open ? 'rotate-90' : ''}`} aria-hidden />
              {open ? 'Hide' : 'Show'} questions
            </button>
          )}
        </div>
      </div>
      {open && (
        <ul className="mt-3 space-y-2 sm:ml-8">
          {topic.past_questions.map((q) => (
            <li key={q.id} className="rounded-lg bg-sheet px-4 py-2.5 text-sm">
              {q.text} <span className="text-graphite">({q.source})</span>
            </li>
          ))}
        </ul>
      )}
    </li>
  )
}

/** Shows exactly what retrieval returns for a query: the only text the AI is allowed to use. */
function RetrievalInspector() {
  const [query, setQuery] = useState('')
  const [res, setRes] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  const run = async (e) => {
    e.preventDefault()
    if (!query.trim()) return
    setBusy(true)
    setError(null)
    try { setRes(await api('/rag/inspect', { method: 'POST', body: { query, k: 5 } })) }
    catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }

  return (
    <section className="mt-12 rounded-2xl bg-sheet p-6">
      <h2 className="text-xl font-bold">See what the AI reads</h2>
      <p className="mt-1 max-w-2xl text-sm text-graphite">
        Before any question or answer is written, your notes are searched. Only passages above the relevance threshold are
        passed to the AI, so it can't use anything else.
      </p>
      <form onSubmit={run} className="mt-4 flex gap-2">
        <label htmlFor="inspect" className="sr-only">Search your material</label>
        <input id="inspect" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="e.g. role of rubisco"
          className="flex-1 rounded-lg border border-rule px-3 py-2 outline-none focus:border-pen" />
        <Button type="submit" busy={busy}><Search className="size-4" aria-hidden /> Search</Button>
      </form>
      <ErrorNote>{error}</ErrorNote>
      {res && (
        <ol className="mt-5 space-y-3">
          {res.results.map((r, i) => (
            <li key={r.id} className={`rounded-lg border px-4 py-3 ${r.passes_threshold ? 'border-rule' : 'border-dashed border-rule opacity-55'}`}>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <strong>S{i + 1}</strong>
                <Citation filename={r.filename} page={r.page} section={r.section} />
                <span className="text-graphite">similarity {r.score.toFixed(2)}</span>
                {!r.passes_threshold && <span className="text-graphite">below threshold ({res.threshold}), not sent to the AI</span>}
              </div>
              <p className="mt-1.5 text-sm leading-relaxed">{r.text}</p>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
