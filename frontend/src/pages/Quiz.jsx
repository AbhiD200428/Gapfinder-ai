import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Check, X } from 'lucide-react'
import { Button, Citation, Empty, ErrorNote, Loading, Mark, PageHeader, StatusLabel } from '../components/ui'
import { api } from '../lib/api'
import { useApi } from '../lib/useApi'

export default function Quiz() {
  const { quizId } = useParams()
  return quizId ? <TakeQuiz key={quizId} quizId={quizId} /> : <StartQuiz />
}

// ---------------------------------------------------------------- start

function StartQuiz() {
  const navigate = useNavigate()
  const { data: quizzes, loading } = useApi('/quizzes')
  const { data: topics } = useApi('/topics')
  const [focus, setFocus] = useState('all')
  const [perTopic, setPerTopic] = useState(2)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  const start = async () => {
    setBusy(true)
    setError(null)
    try {
      const res = await api('/quizzes', { method: 'POST', body: { focus, per_topic: perTopic } })
      sessionStorage.setItem(`quiz-warnings-${res.quiz.id}`, JSON.stringify(res.warnings))
      navigate(`/quiz/${res.quiz.id}`)
    } catch (e) {
      setError(e.message)
      setBusy(false)
    }
  }

  if (loading && !quizzes) return <Loading />
  if (topics && !topics.topics.length)
    return (
      <Empty title="Nothing to quiz you on yet" action={<Link to="/materials"><Button>Upload materials</Button></Link>}>
        Upload a syllabus and your study material first. Questions are written only from your own files.
      </Empty>
    )

  return (
    <>
      <PageHeader title="Diagnostic quiz">
        Questions are generated from your study material for each syllabus topic, and each one shows the page it came from.
        The point isn't the score, it's finding the gaps.
      </PageHeader>

      <section className="rounded-2xl bg-sheet p-6">
        <fieldset>
          <legend className="font-bold">What to test</legend>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {[
              ['all', 'Every topic', 'Best for a first diagnosis.'],
              ['weak', 'Weak and untested topics', 'Re-test what the last diagnosis flagged.'],
            ].map(([value, label, help]) => (
              <label key={value} className={`cursor-pointer rounded-xl border-2 px-4 py-3 ${focus === value ? 'border-pen' : 'border-rule'}`}>
                <input type="radio" name="focus" value={value} checked={focus === value} onChange={() => setFocus(value)} className="sr-only" />
                <strong className="block">{label}</strong>
                <span className="text-sm text-graphite">{help}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <label className="mt-5 flex items-center gap-3">
          <span className="font-bold">Questions per topic</span>
          <select value={perTopic} onChange={(e) => setPerTopic(Number(e.target.value))} className="rounded-lg border border-rule bg-sheet px-3 py-1.5">
            {[1, 2, 3, 4, 5].map((n) => <option key={n}>{n}</option>)}
          </select>
          <span className="text-sm text-graphite">More questions give a more reliable diagnosis.</span>
        </label>
        <div className="mt-6 flex items-center gap-4">
          <Button onClick={start} busy={busy}>{busy ? 'Writing questions from your notes…' : 'Start quiz'}</Button>
        </div>
        <div className="mt-4"><ErrorNote>{error}</ErrorNote></div>
      </section>

      {quizzes?.length > 0 && (
        <section className="mt-10">
          <h2 className="text-xl font-bold">Previous quizzes</h2>
          <ul className="mt-3 divide-y divide-rule border-y border-rule">
            {quizzes.map((q) => (
              <li key={q.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div>
                  <strong>{q.title}</strong>
                  <p className="text-sm text-graphite">
                    {new Date(q.created_at).toLocaleDateString()}, {q.num_questions} questions
                    {q.attempts.length > 0 && `, scores: ${q.attempts.map((a) => `${Math.round(a.score_pct)}%`).join(', ')}`}
                  </p>
                </div>
                <Link to={`/quiz/${q.id}`}><Button variant="secondary">{q.attempts.length ? 'Retake' : 'Continue'}</Button></Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  )
}

// ---------------------------------------------------------------- take + results

function TakeQuiz({ quizId }) {
  const { data: quiz, loading, error } = useApi(`/quizzes/${quizId}`)
  const [answers, setAnswers] = useState({})
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [submitError, setSubmitError] = useState(null)
  const warnings = JSON.parse(sessionStorage.getItem(`quiz-warnings-${quizId}`) || '[]')

  useEffect(() => {
    window.scrollTo(0, 0)
  }, [result])

  if (loading) return <Loading label="Loading quiz" />
  if (error) return <ErrorNote>{error}</ErrorNote>

  const answered = quiz.questions.filter((q) => (answers[q.id] ?? '').trim()).length
  const submit = async () => {
    if (answered < quiz.questions.length && !window.confirm('Some questions are unanswered and will count as wrong. Submit anyway?')) return
    setBusy(true)
    setSubmitError(null)
    try {
      const body = { answers: quiz.questions.map((q) => ({ question_id: q.id, response: answers[q.id] ?? '' })) }
      setResult(await api(`/quizzes/${quizId}/submit`, { method: 'POST', body }))
    } catch (e) {
      setSubmitError(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (result) return <Results quiz={quiz} result={result} onRetake={() => { setResult(null); setAnswers({}) }} />

  return (
    <>
      <PageHeader title={quiz.title}>
        {quiz.generated_by === 'offline'
          ? 'Offline mode: fill-in-the-blank questions taken from sentences in your notes.'
          : 'Written by AI from passages in your notes. The source passage is revealed after you submit.'}
      </PageHeader>
      {warnings.length > 0 && <div className="mb-6 space-y-1 text-sm text-medium-ink">{warnings.map((w) => <p key={w}>{w}</p>)}</div>}

      <ol className="space-y-6">
        {quiz.questions.map((q, i) => (
          <li key={q.id} className="rounded-2xl bg-sheet p-6">
            <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-graphite">
              <span>Question {i + 1} of {quiz.questions.length}, {q.topic}</span>
              <Citation filename={q.citation.filename} page={q.citation.page} section={q.citation.section} />
            </div>
            <p className="mt-3 text-lg leading-relaxed">{q.question}</p>
            {q.qtype === 'mcq' ? (
              <fieldset className="mt-4 grid gap-2 sm:grid-cols-2">
                <legend className="sr-only">Options</legend>
                {q.options.map((opt) => (
                  <label key={opt} className={`cursor-pointer rounded-lg border-2 px-4 py-2.5 ${answers[q.id] === opt ? 'border-pen bg-pen/5' : 'border-rule hover:border-graphite'}`}>
                    <input type="radio" name={`q${q.id}`} value={opt} checked={answers[q.id] === opt}
                      onChange={() => setAnswers((a) => ({ ...a, [q.id]: opt }))} className="sr-only" />
                    {opt}
                  </label>
                ))}
              </fieldset>
            ) : (
              <label className="mt-4 block">
                <span className="sr-only">Your answer</span>
                <textarea rows={3} value={answers[q.id] ?? ''} onChange={(e) => setAnswers((a) => ({ ...a, [q.id]: e.target.value }))}
                  placeholder="Answer in a sentence or two" className="w-full rounded-lg border border-rule px-3 py-2 outline-none focus:border-pen" />
              </label>
            )}
          </li>
        ))}
      </ol>

      <div className="sticky bottom-0 mt-8 flex items-center justify-between gap-4 border-t border-rule bg-paper/95 py-4 backdrop-blur">
        <span className="text-graphite">{answered} of {quiz.questions.length} answered</span>
        <Button onClick={submit} busy={busy}>{busy ? 'Marking…' : 'Submit answers'}</Button>
      </div>
      <ErrorNote>{submitError}</ErrorNote>
    </>
  )
}

function Results({ quiz, result, onRetake }) {
  const { attempt, plan_updated } = result
  const byId = Object.fromEntries(quiz.questions.map((q) => [q.id, q]))
  return (
    <>
      <PageHeader
        title={`You scored ${Math.round(attempt.score_pct)}%`}
        action={<div className="flex gap-2"><Button variant="secondary" onClick={onRetake}>Retake</Button><Link to="/report"><Button>Open gap report</Button></Link></div>}
      >
        Attempt {attempt.attempt_number}. {plan_updated ? 'Your revision plan has been updated to match.' : <>Set your study time on the <Link className="text-pen underline" to="/plan">revision plan</Link> page to get a schedule.</>}
      </PageHeader>

      <section className="mb-10">
        <h2 className="text-xl font-bold">By topic</h2>
        <ul className="mt-3 divide-y divide-rule border-y border-rule">
          {attempt.topic_results.map((r) => (
            <li key={r.topic_id} className="grid gap-1 py-3 sm:grid-cols-[1fr_6rem_5rem]">
              <div><Mark status={r.status}>{r.topic}</Mark><p className="mt-1 text-sm text-graphite">{r.reason}</p></div>
              <StatusLabel status={r.status} />
              <span className="font-bold sm:text-right">{Math.round(r.accuracy)}%</span>
            </li>
          ))}
        </ul>
      </section>

      <h2 className="text-xl font-bold">Answers explained</h2>
      <ol className="mt-3 space-y-4">
        {attempt.answers.map((a, i) => (
          <li key={a.question_id} className="rounded-2xl bg-sheet p-5">
            <div className="flex items-start gap-3">
              <span className={`mt-0.5 rounded-full p-1 ${a.is_correct ? 'bg-strong text-strong-ink' : 'bg-weak text-weak-ink'}`}>
                {a.is_correct ? <Check className="size-4" aria-label="Correct" /> : <X className="size-4" aria-label="Incorrect" />}
              </span>
              <div className="flex-1">
                <p className="text-sm text-graphite">Question {i + 1}, {a.topic}</p>
                <p className="mt-1">{a.question}</p>
                <p className="mt-2 text-sm"><span className="text-graphite">Your answer:</span> {a.response || <em>blank</em>}</p>
                {!a.is_correct && <p className="text-sm"><span className="text-graphite">Correct answer:</span> <strong>{a.correct_answer}</strong></p>}
                <p className="mt-2 text-sm leading-relaxed">{a.feedback}</p>
                {byId[a.question_id] && (
                  <details className="mt-3 text-sm">
                    <summary className="cursor-pointer text-pen">Show the source passage</summary>
                    <blockquote className="mt-2 border-l-4 border-rule pl-3 text-graphite">{byId[a.question_id].citation.excerpt}</blockquote>
                  </details>
                )}
              </div>
            </div>
          </li>
        ))}
      </ol>
    </>
  )
}
