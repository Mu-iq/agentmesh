import { useState, useRef } from 'react'
import type { AgentHealth } from '../hooks/useMeshSocket'

export interface RunRecord {
  id: string
  capability: string
  input: string
  output: string
  agentId: string
  latencyMs: number
  tokens?: number
  confidence?: number
  status: 'ok' | 'error' | 'running'
  ts: number
}

interface Props {
  agents: Record<string, AgentHealth>
  history: RunRecord[]
  onRecord: (r: RunRecord) => void
}

const PRESETS: { label: string; capability: string; input: string }[] = [
  {
    label: 'Summarise AI paper',
    capability: 'summarise',
    input: 'Summarise the key contributions of the "Attention Is All You Need" transformer paper in 3 bullet points.',
  },
  {
    label: 'Classify sentiment',
    capability: 'classify',
    input: 'Classify the sentiment: "The new orchestration system is incredibly fast but the docs need work."',
  },
  {
    label: 'Extract entities',
    capability: 'extract',
    input: 'Extract all named entities from: "Anthropic released Claude 4 in San Francisco. The CEO Dario Amodei announced it at a press conference."',
  },
  {
    label: 'Research MCP',
    capability: 'research',
    input: 'What is the Model Context Protocol (MCP) and why does it matter for AI agent systems?',
  },
  {
    label: 'Fact check claim',
    capability: 'fact_check',
    input: 'Fact check: "Python was created by Guido van Rossum and first released in 1991."',
  },
  {
    label: 'Code review',
    capability: 'code',
    input: 'Review this Python function for bugs and suggest fixes:\n\ndef add_numbers(a, b):\n    return a - b  # subtract instead of add',
  },
]

function timeSince(ts: number): string {
  const s = Math.floor((Date.now() - ts) / 1000)
  if (s < 60) return `${s}s ago`
  if (s < 3600) return `${Math.floor(s / 60)}m ago`
  return `${Math.floor(s / 3600)}h ago`
}

function extractOutput(data: Record<string, unknown>): string {
  // Pull the most useful field from the agent response
  if (typeof data.result === 'string') return data.result
  if (typeof data.result === 'object' && data.result !== null) {
    return JSON.stringify(data.result, null, 2)
  }
  // Fallback: show everything except metadata fields
  const { agent_id, tokens_used, capability, latency_ms, confidence, ...rest } = data
  const main = rest.output ?? rest.text ?? rest.content ?? rest.answer
  if (typeof main === 'string') return main
  return JSON.stringify(rest, null, 2)
}

