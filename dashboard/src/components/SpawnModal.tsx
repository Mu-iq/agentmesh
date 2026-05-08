import { useState } from 'react'

interface Props {
  onClose: () => void
  onSpawn: (caps: string[], instructions: string) => Promise<void>
}

const PRESET_CAPS = [
  'summarise', 'search', 'classify', 'extract',
  'fact_check', 'translate', 'code', 'analyse',
  'research', 'merge', 'synthesise', 'review',
]

export default function SpawnModal({ onClose, onSpawn }: Props) {
  const [selected, setSelected] = useState<string[]>([])
  const [custom, setCustom] = useState('')
  const [instructions, setInstructions] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const toggle = (cap: string) => {
    setSelected(prev =>
      prev.includes(cap) ? prev.filter(c => c !== cap) : [...prev, cap]
    )
  }

  const addCustom = () => {
    const cap = custom.trim().toLowerCase().replace(/\s+/g, '_')
    if (cap && !selected.includes(cap)) setSelected(prev => [...prev, cap])
    setCustom('')
  }

  const submit = async () => {
    if (selected.length === 0) { setError('Pick at least one capability'); return }
    setLoading(true)
    setError('')
    try {
      await onSpawn(selected, instructions)
      onClose()
    } catch (e) {
      setError(String(e))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      {/* Backdrop */}
      <div className="absolute inset-0 bg-black/70 backdrop-blur-sm" onClick={onClose} />

      {/* Modal */}
      <div className="relative bg-[#141414] border border-[#2a2a2a] rounded-2xl w-full max-w-md p-6 shadow-2xl animate-fade-in">
        <div className="flex items-center justify-between mb-5">
          <div>
            <h2 className="text-sm font-bold text-white">Spawn Agent Pod</h2>
            <p className="text-xs text-white/40 mt-0.5">Pick capabilities and optional instructions</p>
          </div>
          <button onClick={onClose} className="text-white/30 hover:text-white text-xl leading-none transition-colors">×</button>
        </div>

        {/* Preset capabilities */}
        <div className="mb-4">
          <div className="text-xs text-white/40 uppercase tracking-wider mb-2">Capabilities</div>
          <div className="flex flex-wrap gap-1.5">
            {PRESET_CAPS.map(cap => (
              <button
                key={cap}
                onClick={() => toggle(cap)}
                className={`px-2.5 py-1 rounded-lg text-xs font-medium transition-all border ${
                  selected.includes(cap)
                    ? 'bg-violet-500/20 border-violet-500/60 text-violet-300'
                    : 'bg-white/5 border-white/10 text-white/50 hover:border-white/30 hover:text-white/80'
                }`}
              >
                {cap}
              </button>
            ))}
          </div>
        </div>

        {/* Custom capability */}
        <div className="flex gap-2 mb-4">
          <input
            type="text"
            placeholder="custom capability…"
            value={custom}
            onChange={e => setCustom(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && addCustom()}
            className="flex-1 bg-[#0f0f0f] border border-[#2a2a2a] rounded-lg px-3 py-1.5 text-xs text-white/80 placeholder:text-white/30 focus:outline-none focus:border-white/40"
          />
          <button
            onClick={addCustom}
            className="px-3 py-1.5 bg-white/10 hover:bg-white/15 rounded-lg text-xs text-white/70 transition-colors"
          >
            + Add
          </button>
        </div>

        {/* Selected preview */}
        {selected.length > 0 && (
          <div className="flex flex-wrap gap-1 mb-4 p-2.5 bg-white/5 rounded-lg border border-white/10">
            {selected.map(cap => (
              <span
                key={cap}
                onClick={() => toggle(cap)}
                className="px-2 py-0.5 rounded bg-violet-500/20 text-violet-300 text-xs cursor-pointer hover:bg-red-500/20 hover:text-red-300 transition-colors"
                title="click to remove"
              >
                {cap} ×
              </span>
            ))}
          </div>
        )}

        {/* Instructions */}
        <div className="mb-5">
          <div className="text-xs text-white/40 uppercase tracking-wider mb-2">Instructions <span className="normal-case text-white/25">(optional)</span></div>
          <textarea
            placeholder="e.g. Be concise. Focus on technical details."
            value={instructions}
            onChange={e => setInstructions(e.target.value)}
            rows={2}
            className="w-full bg-[#0f0f0f] border border-[#2a2a2a] rounded-lg px-3 py-2 text-xs text-white/80 placeholder:text-white/30 focus:outline-none focus:border-white/40 resize-none"
          />
        </div>

        {error && <p className="text-red-400 text-xs mb-3">{error}</p>}

        <div className="flex gap-2">
          <button onClick={onClose} className="flex-1 py-2 rounded-lg text-xs text-white/50 hover:text-white/80 bg-white/5 hover:bg-white/10 transition-colors">
            Cancel
          </button>
          <button
            onClick={submit}
            disabled={loading || selected.length === 0}
            className="flex-1 py-2 rounded-lg text-xs font-semibold bg-violet-600 hover:bg-violet-500 disabled:opacity-40 disabled:cursor-not-allowed text-white transition-colors"
          >
            {loading ? 'Spawning…' : `Spawn with ${selected.length} cap${selected.length !== 1 ? 's' : ''}`}
          </button>
        </div>
      </div>
    </div>
  )
}
