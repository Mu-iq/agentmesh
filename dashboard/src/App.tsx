import { useState, useEffect, useCallback } from 'react'
import { useMeshSocket } from './hooks/useMeshSocket'
import type { AgentHealth } from './hooks/useMeshSocket'
import MeshView from './components/MeshView'
import EventLog from './components/EventLog'
import Lab from './components/Lab'
import type { RunRecord } from './components/Lab'
import SpawnModal from './components/SpawnModal'

type Panel = 'mesh' | 'lab' | 'events'

function StatPill({
  value, label, color = 'text-white',
}: { value: string | number; label: string; color?: string }) {
  return (
    <div className="flex flex-col items-center px-4 border-r border-white/8 last:border-0">
      <span className={`text-sm font-bold tabular-nums ${color}`}>{value}</span>
      <span className="text-[10px] text-white/30 uppercase tracking-wide">{label}</span>
    </div>
  )
}

// Mini scrolling ticker for recent non-health events
function EventTicker({ events }: { events: { type: string; summary: string }[] }) {
  const [idx, setIdx] = useState(0)
  useEffect(() => {
    if (events.length === 0) return
    const t = setInterval(() => setIdx(i => (i + 1) % Math.max(1, events.length)), 3500)
    return () => clearInterval(t)
  }, [events.length])

  if (events.length === 0) return <span className="text-white/20 text-xs">no events yet</span>
  const ev = events[idx % events.length]
  return (
    <span className="text-xs text-white/40 truncate max-w-xs">
      <span className="text-white/20 mr-2">{ev.type.replace(/_/g, ' ')}</span>
      {ev.summary}
    </span>
  )
}

