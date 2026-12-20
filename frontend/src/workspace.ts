import { ref, shallowRef } from 'vue'
import { api, ServiceError } from './api/index.ts'
import type { Result } from './types/contract.ts'

export const validId = (value: string) => /^[A-Z][A-Z0-9_-]{0,63}$/.test(value)
export const errorMessage = (error: unknown) => error instanceof Error ? error.message : '请求失败'

export function useWorkspace(service = api) {
  const result = shallowRef<Result>()
  const busy = ref(false)
  const error = ref('')
  const notice = ref('')
  const lastBody = ref('')
  let active: AbortController | undefined

  function clear() {
    active?.abort()
    active = undefined
    result.value = undefined
    lastBody.value = ''
    busy.value = false
    error.value = ''
    notice.value = ''
  }

  async function load(event: string, body?: string) {
    clear()
    if (!validId(event)) {
      error.value = '请使用大写字母开头的事件编号，如 EVT-045-001。'
      return
    }
    active = new AbortController()
    const { signal } = active
    busy.value = true
    lastBody.value = body || ''
    try {
      let original: Result | undefined
      if (body) {
        try {
          original = await service.submit(body, signal)
        } catch (issue) {
          if (signal.aborted) return
          if (!(issue instanceof ServiceError && issue.status === 409)) throw issue
          notice.value = issue.message + '。正在核对当前快照。'
        }
      }
      if (signal.aborted) return
      // A repeated POST can legitimately return a document from an older run.
      const current = await service.current(event, signal)
      if (signal.aborted) return
      if (original && Date.parse(current.snapshot_at) < Date.parse(original.snapshot_at)) {
        throw new Error('未能核实最新时点，请刷新当前快照。')
      }
      if (notice.value) notice.value = notice.value.replace('正在核对当前快照。', '下方为当前已保存的快照。')
      if (original && original.run_id !== current.run_id) {
        notice.value = '本次返回 ' + original.run_id + '，下方显示当前运行 ' + current.run_id + ' 的结果。'
      }
      result.value = current
    } catch (issue) {
      if (!signal.aborted) {
        error.value = notice.value.replace('正在核对当前快照。', '') + errorMessage(issue)
        notice.value = ''
      }
    } finally {
      if (!signal.aborted) busy.value = false
    }
  }

  function retry() {
    if (lastBody.value) return load(JSON.parse(lastBody.value).event_id, lastBody.value)
  }

  return { result, busy, error, notice, lastBody, load, clear, retry }
}
