import { useEffect, useRef, useState } from 'react'

export function useWebSocket() {
  const [snapshot, setSnapshot] = useState(null)
  const [connected, setConnected] = useState(false)
  const wsRef = useRef(null)

  useEffect(() => {
    const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const url = `${protocol}://${window.location.host}/ws`

    function connect() {
      const ws = new WebSocket(url)
      wsRef.current = ws

      ws.onopen = () => setConnected(true)
      ws.onclose = () => {
        setConnected(false)
        setTimeout(connect, 3000) // 断线重连
      }
      ws.onmessage = (e) => {
        try {
          setSnapshot(JSON.parse(e.data))
        } catch {}
      }
    }

    connect()
    return () => wsRef.current?.close()
  }, [])

  return { snapshot, connected }
}
