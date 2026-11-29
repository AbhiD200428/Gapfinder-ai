import { useEffect, useRef, useState } from 'react'
import { Send, X } from 'lucide-react'
import { api } from '../lib/api'
import { Citation } from './ui'

/** "Explain this topic" drawer. Every answer comes from the student's own files, with sources. */
export default function TopicChat({ open, topic, onClose }) {
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const inputRef = useRef(null)
  const endRef = useRef(null)

  useEffect(() => {
    if (open) {
      setMessages([])
      setInput(topic ? `Explain ${topic.name} simply.` : '')
      setTimeout(() => inputRef.current?.focus(), 50)
    }
  }, [open, topic])

  // Braces matter: an effect must return nothing or a cleanup function. Newer browsers
  // return a Promise from scrollIntoView, which React would try to call on unmount.
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose()
    if (open) window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  const send = async (e) => {
    e.preventDefault()
    const question = input.trim()
    if (!question || busy) return
    const history = messages.map((m) => ({ role: m.role, content: m.content }))
    setMessages((m) => [...m, { role: 'user', content: question }])
    setInput('')
    setBusy(true)
    try {
      const res = await api('/chat', { method: 'POST', body: { question, topic_id: topic?.id ?? null, history } })
      setMessages((m) => [...m, { role: 'assistant', content: res.answer, sources: res.sources, covered: res.covered }])
    } catch (err) {
      setMessages((m) => [...m, { role: 'assistant', content: err.message, sources: [], covered: false }])
    } finally {
      setBusy(false)
    }
  }

  if (!open) return null
  return (
    <div className="fixed inset-0 z-40 flex justify-end" role="dialog" aria-modal="true" aria-label="Ask your notes">
      <button className="absolute inset-0 bg-ink/30" onClick={onClose} aria-label="Close chat" />
      <section className="relative flex h-full w-full max-w-md flex-col bg-sheet shadow-2xl">
        <header className="flex items-start justify-between border-b border-rule px-5 py-4">
          <div>
            <h2 className="text-lg font-bold">{topic ? topic.name : 'Ask your notes'}</h2>
            <p className="text-sm text-graphite">Answers come only from files you uploaded.</p>
          </div>
          <button onClick={onClose} className="rounded p-1 text-graphite hover:text-ink" aria-label="Close">
            <X />
          </button>
        </header>

        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-5">
          {messages.length === 0 && (
            <p className="text-sm text-graphite">
              Ask about anything in your material. If your notes don't cover it, you'll be told so instead of getting a guess.
            </p>
          )}
          {messages.map((m, i) =>
            m.role === 'user' ? (
              <p key={i} className="ml-8 rounded-xl rounded-br-sm bg-ink px-4 py-2.5 text-white">{m.content}</p>
            ) : (
              <div key={i} className={`mr-4 ${m.covered === false ? 'text-graphite' : ''}`}>
                <p className="whitespace-pre-line leading-relaxed">{m.content}</p>
                {m.sources?.length > 0 && (
                  <ul className="mt-3 space-y-1.5">
                    {m.sources.map((s) => (
                      <li key={s.index} className="text-xs">
                        <span className="mr-1.5 font-bold text-pen">[S{s.index}]</span>
                        <Citation filename={s.filename} page={s.page} section={s.section} />
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ),
          )}
          {busy && <p className="text-sm text-graphite">Searching your notes…</p>}
          <div ref={endRef} />
        </div>

        <form onSubmit={send} className="flex gap-2 border-t border-rule p-4">
          <label htmlFor="chat-input" className="sr-only">Your question</label>
          <input
            id="chat-input"
            ref={inputRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="e.g. Why does the Calvin cycle need ATP?"
            className="flex-1 rounded-lg border border-rule px-3 py-2 outline-none focus:border-pen"
          />
          <button type="submit" disabled={busy || !input.trim()} className="rounded-lg bg-pen px-3 text-white disabled:opacity-50" aria-label="Send">
            <Send className="size-4" />
          </button>
        </form>
      </section>
    </div>
  )
}
