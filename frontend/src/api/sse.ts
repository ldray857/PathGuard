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
  private generation = 0
  private handlers: SseHandlers

  constructor(handlers: SseHandlers) {
    this.handlers = handlers
  }

  connect(userId: number) {
    this.disconnect()
    this.manuallyClosed = false
    this.userId = userId
    this.retryCount = 0
    void this.open(this.generation)
  }

  private async open(gen: number) {
    if (this.manuallyClosed || this.userId === null || gen !== this.generation) return
    this.handlers.onStateChange(this.retryCount > 0 ? 'reconnecting' : 'connecting')

    const uid = this.userId
    try {
      await setupStream(uid)
    } catch {
      if (!this.manuallyClosed && this.userId === uid && gen === this.generation) {
        this.scheduleReconnect(gen)
      }
      return
    }
    if (this.manuallyClosed || this.userId !== uid || gen !== this.generation) return
    const url = `/api/stream?user_id=${encodeURIComponent(String(uid))}`
    const es = new EventSource(url)
    this.es = es

    es.onopen = () => {
      if (this.es !== es || gen !== this.generation) return
      this.retryCount = 0
      this.handlers.onStateChange('open')
    }

    const forward = (eventName: string) => (ev: MessageEvent) => {
      if (this.es !== es || gen !== this.generation || !ev.data) return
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
      if (this.es !== es || this.manuallyClosed || gen !== this.generation) return
      es.onopen = null
      es.onerror = null
      es.onmessage = null
      es.close()
      this.es = null
      this.scheduleReconnect(gen)
    }
  }

  private scheduleReconnect(gen: number) {
    if (this.manuallyClosed || gen !== this.generation) return
    if (this.retryTimer !== null) {
      window.clearTimeout(this.retryTimer)
      this.retryTimer = null
    }
    this.retryCount = Math.min(this.retryCount + 1, 10)
    const baseDelay = Math.min(1000 * Math.pow(1.6, this.retryCount - 1), 10000)
    const jitter = Math.floor(Math.random() * 250)
    const delay = Math.min(baseDelay + jitter, 10000)
    this.handlers.onStateChange('reconnecting')
    this.retryTimer = window.setTimeout(() => {
      this.retryTimer = null
      void this.open(gen)
    }, delay)
  }

  disconnect() {
    this.generation += 1
    this.manuallyClosed = true
    this.userId = null
    if (this.retryTimer !== null) {
      window.clearTimeout(this.retryTimer)
      this.retryTimer = null
    }
    if (this.es) {
      this.es.onopen = null
      this.es.onerror = null
      this.es.onmessage = null
      this.es.close()
      this.es = null
    }
    this.handlers.onStateChange('closed')
  }
}
