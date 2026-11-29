let worker
let nextId = 0
const pending = new Map()

export function browserRequest(path, body) {
  if (!worker) {
    worker = new Worker(new URL('./demo.worker.js', import.meta.url))
    worker.onmessage = ({ data: { id, data, error } }) => {
      const request = pending.get(id)
      if (!request) return
      pending.delete(id)
      if (error) request.reject(new Error(error))
      else request.resolve(data)
    }
    worker.onerror = () => {
      for (const request of pending.values()) request.reject(new Error('The hosted simulator stopped. Refresh to restart it.'))
      pending.clear()
      worker.terminate()
      worker = undefined
    }
  }
  const id = nextId++
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject })
    worker.postMessage({ id, path, body })
  })
}
