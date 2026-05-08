import { useEffect, useRef, useState, useCallback } from 'react'

export type AgentStatus = 'running' | 'degraded' | 'evicted'

export interface AgentHealth {
  agent_id: string
  status: AgentStatus
  health_score: number
  context_used: number
  context_budget: number
  error_count: number
  task_count: number
  last_confidence: number
  capabilities: string[]
  instructions: string
  created_at: number
  last_active: number
}

export interface MeshEvent {
  type: string
  data: unknown
  timestamp: number
  seq: number   // monotonically increasing, used as stable React key
}

export interface MeshState {
  agents: Record<string, AgentHealth>
  events: MeshEvent[]
  connected: boolean
  reconnecting: boolean
}

const WS_URL = 'ws://localhost:8000/ws'
const MAX_EVENTS = 200
const RECONNECT_DELAY_MS = 2000

export function useMeshSocket() {
  const [state, setState] = useState<MeshState>({
    agents: {},
    events: [],
    connected: false,
    reconnecting: false,
  })

  const wsRef = useRef<WebSocket | null>(null)
  const reconnectTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const mountedRef = useRef(true)
  const seqRef = useRef(0)

  const connect = useCallback(() => {
    if (!mountedRef.current) return

    setState(s => ({ ...s, reconnecting: true }))

    const ws = new WebSocket(WS_URL)
    wsRef.current = ws

    ws.onopen = () => {
      if (!mountedRef.current) return
      setState(s => ({ ...s, connected: true, reconnecting: false }))
      // Keep-alive ping every 20s
      const pingId = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) ws.send('ping')
      }, 20_000)
      ;(ws as any)._pingId = pingId
    }

    ws.onmessage = (e: MessageEvent) => {
      if (!mountedRef.current) return
      let event: { type: string; data: unknown }
      try {
        event = JSON.parse(e.data as string)
      } catch {
        return
      }

      const meshEvent: MeshEvent = {
        ...event,
        timestamp: Date.now(),
        seq: ++seqRef.current,
      }

      setState(s => {
        const agents = { ...s.agents }

        switch (event.type) {
          case 'mesh_snapshot': {
            const snap = event.data as Record<string, AgentHealth>
            return {
              ...s,
              agents: snap,
              events: [meshEvent, ...s.events].slice(0, MAX_EVENTS),
            }
          }
          case 'agent_spawned': {
            const agent = event.data as AgentHealth
            agents[agent.agent_id] = agent
            break
          }
          case 'agent_evicted': {
            const { agent_id } = event.data as { agent_id: string }
            delete agents[agent_id]
            break
          }
          case 'health_update': {
            const agent = event.data as AgentHealth
            if (agents[agent.agent_id]) {
              agents[agent.agent_id] = { ...agents[agent.agent_id], ...agent }
            }
            break
          }
          case 'task_rerouted': {
            const { to } = event.data as { task_id: string; to: string }
            if (agents[to]) {
              agents[to] = { ...agents[to] }
            }
            break
          }
          default:
            break
        }

        return {
          ...s,
          agents,
          events: [meshEvent, ...s.events].slice(0, MAX_EVENTS),
        }
      })
    }

    ws.onclose = () => {
      if (!mountedRef.current) return
      clearInterval((ws as any)._pingId)
      setState(s => ({ ...s, connected: false }))
      reconnectTimer.current = setTimeout(connect, RECONNECT_DELAY_MS)
    }

    ws.onerror = () => {
      ws.close()
    }
  }, [])

  useEffect(() => {
    mountedRef.current = true
    connect()
    return () => {
      mountedRef.current = false
      wsRef.current?.close()
      if (reconnectTimer.current) clearTimeout(reconnectTimer.current)
    }
  }, [connect])

  return state
}
