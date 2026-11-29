import { Link } from 'react-router-dom'
import { ArrowDownRight, ArrowUpRight, MessageCircleQuestion } from 'lucide-react'
import { useOpenChat } from '../components/Layout'
import { Button, Empty, ErrorNote, Loading, Mark, PageHeader, StatusLabel } from '../components/ui'
import { useApi } from '../lib/useApi'

const LEGEND = [
  ['Weak', 'below 50%, or untested but common in exams'],
  ['Medium', '50 to 79%'],
  ['Strong', '80% and above'],
  ['Untested', 'not quizzed yet'],
]

export default function GapReport() {
  const { data, loading, error } = useApi('/report')
  const openChat = useOpenChat()

  if (loading) return <Loading label="Diagnosing" />
  if (error) return <ErrorNote>{error}</ErrorNote>
  if (!data.topics.length)
    return (
      <Empty title="No diagnosis yet" action={<Link to="/materials"><Button>Upload materials</Button></Link>}>
        Upload your syllabus and notes, take a quiz, and this page will show which topics need work and why.
      </Empty>
    )

  const { counts } = data
  const headline =
    data.attempts === 0
      ? 'Take your first quiz to get a diagnosis.'
      : counts.Weak > 0
        ? `${counts.Weak} topic${counts.Weak > 1 ? 's need' : ' needs'} serious work.`
        : counts.Medium > 0
          ? 'No weak topics. A few are only partly there.'
          : 'Everything tested is strong.'

  return (
    <>
      <PageHeader
        title={headline}
        action={data.attempts === 0
          ? <Link to="/quiz"><Button>Take a diagnostic quiz</Button></Link>
          : <div className="flex gap-2"><Link to="/quiz"><Button variant="secondary">Re-test</Button></Link><Link to="/plan"><Button>See revision plan</Button></Link></div>}
      >
        {data.attempts > 0 && `Based on ${data.attempts} quiz attempt${data.attempts > 1 ? 's' : ''}; latest score ${Math.round(data.latest_score)}%. `}
        Topics are sorted by how much fixing them is worth: knowledge gap times how often they come up in exams.
      </PageHeader>

      <dl className="mb-8 flex flex-wrap gap-x-8 gap-y-2 text-sm">
        {LEGEND.map(([status, text]) => (
          <div key={status} className="flex items-baseline gap-2">
            <dt className="whitespace-nowrap"><Mark status={status}><strong>{counts[status]}</strong> {status}</Mark></dt>
            <dd className="text-graphite">{text}</dd>
          </div>
        ))}
      </dl>

      <ol className="divide-y divide-rule border-y border-rule">
        {data.topics.map((t, i) => (
          <li key={t.topic_id} className="grid gap-x-6 gap-y-2 py-6 md:grid-cols-[1fr_9rem]">
            <div>
              <h2 className="text-2xl font-bold leading-snug">
                <Mark status={t.status} sweep delay={i * 90}>{t.name}</Mark>
              </h2>
              <p className="mt-2 max-w-2xl leading-relaxed">{t.reason}</p>
              <p className="mt-2 text-sm text-graphite">
                {t.past_paper_frequency > 0 ? `Asked ${t.past_paper_frequency}× in past papers. ` : 'Not seen in past papers. '}
                {t.confidence === 'low' && 'Based on fewer than 3 questions, so re-test before trusting it. '}
              </p>
              {t.missed_concepts.length > 0 && (
                <p className="mt-2 text-sm"><span className="text-graphite">Missed:</span> {t.missed_concepts.join(', ')}</p>
              )}
              <button onClick={() => openChat({ id: t.topic_id, name: t.name })} className="mt-3 inline-flex items-center gap-1.5 text-sm font-bold text-pen">
                <MessageCircleQuestion className="size-4" aria-hidden /> Explain this topic
              </button>
            </div>
            <div className="flex items-baseline gap-3 md:flex-col md:items-end md:gap-1">
              <span className="font-display text-4xl font-extrabold">{t.accuracy == null ? '–' : `${Math.round(t.accuracy)}%`}</span>
              <StatusLabel status={t.status} />
              {t.trend != null && t.trend !== 0 && (
                <span className={`inline-flex items-center text-sm ${t.trend > 0 ? 'text-strong-ink' : 'text-weak-ink'}`}>
                  {t.trend > 0 ? <ArrowUpRight className="size-4" aria-hidden /> : <ArrowDownRight className="size-4" aria-hidden />}
                  {t.trend > 0 ? '+' : ''}{Math.round(t.trend)} since last time
                </span>
              )}
            </div>
          </li>
        ))}
      </ol>
    </>
  )
}
