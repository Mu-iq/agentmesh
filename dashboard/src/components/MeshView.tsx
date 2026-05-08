import { useState } from 'react'
import type { AgentHealth } from '../hooks/useMeshSocket'
import AgentCard from './AgentCard'
import SpawnModal from './SpawnModal'

interface Props {
  agents: Record<string, AgentHealth>
  flashedAgents: Set<string>
  onSendTask?: (agent: AgentHealth) => void
}

type SortKey = 'health' | 'id' | 'status' | 'tasks'

export default function MeshView({ agents, flashedAgents, onSendTask }: Props) {
  const [sort, setSort]         = useState<SortKey>('health')
  const [filter, setFilter]     = useState('')
  const [showSpawn, setShowSpawn] = useState(false)

  const agentList = Object.values(agents)
    .filter(a => {
      if (!filter) return true
      const q = filter.toLowerCase()
      return (
        a.agent_id.toLowerCase().includes(q) ||
        a.capabilities.some(c => c.toLowerCase().includes(q)) ||
        a.status.toLowerCase().includes(q)
      )
    })
    .sort((a, b) => {
      switch (sort) {
        case 'health':  return b.health_score - a.health_score
        case 'id':      return a.agent_id.localeCompare(b.agent_id)
        case 'status':  return a.status.localeCompare(b.status)
        case 'tasks':   return b.task_count - a.task_count
        default: return 0
      }
    })

  const running  = agentList.filter(a => a.status === 'running').length
  const degraded = agentList.filter(a => a.status === 'degraded').length

  const handleEvict = async (agentId: string) => {
    if (!confirm(`Evict ${agentId}?`)) return
    await fetch(`http://localhost:8000/agents/${agentId}`, { method: 'DELETE' })
  }

  const handleSpawn = async (caps: string[], instructions: string) => {
    await fetch('http://localhost:8000/agents/spawn', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ capabilities: caps, instructions }),
    })
  }

  return (
    <div className="flex flex-col gap-4 h-full">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-4 text-xs">
          <span className="text-white/50">
            <span className="text-white font-bold text-sm">{agentList.length}</span> agents
          </span>
          <span className="flex items-center gap-1.5 text-green-400">
            <span className="w-1.5 h-1.5 rounded-full bg-green-400" />
            {running} running
          </span>
          {degraded > 0 && (
            <span className="flex items-center gap-1.5 text-yellow-400">
              <span className="w-1.5 h-1.5 rounded-full bg-yellow-400" />
              {degraded} degraded
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <input
            type="text"
            placeholder="filter by id, capability, status…"
            value={filter}
            onChange={e => setFilter(e.target.value)}
            className="bg-[#1a1a1a] border border-[#2a2a2a] rounded-lg px-3 py-1.5 text-xs text-white/80 placeholder:text-white/25 focus:outline-none focus:border-white/30 w-52"
          />
          <div className="flex rounded-lg overflow-hidden border border-[#2a2a2a] text-xs">
            {(['health', 'id', 'status', 'tasks'] as SortKey[]).map(key => (
              <button
                key={key}
                onClick={() => setSort(key)}
                className={`px-2.5 py-1.5 transition-colors ${
                  sort === key ? 'bg-white/15 text-white' : 'bg-[#1a1a1a] text-white/35 hover:text-white/70'
                }`}
              >
                {key}
              </button>
            ))}
          </div>
          <button
            onClick={() => setShowSpawn(true)}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-violet-600/20 hover:bg-violet-600/40 border border-violet-500/40 rounded-lg text-xs text-violet-300 font-semibold transition-colors"
          >
            <span className="text-base leading-none">+</span> Spawn
          </button>
        </div>
      </div>

      {/* Grid */}
      {agentList.length === 0 ? (
        <div className="flex-1 flex items-center justify-center">
          <div className="text-center">
            <div className="text-5xl mb-4 opacity-30">🕸</div>
            <div className="text-sm text-white/30">No agents in the mesh yet</div>
            <button
              onClick={() => setShowSpawn(true)}
              className="mt-4 px-4 py-2 bg-violet-600/20 hover:bg-violet-600/40 border border-violet-500/40 rounded-lg text-sm text-violet-300 transition-colors"
            >
              Spawn your first agent
            </button>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 2xl:grid-cols-5 gap-3 overflow-y-auto pb-2">
          {agentList.map(agent => (
            <AgentCard
              key={agent.agent_id}
              agent={agent}
              flash={flashedAgents.has(agent.agent_id)}
              onEvict={handleEvict}
              onSendTask={onSendTask}
            />
          ))}
          {/* Spawn placeholder card */}
          <button
            onClick={() => setShowSpawn(true)}
            className="rounded-2xl border border-dashed border-white/10 bg-transparent hover:border-violet-500/40 hover:bg-violet-500/5 p-4 flex flex-col items-center justify-center gap-2 transition-all min-h-[200px] text-white/20 hover:text-violet-400"
          >
            <span className="text-3xl">+</span>
            <span className="text-xs">Spawn agent</span>
          </button>
        </div>
      )}

      {showSpawn && (
        <SpawnModal onClose={() => setShowSpawn(false)} onSpawn={handleSpawn} />
      )}
    </div>
  )
}
