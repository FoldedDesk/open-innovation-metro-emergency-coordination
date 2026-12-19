import type { AuditRecord, ErrorBody, Result } from '../types/contract.ts'

export class ServiceError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

const errors: Record<number, string> = {
  404: '未找到对应的事件或运行记录',
  409: '编号冲突、快照过期或该事件正在处理中',
  422: '请检查请求字段与数据格式',
  503: '服务暂不可用，请稍后重试',
}

async function request(path: string, signal: AbortSignal, body?: string): Promise<unknown> {
  // Two consecutive agent stages may each take 15s.
  const timeout = AbortSignal.timeout(body ? 45000 : 12000)
  let response: Response
  let data: unknown
  try {
    response = await fetch('/api/v1' + path, {
      method: body ? 'POST' : 'GET',
      body,
      headers: body ? { 'Content-Type': 'application/json' } : {},
      signal: AbortSignal.any([signal, timeout]),
      cache: 'no-store',
    })
    data = await response.json().catch(() => null)
  } catch {
    throw new Error(timeout.aborted ? '请求超时，请核对当前快照或原样重试。' : '无法连接研判服务，请检查后端。')
  }
  if (!response.ok) {
    const { status } = response
    const err = (data as ErrorBody | null)?.error
    const detail = status === 503 ? errors[503] : err?.message || errors[status] || '请确认后端已在 8000 端口启动'
    throw new ServiceError(status, 'HTTP ' + status + ' · ' + detail + (err?.path ? ' (' + err.path + ')' : ''))
  }
  return data
}

function readResult(data: unknown, event: string): Result {
  const result = data as Result | null
  const summary = result?.situation
  const domains = result?.domains
  if (!result || !summary || !domains || result.event_id !== event ||
      result.schema_version !== '1.0' || !['model', 'replay'].includes(result.mode) ||
      typeof result.run_id !== 'string' || !Number.isFinite(Date.parse(result.snapshot_at)) ||
      !['ready', 'incomplete', 'needs_consultation'].includes(summary.status)) {
    throw new Error('服务返回的事件或格式不匹配，请重新查询。')
  }
  const pending = {
    operations: 'pending_collection',
    passenger: 'pending_verification',
    equipment: 'pending_investigation',
  }
  for (const key of Object.keys(pending) as Array<keyof typeof pending>) {
    const domain = domains[key]
    if (!domain || !Array.isArray(domain.evidence_ids) || typeof domain.summary !== 'string' ||
        (domain.status === 'confirmed'
          ? !domain.facts || !domain.evidence_ids.length
          : domain.status !== pending[key] || domain.facts !== null || summary.status === 'ready')) {
      throw new Error('专业结论不完整，已隐藏研判结果。')
    }
  }
  const operations = domains.operations.facts
  if (operations && !Array.isArray(operations.affected_sections)) {
    throw new Error('行车影响范围不完整。')
  }
  if (summary.status === 'ready') {
    const draft = summary.draft
    if (!['DEMO_1', 'DEMO_2', 'DEMO_3'].includes(summary.response_level) ||
        typeof draft?.text !== 'string' || !draft.text.trim() || !Number.isInteger(draft.version) ||
        draft.version < 1 || !Array.isArray(draft.sources) ||
        draft.sources.length !== 1 || draft.sources[0] !== 'operations') {
      throw new Error('口径内容、来源或版本异常，已隐藏研判结果。')
    }
  } else if (summary.draft !== null || summary.response_level !== null) {
    throw new Error('待处理状态不能包含级别或草稿，已隐藏研判结果。')
  }
  return result
}

export const api = {
  async submit(body: string, signal: AbortSignal) {
    const input = JSON.parse(body)
    const data = await request('/assessments', signal, body)
    const result = readResult(data, input.event_id)
    if (result.run_id !== input.run_id || result.snapshot_at !== input.snapshot_at) {
      throw new Error('提交与返回的运行编号或时点不一致。')
    }
    return result
  },

  async current(event: string, signal: AbortSignal) {
    const data = await request('/events/' + encodeURIComponent(event) + '/current', signal)
    return readResult(data, event)
  },

  async audit(run: string, signal: AbortSignal): Promise<AuditRecord[]> {
    const data = await request('/runs/' + encodeURIComponent(run) + '/audit', signal)
    if (!Array.isArray(data) || data.some(record => record?.run_id !== run)) {
      throw new Error('审计记录与运行编号不一致。')
    }
    return data
  },
}
