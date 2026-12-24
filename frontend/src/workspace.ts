import { ref, shallowRef, watch } from 'vue'
import { api, ServiceError } from './api/index.ts'
import type { Result } from './types/contract.ts'

export const validId = (value: string) => /^[A-Z][A-Z0-9_-]{0,63}$/.test(value)
export const errorMessage = (error: unknown) => error instanceof Error ? error.message : '请求失败'

// The audit drawer follows the assessment until someone edits its search field.
export function useAuditSelection(initial: () => string) {
  const input = ref(initial())
  const run = ref({ key: input.value })
  const manual = ref(false)
  watch(initial, key => {
    if (manual.value) return
    input.value = key
    run.value = { key }
  })
  function edit() {
    manual.value = true
    run.value = { key: '' }
  }
  return { input, run, manual, edit }
}

function pause(signal: AbortSignal) {
  return new Promise<void>(resolve => {
    function finish() {
      clearTimeout(timer)
      signal.removeEventListener('abort', finish)
      resolve()
    }
    const timer = setTimeout(finish, 2000)
    signal.addEventListener('abort', finish, { once: true })
  })
}

export function useWorkspace(service = api, wait = pause) {
  const result = shallowRef<Result>()
  const busy = ref(false)
  const error = ref('')
  const notice = ref('')
  const lastBody = ref('')
  const needsEdit = ref(false)
  let active: AbortController | undefined

  function clear() {
    active?.abort()
    active = undefined
    result.value = undefined
    lastBody.value = ''
    needsEdit.value = false
    busy.value = false
    error.value = ''
    notice.value = ''
  }

  function stop() {
    if (!busy.value) return
    active?.abort()
    busy.value = false
    notice.value = lastBody.value
      ? '已停止等待。后端可能仍在处理 ' + JSON.parse(lastBody.value).run_id + '，可原样重试。'
      : '已停止等待。'
  }

  // An in-flight 409 can coexist with a perfectly valid but outdated current draft.
  async function followPending(event: string, body: string, signal: AbortSignal) {
    const target = JSON.parse(body)
    const polling = AbortSignal.any([signal, AbortSignal.timeout(35000)])
    for (let i = 0; i < 18 && !polling.aborted; i++) {
      if (i) await wait(polling)
      if (polling.aborted) break
      try {
        const current = await service.current(event, polling)
        if (polling.aborted) break
        if (current.run_id === target.run_id ||
            Date.parse(current.snapshot_at) > Date.parse(target.snapshot_at)) return current
      } catch (issue) {
        if (polling.aborted) break
        // Until the first run commits there is no current snapshot.
        if (!(issue instanceof ServiceError && issue.status === 404)) throw issue
      }
    }
    throw new Error('尚未查到该运行或更新的快照，草稿已隐藏。请稍后原样重试。')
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
    let conflict = ''
    try {
      let original: Result | undefined
      if (body) {
        try {
          original = await service.submit(body, signal)
        } catch (issue) {
          if (signal.aborted) return
          if (!(issue instanceof ServiceError && issue.status === 409)) throw issue
          conflict = issue.message
          notice.value = conflict + '。正在核对当前快照。'
        }
      }
      if (signal.aborted) return
      // All 409 responses use CONFLICT. Only active runs need polling.
      const pending = /该(运行|事件)仍在处理中/.test(conflict)
      const current = pending && body
        ? await followPending(event, body, signal)
        : await service.current(event, signal)
      if (signal.aborted) return
      if (original && Date.parse(current.snapshot_at) < Date.parse(original.snapshot_at)) {
        throw new Error('未能核实最新时点，请刷新当前快照。')
      }
      if (pending) notice.value = '已核对当前快照，显示运行 ' + current.run_id + ' 的结果。'
      else if (conflict) notice.value = conflict + '。下方为当前已保存的快照。'
      if (original && original.run_id !== current.run_id) {
        notice.value = '本次返回 ' + original.run_id + '，下方显示当前运行 ' + current.run_id + ' 的结果。'
      }
      result.value = current
    } catch (issue) {
      if (!signal.aborted) {
        needsEdit.value = !!body && issue instanceof ServiceError && issue.status === 422
        error.value = (conflict ? conflict + '。' : '') + errorMessage(issue)
        notice.value = ''
      }
    } finally {
      if (!signal.aborted) busy.value = false
    }
  }

  function retry() {
    if (lastBody.value && !needsEdit.value && !busy.value) {
      return load(JSON.parse(lastBody.value).event_id, lastBody.value)
    }
  }

  return { result, busy, error, notice, lastBody, needsEdit, load, clear, stop, retry }
}
