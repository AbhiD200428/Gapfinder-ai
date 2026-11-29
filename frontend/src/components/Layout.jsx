import { createContext, useContext, useEffect, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { BookOpen, CalendarDays, ClipboardCheck, FolderUp, LineChart, ListTree, LogOut, Menu, MessageCircleQuestion, X } from 'lucide-react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import TopicChat from './TopicChat'

const ChatContext = createContext(() => {})
export const useOpenChat = () => useContext(ChatContext)

// Order follows the study loop: upload -> map -> test -> diagnose -> plan -> track.
const NAV = [
  { to: '/materials', label: 'Materials', icon: FolderUp },
  { to: '/topics', label: 'Topic map', icon: ListTree },
  { to: '/quiz', label: 'Quiz', icon: ClipboardCheck },
  { to: '/report', label: 'Gap report', icon: BookOpen },
  { to: '/plan', label: 'Revision plan', icon: CalendarDays },
  { to: '/progress', label: 'Progress', icon: LineChart },
]

export default function Layout() {
  const { user, logout } = useAuth()
  const [chat, setChat] = useState({ open: false, topic: null })
  const [navOpen, setNavOpen] = useState(false)
  const [mode, setMode] = useState(null)

  useEffect(() => {
    api('/system/status').then((s) => setMode(s.llm)).catch(() => {})
  }, [])

  const openChat = (topic = null) => setChat({ open: true, topic })

  return (
    <ChatContext.Provider value={openChat}>
      <div className="min-h-screen lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
        {/* Mobile top bar */}
        <div className="flex items-center justify-between border-b border-rule bg-sheet px-4 py-3 lg:hidden">
          <Brand />
          <button onClick={() => setNavOpen((v) => !v)} aria-label="Toggle menu" className="p-2">
            {navOpen ? <X /> : <Menu />}
          </button>
        </div>

        <aside className={`${navOpen ? 'block' : 'hidden'} border-r border-rule bg-sheet lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col`}>
          <div className="hidden px-5 pt-6 pb-8 lg:block"><Brand /></div>
          <nav className="flex flex-col gap-0.5 px-3" aria-label="Main">
            {NAV.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                onClick={() => setNavOpen(false)}
                className={({ isActive }) =>
                  `flex items-center gap-3 rounded-lg px-3 py-2 text-[0.95rem] ${isActive ? 'bg-ink text-white' : 'text-graphite hover:bg-paper hover:text-ink'}`
                }
              >
                <Icon className="size-4" aria-hidden /> {label}
              </NavLink>
            ))}
          </nav>
          <div className="px-3 pt-4">
            <button
              onClick={() => openChat()}
              className="flex w-full items-center gap-3 rounded-lg border border-pen/30 px-3 py-2 text-[0.95rem] font-bold text-pen hover:bg-pen/5"
            >
              <MessageCircleQuestion className="size-4" aria-hidden /> Ask your notes
            </button>
          </div>
          <div className="mt-auto space-y-3 border-t border-rule px-5 py-4 text-sm">
            {mode && (
              <p className="text-graphite" title="Where questions, grading and explanations come from">
                AI: <span className="font-bold text-ink">{mode === 'offline' ? 'Offline mode' : mode.replace('gemini:', 'Gemini ')}</span>
              </p>
            )}
            <div className="flex items-center justify-between">
              <span className="truncate text-graphite">{user?.email}</span>
              <button onClick={logout} className="rounded p-1 text-graphite hover:text-ink" aria-label="Log out" title="Log out">
                <LogOut className="size-4" />
              </button>
            </div>
          </div>
        </aside>

        <main className="min-w-0 px-5 py-8 sm:px-10 lg:py-12">
          <div className="mx-auto max-w-5xl"><Outlet /></div>
        </main>
      </div>
      <TopicChat open={chat.open} topic={chat.topic} onClose={() => setChat((c) => ({ ...c, open: false }))} />
    </ChatContext.Provider>
  )
}

function Brand() {
  return (
    <span className="font-display text-xl font-extrabold">
      Gap<span className="mark mark-Weak" style={{ margin: 0, marginLeft: '0.05em' }}>Finder</span>
    </span>
  )
}
