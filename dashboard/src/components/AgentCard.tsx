import { useEffect, useRef, useState } from 'react'
import type { AgentHealth } from '../hooks/useMeshSocket'

interface Props {
  agent: AgentHealth
  flash?: boolean
  onEvict?: (id: string) => void
  onSendTask?: (agent: AgentHealth) => void
}

function statusRing(status: AgentHealth['status']) {
  switch (status) {
    case 'running':  return 'border-green-500/50 shadow-[0_0_12px_rgba(34,197,94,0.15)]'
    case 'degraded': return 'border-yellow-500/50 shadow-[0_0_12px_rgba(234,179,8,0.15)]'
    case 'evicted':  return 'border-red-500/40'
  }
}

function statusPill(status: AgentHealth['status']) {
  switch (status) {
    case 'running':  return 'bg-green-500/15 text-green-400 border-green-500/30'
    case 'degraded': return 'bg-yellow-500/15 text-yellow-400 border-yellow-500/30'
    case 'evicted':  return 'bg-red-500/15 text-red-400 border-red-500/30'
  }
}

function healthBarColor(score: number) {
  if (score >= 0.7) return 'bg-gradient-to-r from-green-600 to-green-400'
  if (score >= 0.4) return 'bg-gradient-to-r from-yellow-600 to-yellow-400'
  return 'bg-gradient-to-r from-red-700 to-red-500'
}

function glowDot(status: AgentHealth['status']) {
  switch (status) {
    case 'running':  return 'bg-green-400 shadow-[0_0_8px_rgba(74,222,128,0.8)] animate-pulse'
    case 'degraded': return 'bg-yellow-400 shadow-[0_0_8px_rgba(250,204,21,0.6)] animate-pulse'
    case 'evicted':  return 'bg-red-500'
  }
}