export default function App() {
  const { agents, events, connected, reconnecting } = useMeshSocket()
  const [panel, setPanel] = useState<Panel>('mesh')
  const [flashedAgents, setFlashedAgents] = useState<Set<string>>(new Set())
  const [showSpawnModal, setShowSpawnModal] = useState(false)
  const [labHistory, setLabHistory] = useState<RunRecord[]>([])

  const handleLabRecord = useCallback((record: RunRecord) => {
    setLabHistory(prev => {
      const idx = prev.findIndex(r => r.id === record.id)
      if (idx !== -1) {
        // Update existing (e.g. running → completed)
        const next = [...prev]
        next[idx] = record
        return next
      }
      return [record, ...prev].slice(0, 50)
    })
  }, [])

  // Flash agent on reroute
  useEffect(() => {
    const e = events[0]
    if (!e) return
    if (e.type === 'task_rerouted') {
      const { to } = e.data as { to: string }
      setFlashedAgents(prev => new Set([...prev, to]))
      setTimeout(() => setFlashedAgents(prev => { const n = new Set(prev); n.delete(to); return n }), 1000)
    }
  }, [events])

  // When "Send Task" is clicked on an agent card, switch to Lab tab
  const handleSendTask = (_agent: AgentHealth) => {
    setPanel('lab')
  }

  const agentList = Object.values(agents)
  const running   = agentList.filter(a => a.status === 'running').length
  const degraded  = agentList.filter(a => a.status === 'degraded').length
  const avgHealth = agentList.length
    ? agentList.reduce((s, a) => s + a.health_score, 0) / agentList.length
    : 0
  const significantEvents = events
    .filter(e => e.type !== 'health_update' && e.type !== 'pong')
    .slice(0, 8)
    .map(e => {
      const d = e.data as Record<string, unknown>
      let summary = ''
      if (e.type === 'agent_spawned') summary = String(d.agent_id ?? '')
      else if (e.type === 'agent_evicted') summary = String(d.agent_id ?? '')
      else if (e.type === 'control_plane_decision') {
        const dec = d.decisions as Record<string, unknown>
        summary = String(dec?.reasoning ?? '').slice(0, 60)
      } else if (e.type.includes('task')) summary = String(d.task_id ?? d.capability ?? '')
      else summary = JSON.stringify(d).slice(0, 60)
      return { type: e.type, summary }
    })

  const TABS: { id: Panel; icon: string; label: string; badge?: number }[] = [
    { id: 'mesh',   icon: '⬡', label: 'Mesh',    badge: agentList.length },
    { id: 'lab',    icon: '⚡', label: 'Lab' },
    { id: 'events', icon: '◎', label: 'Events',  badge: events.filter(e => e.type !== 'health_update').length },
  ]

  const handleSpawn = async (caps: string[], instructions: string) => {
    await fetch('http://localhost:8000/agents/spawn', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ capabilities: caps, instructions }),
    })
  }

  return (
    <div className="h-screen bg-[#0a0a0a] text-white flex flex-col overflow-hidden">
      {/* ── Header ─────────────────────────────────────────────── */}
      <header className="shrink-0 border-b border-white/6 bg-[#0a0a0a]/95 backdrop-blur-md z-20">
        <div className="px-6 py-3 flex items-center gap-6">
          {/* Logo */}
          <div className="flex items-center gap-2.5 shrink-0">
            <div className="w-7 h-7 rounded-lg bg-violet-600/30 border border-violet-500/40 flex items-center justify-center text-sm">
              ⬡
            </div>
            <div>
              <div className="text-[13px] font-bold text-white tracking-tight leading-none">AgentMesh</div>
              <div className="text-[10px] text-white/30 leading-none mt-0.5">orchestration layer</div>
            </div>
          </div>

          {/* Divider */}
          <div className="h-8 w-px bg-white/8 shrink-0" />

          {/* Stats */}
          <div className="hidden md:flex items-center">
            <StatPill value={agentList.length} label="agents" />
            <StatPill value={running} label="running" color="text-green-400" />
            {degraded > 0 && <StatPill value={degraded} label="degraded" color="text-yellow-400" />}
            <StatPill value={`${Math.round(avgHealth * 100)}%`} label="avg health"
              color={avgHealth >= 0.7 ? 'text-green-400' : avgHealth >= 0.4 ? 'text-yellow-400' : 'text-red-400'} />
          </div>

          {/* Ticker */}
          <div className="hidden lg:flex flex-1 items-center gap-2 min-w-0 overflow-hidden">
            <span className="text-[10px] text-white/20 uppercase tracking-widest shrink-0">latest</span>
            <EventTicker events={significantEvents} />
          </div>

          {/* Right actions */}
          <div className="ml-auto flex items-center gap-3 shrink-0">
            <button
              onClick={() => setShowSpawnModal(true)}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-violet-600/20 hover:bg-violet-600/35 border border-violet-500/40 rounded-lg text-xs text-violet-300 font-semibold transition-all"
            >
              + Spawn
            </button>

            {/* WS status */}
            <div className="flex items-center gap-1.5 text-xs">
              <span className={`w-1.5 h-1.5 rounded-full transition-all ${
                connected ? 'bg-green-400 shadow-[0_0_6px_rgba(74,222,128,0.7)]'
                : reconnecting ? 'bg-yellow-400 animate-pulse'
                : 'bg-red-400'
              }`} />
              <span className="text-white/40 hidden sm:inline">
                {connected ? 'live' : reconnecting ? 'reconnecting' : 'offline'}
              </span>
            </div>
          </div>
        </div>

        {/* Tab bar */}
        <div className="px-6 flex gap-0.5 border-t border-white/5">
          {TABS.map(tab => (
            <button
              key={tab.id}
              onClick={() => setPanel(tab.id)}
              className={`
                flex items-center gap-2 px-4 py-2.5 text-xs font-medium transition-all relative
                ${panel === tab.id
                  ? 'text-white'
                  : 'text-white/35 hover:text-white/70'}
              `}
            >
              <span className="text-sm leading-none">{tab.icon}</span>
              {tab.label}
              {tab.badge !== undefined && tab.badge > 0 && (
                <span className={`px-1.5 py-0.5 rounded-full text-[10px] tabular-nums ${
                  panel === tab.id ? 'bg-white/20 text-white' : 'bg-white/8 text-white/35'
                }`}>
                  {tab.badge}
                </span>
              )}
              {panel === tab.id && (
                <span className="absolute bottom-0 left-0 right-0 h-px bg-violet-400 rounded-full" />
              )}
            </button>
          ))}
        </div>
      </header>

      {/* ── Main ───────────────────────────────────────────────── */}
      <main className="flex-1 overflow-hidden p-5">
        {panel === 'mesh' && (
          <div className="h-full">
            <MeshView
              agents={agents}
              flashedAgents={flashedAgents}
              onSendTask={handleSendTask}
            />
          </div>
        )}

        {panel === 'lab' && (
          <div className="h-full">
            <Lab agents={agents} history={labHistory} onRecord={handleLabRecord} />
          </div>
        )}

        {panel === 'events' && (
          <div className="h-full">
            <EventLog events={events} />
          </div>
        )}
      </main>

      {/* ── Status bar ─────────────────────────────────────────── */}
      <footer className="shrink-0 border-t border-white/5 px-6 py-1.5 flex items-center justify-between text-[10px] text-white/20">
        <div className="flex items-center gap-4">
          <span>AgentMesh v0.1.0</span>
          <span className="hidden sm:inline">
            control plane · {events.filter(e => e.type === 'control_plane_decision').length} decisions
          </span>
        </div>
        <span>Muhammad Muzammil Tariq · muzamiltariq.com</span>
      </footer>

      {/* Global spawn modal */}
      {showSpawnModal && (
        <SpawnModal onClose={() => setShowSpawnModal(false)} onSpawn={handleSpawn} />
      )}
    </div>
  )
}
