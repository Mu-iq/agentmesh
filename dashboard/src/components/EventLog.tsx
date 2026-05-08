import { useRef, useEffect, useState } from 'react'
import type { MeshEvent } from '../hooks/useMeshSocket'

interface Props {
  events: MeshEvent[]
}

const EVENT_META: Record<string, { label: string; color: string; bar: string }> = {
  mesh_snapshot:          { label: 'snapshot',   color: 'text-white/50',    bar: 'bg-white/20' },
  agent_spawned:          { label: 'spawned',    color: 'text-green-400',   bar: 'bg-green-500' },
  agent_evicted:          { label: 'evicted',    color: 'text-red-400',     bar: 'bg-red-500' },
  health_update:          { label: 'health',     color: 'text-blue-400/60', bar: 'bg-blue-500/40' },
  task_submitted:         { label: 'submitted',  color: 'text-yellow-400',  bar: 'bg-yellow-500' },
  task_dispatched:        { label: 'dispatched', color: 'text-cyan-400',    bar: 'bg-cyan-500' },
  task_completed:         { label: 'completed',  color: 'text-green-300',   bar: 'bg-green-400' },
  task_failed:            { label: 'failed',     color: 'text-red-400',     bar: 'bg-red-500' },
  task_rerouted:          { label: 'rerouted',   color: 'text-orange-400',  bar: 'bg-orange-500' },
  task_delegated:         { label: 'delegated',  color: 'text-teal-400',    bar: 'bg-teal-500' },
  control_plane_decision: { label: 'decision',   color: 'text-purple-400',  bar: 'bg-purple-500' },
}

function getMeta(type: string) {
  return EVENT_META[type] ?? { label: type, color: 'text-white/40', bar: 'bg-white/20' }
}

function formatData(type: string, data: unknown): string {
  if (!data) return ''
  const d = data as Record<string, unknown>
  switch (type) {
    case 'health_update':
      return `${d.agent_id}  health=${(d.health_score as number).toFixed(3)}  ${d.status}`
    case 'agent_spawned':
      return `${d.agent_id}  [${(d.capabilities as string[]).join(', ')}]`
    case 'agent_evicted':
      return `${d.agent_id}  health was ${(d.health_score as number)?.toFixed(2)}`
    case 'control_plane_decision': {
      const dec = d.decisions as Record<string, unknown>
      const evict = (dec?.evict as string[] ?? []).length
      const spawn = (dec?.spawn as unknown[] ?? []).length
      const parts = []
      if (evict) parts.push(`evict ${evict}`)
      if (spawn) parts.push(`spawn ${spawn}`)
      return `tick=${d.tick}  ${parts.join('  ')}  — ${dec?.reasoning ?? ''}`
    }
    case 'task_submitted':
    case 'task_dispatched':
      return `${d.task_id}  [${d.capability}]  ${d.input ? String(d.input).slice(0, 50) : ''}`
    case 'task_completed':
      return `${d.task_id}  via ${d.agent_id}  ${d.latency_ms}ms`
    case 'task_failed':
      return `${d.task_id}  error: ${String(d.error ?? '').slice(0, 80)}`
    case 'task_rerouted':
      return `${d.task_id} → ${d.to}`
    case 'task_delegated':
      return `${d.from} → ${d.to}  [${d.capability}]  ${d.latency_ms}ms`
    default: {
      const s = JSON.stringify(data)
      return s.length > 120 ? s.slice(0, 117) + '…' : s
    }
  }
}

function formatTime(ts: number): string {
  return new Date(ts).toLocaleTimeString('en-US', {
    hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit',
  })
}

type FilterType = 'all' | 'agents' | 'tasks' | 'control' | 'health'

const FILTER_DEFS: { id: FilterType; label: string }[] = [
  { id: 'all',     label: 'All' },
  { id: 'agents',  label: 'Agents' },
  { id: 'tasks',   label: 'Tasks' },
  { id: 'control', label: 'Control' },
  { id: 'health',  label: 'Health' },
]

function matchesFilter(type: string, f: FilterType): boolean {
  if (f === 'all') return true
  if (f === 'agents')  return type.includes('agent')
  if (f === 'tasks')   return type.startsWith('task')
  if (f === 'control') return type.includes('control_plane')
  if (f === 'health')  return type === 'health_update'
  return true
}