function uptime(createdAt: number): string {
  const s = Math.floor(Date.now() / 1000 - createdAt)
  if (s < 60) return `${s}s`
  if (s < 3600) return `${Math.floor(s / 60)}m`
  return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`
}

export default function AgentCard({ agent, flash, onEvict, onSendTask }: Props) {
  const [hovered, setHovered] = useState(false)
  const [animate, setAnimate] = useState(false)
  const prevStatus = useRef(agent.status)

  useEffect(() => {
    if (flash || agent.status !== prevStatus.current) {
      setAnimate(true)
      const t = setTimeout(() => setAnimate(false), 700)
      prevStatus.current = agent.status
      return () => clearTimeout(t)
    }
  }, [flash, agent.status])

  const healthPct   = Math.round(agent.health_score * 100)
  const contextPct  = Math.min(100, Math.round((agent.context_used / agent.context_budget) * 100))
  const shortId     = agent.agent_id.split('-').slice(1).join('-')

  return (
    <div
      className={`
        relative rounded-2xl border bg-[#141414] p-4 flex flex-col gap-3
        transition-all duration-300 cursor-default select-none
        ${statusRing(agent.status)}
        ${animate ? 'scale-[1.02]' : 'scale-100'}
      `}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      {/* Header */}
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <span className={`w-2 h-2 rounded-full shrink-0 ${glowDot(agent.status)}`} />
            <span className="text-xs font-bold text-white truncate font-mono" title={agent.agent_id}>
              {shortId}
            </span>
          </div>
          <span className={`inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold border ${statusPill(agent.status)}`}>
            {agent.status}
          </span>
        </div>

        {/* Health gauge */}
        <div className="shrink-0 flex flex-col items-center">
          <div className="relative w-12 h-12">
            <svg viewBox="0 0 36 36" className="w-12 h-12 -rotate-90">
              <circle cx="18" cy="18" r="15.9" fill="none" stroke="#ffffff10" strokeWidth="3" />
              <circle
                cx="18" cy="18" r="15.9" fill="none"
                stroke={healthPct >= 70 ? '#22c55e' : healthPct >= 40 ? '#eab308' : '#ef4444'}
                strokeWidth="3"
                strokeDasharray={`${healthPct} ${100 - healthPct}`}
                strokeLinecap="round"
                style={{ transition: 'stroke-dasharray 0.6s ease' }}
              />
            </svg>
            <div className="absolute inset-0 flex items-center justify-center">
              <span className={`text-[11px] font-bold ${healthPct >= 70 ? 'text-green-400' : healthPct >= 40 ? 'text-yellow-400' : 'text-red-400'}`}>
                {healthPct}%
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Health bar */}
      <div>
        <div className="flex justify-between text-[10px] text-white/30 mb-1">
          <span>Health</span>
          <span>{agent.health_score.toFixed(3)}</span>
        </div>
        <div className="h-1 bg-white/8 rounded-full overflow-hidden">
          <div
            className={`h-full rounded-full ${healthBarColor(agent.health_score)} health-bar-fill`}
            style={{ width: `${healthPct}%` }}
          />
        </div>
      </div>

      {/* Context bar */}
      <div>
        <div className="flex justify-between text-[10px] text-white/30 mb-1">
          <span>Context</span>
          <span className={contextPct > 80 ? 'text-red-400' : 'text-white/30'}>
            {agent.context_used.toLocaleString()} / {agent.context_budget.toLocaleString()}
          </span>
        </div>
        <div className="h-1 bg-white/8 rounded-full overflow-hidden">
          <div
            className={`h-full rounded-full health-bar-fill ${
              contextPct > 80 ? 'bg-gradient-to-r from-red-700 to-red-500'
              : contextPct > 60 ? 'bg-gradient-to-r from-yellow-700 to-yellow-500'
              : 'bg-gradient-to-r from-blue-700 to-blue-500'
            }`}
            style={{ width: `${contextPct}%` }}
          />
        </div>
      </div>

      {/* Stats row */}
      <div className="grid grid-cols-3 gap-1.5 text-[10px]">
        <div className="bg-white/5 rounded-lg p-1.5 text-center">
          <div className="text-white/30">tasks</div>
          <div className="text-white font-bold">{agent.task_count}</div>
        </div>
        <div className="bg-white/5 rounded-lg p-1.5 text-center">
          <div className="text-white/30">errors</div>
          <div className={`font-bold ${agent.error_count > 0 ? 'text-red-400' : 'text-white'}`}>
            {agent.error_count}
          </div>
        </div>
        <div className="bg-white/5 rounded-lg p-1.5 text-center">
          <div className="text-white/30">uptime</div>
          <div className="text-white font-bold">{uptime(agent.created_at)}</div>
        </div>
      </div>

      {/* Capabilities */}
      <div className="flex flex-wrap gap-1">
        {agent.capabilities.map(cap => (
          <span
            key={cap}
            className="px-2 py-0.5 rounded-md text-[10px] bg-violet-500/10 text-violet-300/80 border border-violet-500/20"
          >
            {cap}
          </span>
        ))}
      </div>

      {/* Hover actions */}
      <div className={`flex gap-1.5 transition-all duration-200 ${hovered ? 'opacity-100' : 'opacity-0'}`}>
        {onSendTask && agent.status === 'running' && (
          <button
            onClick={() => onSendTask(agent)}
            className="flex-1 py-1.5 rounded-lg text-[10px] font-semibold bg-violet-600/30 hover:bg-violet-600/50 text-violet-300 border border-violet-500/30 transition-colors"
          >
            ▶ Send Task
          </button>
        )}
        {onEvict && (
          <button
            onClick={() => onEvict(agent.agent_id)}
            className="flex-1 py-1.5 rounded-lg text-[10px] font-semibold bg-red-500/10 hover:bg-red-500/25 text-red-400 border border-red-500/20 transition-colors"
          >
            ✕ Evict
          </button>
        )}
      </div>

      {/* Last active footer */}
      <div className="text-[10px] text-white/20 text-right -mt-1">
        active {Math.max(0, Math.round(Date.now() / 1000 - agent.last_active))}s ago
      </div>
    </div>
  )
}
