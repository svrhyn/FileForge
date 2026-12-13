import { useEffect, useRef, useState } from 'react'
import { request } from './api'
import type { Job, Options } from './api'

const TERMINAL_STATES = ['completed', 'failed', 'cancelled']

export function useJob() {
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState('')
  const [sending, setSending] = useState(false)
  const submitting = useRef<AbortController | null>(null)
  const busy = sending || Boolean(job && !TERMINAL_STATES.includes(job.status))

  useEffect(() => () => submitting.current?.abort(), [])

  useEffect(() => {
    if (!job || TERMINAL_STATES.includes(job.status)) return
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      request<Job>('/api/jobs/' + job.id, { signal: controller.signal }).then(setJob).catch(problem => {
        if (controller.signal.aborted) return
        setError(problem.message)
        setJob(previous => previous ? { ...previous, status: 'failed', stage: 'Status unavailable' } : previous)
      })
    }, 650)
    return () => { clearTimeout(timer); controller.abort() }
  }, [job])

  async function start(tool: string, options: Options, files: File[] = [], watermark?: File | null) {
    if (submitting.current) return
    const controller = new AbortController()
    submitting.current = controller
    setSending(true)
    setError('')
    setJob(null)

    const data = new FormData()
    data.append('tool', tool)
    data.append('options', JSON.stringify(options))
    files.forEach(file => data.append('files', file))
    if (watermark) data.append('watermark', watermark)

    try {
      setJob(await request<Job>('/api/jobs', { method: 'POST', body: data, signal: controller.signal }))
    } catch (problem) {
      if (!controller.signal.aborted) {
        setError(problem instanceof Error ? problem.message : 'Upload failed.')
      }
    } finally {
      submitting.current = null
      setSending(false)
    }
  }

  async function cancel() {
    if (submitting.current) { submitting.current.abort(); return }
    if (!job) return
    try {
      setJob(await request<Job>('/api/jobs/' + job.id, { method: 'DELETE' }))
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : 'Could not cancel.')
    }
  }

  function reset() {
    setJob(null)
    setError('')
  }

  return { job, error, sending, busy, start, cancel, reset }
}