export default function EventLog({ events }: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [autoScroll, setAutoScroll] = useState(true)
  const [filterType, setFilterType] = useState<FilterType>('all')
  const [search, setSearch] = useState('')
  // Keyed by event.seq so expanded state is stable across new arrivals
  const [expanded, setExpanded] = useState<Set<number>>(new Set())

  useEffect(() => {
    if (autoScroll && containerRef.current) {
      containerRef.current.scrollTop = containerRef.current.scrollHeight
    }
  }, [events, autoScroll])

  const toggleExpand = (seq: number) => {
    setExpanded(prev => {
      const next = new Set(prev)
      next.has(seq) ? next.delete(seq) : next.add(seq)
      return next
    })
  }

  const filtered = events
    .filter(e => matchesFilter(e.type, filterType))
    .filter(e => !search || e.type.includes(search) || JSON.stringify(e.data).toLowerCase().includes(search.toLowerCase()))

  const counts: Record<FilterType, number> = {
    all:     events.length,
    agents:  events.filter(e => e.type.includes('agent')).length,
    tasks:   events.filter(e => e.type.includes('task')).length,
    control: events.filter(e => e.type.includes('control_plane')).length,
    health:  events.filter(e => e.type === 'health_update').length,
  }

  return (
    <div className="flex flex-col h-full gap-2 font-mono">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center gap-3 shrink-0">
        {/* Filter tabs */}
        <div className="flex bg-[#141414] border border-[#2a2a2a] rounded-lg overflow-hidden">
          {FILTER_DEFS.map(f => (
            <button
              key={f.id}
              onClick={() => setFilterType(f.id)}
              className={`px-3 py-1.5 text-xs transition-colors flex items-center gap-1.5 ${
                filterType === f.id
                  ? 'bg-white/10 text-white'
                  : 'text-white/35 hover:text-white/70'
              }`}
            >
              {f.label}
              <span className={`text-[10px] ${filterType === f.id ? 'text-white/60' : 'text-white/20'}`}>
                {counts[f.id]}
              </span>
            </button>
          ))}
        </div>

        <input
          type="text"
          placeholder="search events…"
          value={search}
          onChange={e => setSearch(e.target.value)}
          className="bg-[#141414] border border-[#2a2a2a] rounded-lg px-3 py-1.5 text-xs text-white/70 placeholder:text-white/25 focus:outline-none focus:border-white/30 w-44"
        />

        <label className="flex items-center gap-1.5 text-xs text-white/40 cursor-pointer select-none ml-auto">
          <input
            type="checkbox"
            checked={autoScroll}
            onChange={e => setAutoScroll(e.target.checked)}
            className="accent-violet-500"
          />
          auto-scroll
        </label>
      </div>

      {/* Event list */}
      <div
        ref={containerRef}
        className="flex-1 overflow-y-auto text-xs min-h-0 space-y-px"
      >
        {filtered.length === 0 && (
          <div className="text-white/20 text-center py-12">No events match this filter</div>
        )}
        {filtered.map((event) => {
          const meta = getMeta(event.type)
          const isExpanded = expanded.has(event.seq)
          const detail = formatData(event.type, event.data)

          return (
            <div
              key={event.seq}
              onClick={() => toggleExpand(event.seq)}
              className="flex items-start gap-0 rounded cursor-pointer hover:bg-white/[0.03] group transition-colors"
            >
              {/* Color bar */}
              <div className={`w-0.5 shrink-0 self-stretch rounded-full mr-2 ${meta.bar} opacity-70`} />

              {/* Time */}
              <span className="shrink-0 text-white/20 w-20 py-1">{formatTime(event.timestamp)}</span>

              {/* Type badge */}
              <span className={`shrink-0 w-28 py-1 font-semibold ${meta.color}`}>
                {event.type.replace(/_/g, ' ')}
              </span>

              {/* Detail */}
              <span className={`flex-1 py-1 text-white/40 min-w-0 ${isExpanded ? 'whitespace-pre-wrap break-all' : 'truncate'}`}>
                {isExpanded
                  ? JSON.stringify(event.data, null, 2)
                  : detail}
              </span>

              {/* Expand indicator */}
              <span className={`shrink-0 px-2 py-1 text-white/15 group-hover:text-white/40 transition-colors ${isExpanded ? 'rotate-180' : ''}`}>
                ▾
              </span>
            </div>
          )
        })}
      </div>

      {/* Footer */}
      <div className="shrink-0 flex items-center justify-between text-[10px] text-white/20">
        <span>{filtered.length} / {events.length} events</span>
        <span>click row to expand · auto-scrolls to bottom</span>
      </div>
    </div>
  )
}
