import { useState } from 'react'

interface Task {
  task_id: string
  capability: string
  input: string
  status: string
  priority: number
  created_at: number
  assigned_to?: string
}

interface Props {
  onSubmit?: (capability: string, input: string) => void
}

const STATUS_COLOR: Record<string, string> = {
  queued:      'text-yellow-400 bg-yellow-400/10',
  dispatched:  'text-blue-400 bg-blue-400/10',
  completed:   'text-green-400 bg-green-400/10',
  failed:      'text-red-400 bg-red-400/10',
}

export default function TaskQueue({ onSubmit }: Props) {
  const [tasks, setTasks] = useState<Task[]>([])
  const [capability, setCapability] = useState('summarise')
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)

  const submit = async () => {
    if (!capability || !input) return
    setLoading(true)
    try {
      const res = await fetch('http://localhost:8000/tasks', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ capability, input, priority: 1 }),
      })
      const data = await res.json()
      setTasks(prev => [{
        task_id: data.task_id,
        capability,
        input,
        status: 'queued',
        priority: 1,
        created_at: Date.now() / 1000,
      }, ...prev].slice(0, 50))
      setInput('')
    } catch (e) {
      console.error(e)
    } finally {
      setLoading(false)
    }
  }

  const refresh = async () => {
    try {
      const res = await fetch('http://localhost:8000/tasks')
      const data = await res.json()
      setTasks(data.tasks ?? [])
    } catch { /* offline */ }
  }

  return (
    <div className="flex flex-col gap-3 h-full">
      {/* Submit form */}
      <div className="bg-[#1a1a1a] rounded-xl border border-[#2a2a2a] p-3 space-y-2 shrink-0">
        <div className="text-xs text-white/50 font-semibold uppercase tracking-wider">Submit Task</div>
        <div className="flex gap-2">
          <input
            type="text"
            placeholder="capability"
            value={capability}
            onChange={e => setCapability(e.target.value)}
            className="bg-[#0f0f0f] border border-[#2a2a2a] rounded-lg px-2 py-1.5 text-xs text-white/80 placeholder:text-white/30 focus:outline-none focus:border-white/30 w-32"
          />
          <input
            type="text"
            placeholder="task input…"
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && submit()}
            className="flex-1 bg-[#0f0f0f] border border-[#2a2a2a] rounded-lg px-2 py-1.5 text-xs text-white/80 placeholder:text-white/30 focus:outline-none focus:border-white/30"
          />
          <button
            onClick={submit}
            disabled={loading || !input}
            className="px-3 py-1.5 bg-white/10 hover:bg-white/20 disabled:opacity-40 rounded-lg text-xs text-white transition-colors"
          >
            {loading ? '…' : 'Submit'}
          </button>
        </div>
      </div>

      {/* Refresh + count */}
      <div className="flex items-center justify-between shrink-0">
        <span className="text-xs text-white/40">{tasks.length} tasks</span>
        <button
          onClick={refresh}
          className="text-xs text-white/40 hover:text-white/70 transition-colors"
        >
          ↻ refresh
        </button>
      </div>

      {/* List */}
      <div className="flex-1 overflow-y-auto space-y-1.5 min-h-0">
        {tasks.length === 0 && (
          <div className="text-white/20 text-xs text-center pt-6">No tasks yet</div>
        )}
        {tasks.map(task => (
          <div
            key={task.task_id}
            className="bg-[#1a1a1a] border border-[#2a2a2a] rounded-lg p-2.5 text-xs animate-fade-in"
          >
            <div className="flex items-start justify-between gap-2 mb-1">
              <span className="text-white/60 font-mono">{task.task_id}</span>
              <span className={`px-1.5 py-0.5 rounded text-xs font-medium ${STATUS_COLOR[task.status] ?? 'text-white/50'}`}>
                {task.status}
              </span>
            </div>
            <div className="flex items-center gap-2 text-white/40">
              <span className="px-1.5 py-0.5 bg-white/10 rounded text-white/70">{task.capability}</span>
              <span className="truncate">{task.input}</span>
            </div>
            {task.assigned_to && (
              <div className="mt-1 text-white/30">→ {task.assigned_to}</div>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