export default function Lab({ agents, history, onRecord }: Props) {
  const [capability, setCapability] = useState('summarise')
  const [input, setInput]           = useState('')
  const [inFlight, setInFlight]     = useState<Set<string>>(new Set())
  const [selected, setSelected]     = useState<RunRecord | null>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)


  const runningAgents = Object.values(agents).filter(a => a.status === 'running')
  const capMap: Record<string, string[]> = {}
  runningAgents.forEach(a =>
    a.capabilities.forEach(c => {
      capMap[c] = capMap[c] ? [...capMap[c], a.agent_id] : [a.agent_id]
    })
  )
  const availableCaps = Object.keys(capMap).sort()

  const applyPreset = (p: (typeof PRESETS)[0]) => {
    setCapability(p.capability)
    setInput(p.input)
    inputRef.current?.focus()
  }

  const run = async () => {
    if (!input.trim() || !capability) return
    const runId = `run-${Date.now()}`
    const capSnapshot = capability
    const inputSnapshot = input

    // Add to in-flight set
    setInFlight(prev => new Set([...prev, runId]))
    setInput('')   // clear input immediately so user can type the next one

    // Optimistic running entry
    const optimistic: RunRecord = {
      id: runId, capability: capSnapshot, input: inputSnapshot,
      output: '', agentId: '…', latencyMs: 0,
      status: 'running', ts: Date.now(),
    }
    onRecord(optimistic)
    setSelected(optimistic)

    try {
      const res = await fetch('http://localhost:8000/execute', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ capability: capSnapshot, input: inputSnapshot }),
      })

      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: res.statusText }))
        throw new Error(err.detail ?? res.statusText)
      }

      const data: Record<string, unknown> = await res.json()
      const done: RunRecord = {
        id: runId,
        capability: capSnapshot,
        input: inputSnapshot,
        output: extractOutput(data),
        agentId: String(data.agent_id ?? '?'),
        latencyMs: Number(data.latency_ms ?? 0),
        tokens: data.tokens_used ? Number(data.tokens_used) : undefined,
        confidence: data.confidence ? Number(data.confidence) : undefined,
        status: 'ok',
        ts: Date.now(),
      }
      onRecord(done)
      setSelected(done)
    } catch (e) {
      const failed: RunRecord = {
        id: runId, capability: capSnapshot, input: inputSnapshot,
        output: String(e),
        agentId: 'none', latencyMs: 0,
        status: 'error', ts: Date.now(),
      }
      onRecord(failed)
      setSelected(failed)
    } finally {
      setInFlight(prev => {
        const next = new Set(prev)
        next.delete(runId)
        return next
      })
    }
  }

  // When selected comes from history, keep it in sync with updates
  const displayRecord = selected?.id
    ? (history.find(r => r.id === selected.id) ?? selected)
    : null

  return (
    <div className="flex gap-4 h-full">
      {/* ── Left panel ─────────────────────────────────── */}
      <div className="w-72 shrink-0 flex flex-col gap-3 overflow-y-auto">

        {/* Capability selector */}
        <div className="bg-[#141414] border border-[#2a2a2a] rounded-xl p-4 space-y-3 shrink-0">
          <div className="text-[10px] font-semibold text-white/40 uppercase tracking-wider">Capability</div>

          {availableCaps.length > 0 ? (
            <div className="flex flex-wrap gap-1.5">
              {availableCaps.map(cap => (
                <button
                  key={cap}
                  onClick={() => setCapability(cap)}
                  className={`px-2.5 py-1 rounded-lg text-[11px] font-medium transition-all border ${
                    capability === cap
                      ? 'bg-violet-500/25 border-violet-500/60 text-violet-300'
                      : 'bg-white/5 border-white/10 text-white/50 hover:border-white/25 hover:text-white/80'
                  }`}
                >
                  {cap}
                  <span className="ml-1 text-[9px] opacity-40">{capMap[cap].length}</span>
                </button>
              ))}
            </div>
          ) : (
            <p className="text-xs text-white/25 italic">No running agents — spawn one first</p>
          )}

          {/* Manual input when capability not in list */}
          <input
            type="text"
            placeholder="or type a capability…"
            value={availableCaps.includes(capability) ? '' : capability}
            onChange={e => setCapability(e.target.value)}
            onFocus={e => { if (!availableCaps.includes(capability)) e.target.value = capability }}
            className="w-full bg-[#0f0f0f] border border-[#1e1e1e] rounded-lg px-2.5 py-1.5 text-xs text-white/70 placeholder:text-white/20 focus:outline-none focus:border-white/25"
          />
        </div>

        {/* Presets */}
        <div className="bg-[#141414] border border-[#2a2a2a] rounded-xl p-4 space-y-1 shrink-0">
          <div className="text-[10px] font-semibold text-white/40 uppercase tracking-wider mb-2">Quick Presets</div>
          {PRESETS.map(p => (
            <button
              key={p.label}
              onClick={() => applyPreset(p)}
              className="w-full text-left px-2.5 py-2 rounded-lg text-xs text-white/55 hover:text-white/90 hover:bg-white/5 transition-colors flex items-center justify-between gap-2 group"
            >
              <span>{p.label}</span>
              <span className="shrink-0 px-1.5 py-0.5 bg-white/5 group-hover:bg-violet-500/15 rounded text-[10px] text-white/25 group-hover:text-violet-400 transition-colors">
                {p.capability}
              </span>
            </button>
          ))}
        </div>

        {/* Run history */}
        {history.length > 0 && (
          <div className="bg-[#141414] border border-[#2a2a2a] rounded-xl p-4 space-y-1">
            <div className="text-[10px] font-semibold text-white/40 uppercase tracking-wider mb-2">
              History <span className="text-white/20 font-normal normal-case">{history.length} runs</span>
            </div>
            {history.slice(0, 12).map(r => (
              <button
                key={r.id}
                onClick={() => setSelected(r)}
                className={`w-full text-left px-2.5 py-1.5 rounded-lg text-[11px] transition-colors flex items-center gap-2 ${
                  displayRecord?.id === r.id
                    ? 'bg-white/10 text-white'
                    : 'text-white/40 hover:text-white/70 hover:bg-white/5'
                }`}
              >
                <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                  r.status === 'ok'      ? 'bg-green-400' :
                  r.status === 'error'   ? 'bg-red-400'   :
                                           'bg-yellow-400 animate-pulse'
                }`} />
                <span className="flex-1 truncate">{r.capability}: {r.input.slice(0, 28)}…</span>
                <span className="shrink-0 text-[10px] text-white/20">{timeSince(r.ts)}</span>
              </button>
            ))}
          </div>
        )}
      </div>

      {/* ── Right panel ────────────────────────────────── */}
      <div className="flex-1 flex flex-col gap-3 min-w-0">

        {/* Input area */}
        <div className="bg-[#141414] border border-[#2a2a2a] rounded-xl p-4 shrink-0">
          <div className="flex items-center justify-between mb-2">
            <div className="flex items-center gap-2">
              <span className="text-[10px] font-semibold text-white/40 uppercase tracking-wider">Input</span>
              <span className="px-2 py-0.5 rounded-md text-[10px] bg-violet-500/15 text-violet-300 border border-violet-500/25 font-mono">
                {capability}
              </span>
            </div>
            <span className="text-[10px] text-white/20">{input.length} chars · ⌘↵ to run</span>
          </div>
          <textarea
            ref={inputRef}
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) run() }}
            placeholder={`Enter your ${capability} prompt here…`}
            rows={5}
            className="w-full bg-[#0a0a0a] border border-[#1e1e1e] rounded-lg px-3 py-2.5 text-sm text-white/85 placeholder:text-white/20 focus:outline-none focus:border-white/20 resize-none font-mono leading-relaxed"
          />
          <div className="flex items-center justify-between mt-2.5">
            <div className="text-[10px] text-white/25">
              {capMap[capability]?.length
                ? <>
                    {capMap[capability].length} agent{capMap[capability].length !== 1 ? 's' : ''} available
                    {inFlight.size > 0 && <span className="ml-2 text-yellow-400/70">{inFlight.size} running…</span>}
                  </>
                : <span className="text-yellow-500/70">⚠ no agent with '{capability}' — spawn one</span>}
            </div>
            <button
              onClick={run}
              disabled={!input.trim() || !capMap[capability]?.length}
              className="flex items-center gap-2 px-5 py-1.5 bg-violet-600 hover:bg-violet-500 disabled:opacity-35 disabled:cursor-not-allowed rounded-lg text-xs font-semibold text-white transition-colors"
            >
              ▶ Run
            </button>
          </div>
        </div>

        {/* Output area */}
        {displayRecord ? (
          <div className={`flex-1 bg-[#141414] border rounded-xl flex flex-col overflow-hidden ${
            displayRecord.status === 'error'   ? 'border-red-500/30'    :
            displayRecord.status === 'running' ? 'border-yellow-500/25' :
                                                  'border-[#2a2a2a]'
          }`}>
            {/* Output header */}
            <div className="flex items-center justify-between px-4 py-3 border-b border-white/5 shrink-0">
              <div className="flex items-center gap-2">
                {displayRecord.status === 'running' ? (
                  <span className="w-2 h-2 rounded-full bg-yellow-400 animate-pulse" />
                ) : displayRecord.status === 'ok' ? (
                  <span className="w-2 h-2 rounded-full bg-green-400" />
                ) : (
                  <span className="w-2 h-2 rounded-full bg-red-400" />
                )}
                <span className="text-xs font-semibold text-white/50">
                  {displayRecord.status === 'running' ? 'Executing…' :
                   displayRecord.status === 'error'   ? 'Error' : 'Result'}
                </span>
              </div>
              <div className="flex items-center gap-3 text-[10px] text-white/30 font-mono">
                {displayRecord.agentId !== '…' && (
                  <span className="bg-white/5 px-2 py-0.5 rounded">{displayRecord.agentId}</span>
                )}
                {displayRecord.latencyMs > 0 && (
                  <span>{displayRecord.latencyMs}ms</span>
                )}
                {displayRecord.tokens && (
                  <span>{displayRecord.tokens.toLocaleString()} tok</span>
                )}
                {displayRecord.confidence !== undefined && (
                  <span className={`${displayRecord.confidence >= 0.7 ? 'text-green-400/60' : 'text-yellow-400/60'}`}>
                    {Math.round(displayRecord.confidence * 100)}% conf
                  </span>
                )}
              </div>
            </div>

            {/* Output body */}
            <div className="flex-1 overflow-y-auto p-4">
              {displayRecord.status === 'running' ? (
                <div className="flex items-center gap-3 text-white/30 text-sm pt-2">
                  <span className="w-4 h-4 rounded-full border-2 border-white/20 border-t-violet-400 animate-spin" />
                  Waiting for agent response…
                </div>
              ) : (
                <pre className="text-sm text-white/80 whitespace-pre-wrap font-mono leading-relaxed">
                  {displayRecord.output}
                </pre>
              )}
            </div>

            {/* Input echo footer */}
            <div className="shrink-0 border-t border-white/5 px-4 py-2 text-[10px] text-white/20 truncate">
              ↑ {displayRecord.input.slice(0, 140)}{displayRecord.input.length > 140 ? '…' : ''}
            </div>
          </div>
        ) : (
          <div className="flex-1 bg-[#141414] border border-dashed border-[#2a2a2a] rounded-xl flex items-center justify-center">
            <div className="text-center text-white/20">
              <div className="text-5xl mb-4 opacity-40">⚡</div>
              <div className="text-sm">Run a task to see output</div>
              <div className="text-xs mt-1 text-white/15">Pick a preset or write your own prompt above</div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
