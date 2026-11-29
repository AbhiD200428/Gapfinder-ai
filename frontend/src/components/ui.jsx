import { Loader2 } from 'lucide-react'

export function Button({ variant = 'primary', busy, children, className = '', ...props }) {
  const styles = {
    primary: 'bg-pen text-white hover:bg-pen-dark',
    secondary: 'bg-sheet text-ink border border-rule hover:border-graphite',
    ghost: 'text-pen hover:bg-pen/5',
    danger: 'text-weak-ink hover:bg-weak/20',
  }
  return (
    <button
      className={`inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-bold transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${styles[variant]} ${className}`}
      disabled={busy || props.disabled}
      {...props}
    >
      {busy && <Loader2 className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  )
}

export function PageHeader({ title, children, action }) {
  return (
    <header className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-2xl">
        <h1 className="text-3xl font-extrabold sm:text-4xl">{title}</h1>
        {children && <p className="mt-2 text-graphite">{children}</p>}
      </div>
      {action}
    </header>
  )
}

export function Mark({ status, children, sweep = false, delay = 0 }) {
  return (
    <span className={`mark mark-${status} ${sweep ? 'mark-sweep' : ''}`} style={sweep ? { animationDelay: `${delay}ms` } : undefined}>
      {children}
    </span>
  )
}

const statusText = { Weak: 'text-weak-ink', Medium: 'text-medium-ink', Strong: 'text-strong-ink', Untested: 'text-graphite' }
export function StatusLabel({ status }) {
  return <span className={`text-sm font-bold ${statusText[status] ?? 'text-graphite'}`}>{status}</span>
}

export function Loading({ label = 'Loading' }) {
  return (
    <div className="flex items-center gap-2 py-16 text-graphite" role="status">
      <Loader2 className="size-5 animate-spin" aria-hidden /> {label}…
    </div>
  )
}

export function ErrorNote({ children }) {
  if (!children) return null
  return <p className="rounded-lg border border-weak bg-weak/15 px-4 py-3 text-sm text-weak-ink" role="alert">{children}</p>
}

export function Empty({ title, children, action }) {
  return (
    <div className="rounded-xl border border-dashed border-rule bg-sheet px-6 py-12 text-center">
      <h2 className="text-xl font-bold">{title}</h2>
      <p className="mx-auto mt-2 max-w-md text-graphite">{children}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

export function Citation({ filename, page, section }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-md bg-pen/8 px-2 py-0.5 text-xs text-pen-dark">
      {filename}, p. {page}
      {section ? <span className="text-graphite">§{section}</span> : null}
    </span>
  )
}
