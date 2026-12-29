import { setupStream } from './client'

export interface SseHandlers {
  onEvent: (eventName: string, payload: unknown) => void
  onStateChange: (state: 'connecting' | 'open' | 'reconnecting' | 'closed') => void
}

export class PathGuardSseClient {
  private es: EventSource | null = null
  private userId: number | null = null
  private retryCount = 0
  private retryTimer: number | null = null
  private manuallyClosed = false
  private handlers: SseHandlers

  constructor(handlers: SseHandlers) {
    this.handlers = handlers
  }

  connect(userId: number) {
    this.disconnect()
    this.manuallyClosed = false
    this.userId = userId
    this.retryCount = 0
    this.open()
  }

  private async open() {
    if (this.manuallyClosed || this.userId === null) return
    this.handlers.onStateChange(this.retryCount > 0 ? 'reconnecting' : 'connecting')

    const uid=this.userId
    try { await setupStream(uid) } catch {
      if (!this.manuallyClosed && this.userId===uid) this.scheduleReconnect()
      return
    }
    if(this.manuallyClosed || this.userId!==uid) return
    const url = `/api/stream?user_id=${encodeURIComponent(String(this.userId))}`
    const es = new EventSource(url)
    this.es = es

    es.onopen = () => {
      this.retryCount = 0
      this.handlers.onStateChange('open')
    }

    const forward = (eventName: string) => (ev: MessageEvent) => {
      if (this.es !== es || !ev.data) return
      try {
        const parsed = JSON.parse(ev.data)
        this.handlers.onEvent(eventName, parsed)
      } catch {
        this.handlers.onEvent(eventName, ev.data)
      }
    }

    es.addEventListener('tick', forward('tick'))
    es.addEventListener('alert', forward('alert'))
    es.addEventListener('task', forward('task'))
    es.addEventListener('status', forward('status'))
    es.onmessage = forward('message')

    es.onerror = () => {
      if (this.es !== es || this.manuallyClosed) return
      es.close()
      this.es = null
      this.scheduleReconnect()
    }
  }

  private scheduleReconnect() {
    if (this.retryTimer !== null) {
      window.clearTimeout(this.retryTimer)
      this.retryTimer = null
    }
    this.retryCount += 1
    const delay = Math.min(1000 * Math.pow(1.6, this.retryCount - 1), 10000)
    this.handlers.onStateChange('reconnecting')
    this.retryTimer = window.setTimeout(() => {
      this.retryTimer = null
      this.open()
    }, delay)
  }

  disconnect() {
    this.manuallyClosed = true
    if (this.retryTimer !== null) {
      window.clearTimeout(this.retryTimer)
      this.retryTimer = null
    }
    if (this.es) {
      this.es.close()
      this.es = null
    }
    this.handlers.onStateChange('closed')
  }
}
