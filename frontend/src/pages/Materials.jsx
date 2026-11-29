import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { FileText, Trash2, Upload } from 'lucide-react'
import { Button, ErrorNote, Loading, PageHeader } from '../components/ui'
import { api } from '../lib/api'
import { useApi } from '../lib/useApi'

const GROUPS = [
  { type: 'syllabus', title: 'Syllabus', help: 'The list of topics you will be examined on. Becomes your topic map.' },
  { type: 'material', title: 'Study material', help: 'Textbook chapters and notes. Every quiz question and explanation is drawn from these.' },
  { type: 'past_paper', title: 'Past papers', help: 'Used to work out which topics come up most often in exams.' },
]

export default function Materials() {
  const { data: docs, loading, error, reload } = useApi('/documents')
  const [notice, setNotice] = useState(null)

  if (loading && !docs) return <Loading />
  const counts = Object.fromEntries(GROUPS.map((g) => [g.type, docs?.filter((d) => d.doc_type === g.type).length ?? 0]))
  const ready = counts.syllabus > 0 && counts.material > 0

  return (
    <>
      <PageHeader
        title="Materials"
        action={ready && <Link to="/quiz"><Button>Take a diagnostic quiz</Button></Link>}
      >
        Upload PDFs or text files. They're split into passages, indexed for search, and tagged with file and page so every
        answer can point back to its source.
      </PageHeader>
      <ErrorNote>{error}</ErrorNote>
      {notice && <p className="mb-6 rounded-lg border border-strong bg-strong/20 px-4 py-3 text-sm text-strong-ink" role="status">{notice}</p>}

      <div className="divide-y divide-rule border-y border-rule">
        {GROUPS.map((g) => (
          <UploadGroup
            key={g.type}
            group={g}
            docs={docs?.filter((d) => d.doc_type === g.type) ?? []}
            onChange={(msg) => {
              setNotice(msg)
              reload()
            }}
          />
        ))}
      </div>
    </>
  )
}

function UploadGroup({ group, docs, onChange }) {
  const input = useRef(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  const upload = async (files) => {
    setBusy(true)
    setError(null)
    try {
      let msg = ''
      for (const file of files) {
        const form = new FormData()
        form.append('file', file)
        form.append('doc_type', group.type)
        const res = await api('/documents', { method: 'POST', form })
        msg = `Added ${res.document.filename}: ${res.document.num_pages} page(s), ${res.document.num_chunks} passages indexed.`
        if (res.topic_map?.topics) msg += ` Topic map rebuilt with ${res.topic_map.topics} topics.`
        if (res.topic_map?.past_questions) msg += ` ${res.topic_map.mapped} of ${res.topic_map.past_questions} past-paper questions matched to topics.`
      }
      onChange(msg)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
      if (input.current) input.current.value = ''
    }
  }

  const remove = async (doc) => {
    if (!window.confirm(`Remove ${doc.filename}? Its passages will no longer be used.`)) return
    await api(`/documents/${doc.id}`, { method: 'DELETE' })
    onChange(`Removed ${doc.filename}.`)
  }

  return (
    <section className="grid gap-4 py-7 md:grid-cols-[16rem_1fr]">
      <div>
        <h2 className="text-xl font-bold">{group.title}</h2>
        <p className="mt-1 text-sm text-graphite">{group.help}</p>
      </div>
      <div className="space-y-3">
        {docs.map((d) => (
          <div key={d.id} className="flex items-center gap-3 rounded-lg bg-sheet px-4 py-3">
            <FileText className="size-4 shrink-0 text-graphite" aria-hidden />
            <span className="flex-1 truncate font-bold">{d.filename}</span>
            <span className="text-sm text-graphite">{d.num_pages} p. / {d.num_chunks} passages</span>
            <button onClick={() => remove(d)} className="rounded p-1 text-graphite hover:text-weak-ink" aria-label={`Remove ${d.filename}`}>
              <Trash2 className="size-4" />
            </button>
          </div>
        ))}
        <input ref={input} type="file" accept=".pdf,.txt,.md" multiple hidden onChange={(e) => e.target.files.length && upload([...e.target.files])} />
        <Button variant="secondary" busy={busy} onClick={() => input.current.click()}>
          <Upload className="size-4" aria-hidden /> {busy ? 'Reading and indexing…' : `Upload ${group.title.toLowerCase()}`}
        </Button>
        <ErrorNote>{error}</ErrorNote>
      </div>
    </section>
  )
}
