import assert from 'node:assert/strict'
import { test } from 'node:test'
import { nextTick, ref } from 'vue'
import { api, ServiceError } from '../src/api/index.ts'
import { basics, groups, prepare, samples } from '../src/samples.ts'
import { useAuditSelection, useWorkspace } from '../src/workspace.ts'
import sequence from '../../docs/examples/sequence.json' with { type: 'json' }

const [normal, incomplete, conflict] = samples
const event = normal.input.event_id
const body = JSON.stringify(normal.input)

test('分组选项与基础入口合计覆盖全部样例且无重复', () => {
  const indices = [...groups.values()].flat()
  assert.equal(basics.length, 3)
  assert.equal(indices.length, 30)
  assert.equal(groups.size, 5)
  assert.deepEqual(indices.toSorted((a, b) => a - b), samples.slice(basics.length).map((_, i) => basics.length + i))
  assert.equal(new Set(samples.map(s => s.label)).size, samples.length)
  for (const sample of samples) {
    assert.equal(sample.result.event_id, sample.input.event_id)
    assert.equal(sample.result.run_id, sample.input.run_id)
  }
})

test('所有模拟快照各自生成新编号，保留客流观测时差、缺失记录和原始样例', () => {
  const before = structuredClone(samples)
  for (const sample of samples) {
    const current = { ...normal.result, snapshot_at: '2099-05-10T20:30:00+08:00' }
    const input = prepare(sample.input, current)
    assert.equal(input.event_id, current.event_id)
    assert.notEqual(input.run_id, prepare(sample.input, current).run_id)
    assert.notEqual(prepare(sample.input).event_id, current.event_id)
    assert.equal(input.snapshot_at, '2099-05-10T20:30:01+08:00')
    const age = data => data.inputs.passenger === null
      ? null : Date.parse(data.snapshot_at) - Date.parse(data.inputs.passenger.observed_at)
    assert.equal(age(input), age(sample.input))
  }
  assert.deepEqual(samples, before)
})

test('同事件六步测试以 GET 为准，旧请求重放与 409 均不覆盖第二版', async t => {
  const { event_id, steps } = sequence
  const ui = useWorkspace()
  const { result } = ui
  const queue = []
  const fetch = t.mock.method(globalThis, 'fetch', async () => queue.shift())
  const history = new Map()
  for (const { run_id, snapshot_at, observed_at, expect, base } of steps) {
    const sample = base === 'conflict.request.json' ? conflict : normal
    const input = structuredClone(sample.input)
    Object.assign(input, { event_id, run_id, snapshot_at })
    input.inputs.passenger.observed_at = observed_at
    if (expect.http_status === 200) {
      const response = structuredClone(sample.result)
      Object.assign(response, { event_id, run_id, snapshot_at })
      response.domains.passenger.facts.observed_at = observed_at
      if (response.situation.draft) response.situation.draft.version = expect.draft_version
      history.set(run_id, response)
      queue.push(Response.json(response))
    } else {
      queue.push(Response.json({ error: { message: '冲突' } }, { status: 409 }))
    }
    queue.push(Response.json(history.get(expect.current_run_id)))
    const request = ui.load(event_id, JSON.stringify(input))
    assert.equal(result.value, undefined)
    await request
    assert.equal(ui.error.value, '')
    const [submit, current] = fetch.mock.calls.slice(-2)
    assert.equal(submit.arguments[0], '/api/v1/assessments')
    assert.equal(submit.arguments[1].method, 'POST')
    assert.equal(current.arguments[0], '/api/v1/events/' + event_id + '/current')
    assert.equal(current.arguments[1].method, 'GET')
    assert.equal(result.value.run_id, expect.current_run_id)
    assert.equal(result.value.situation.draft?.version ?? null, expect.current_draft_version)
    if (expect.http_status === 409) assert.match(ui.notice.value, /409.*冲突/)
  }
})

test('前一事件的迟到响应不能替换新事件的待补充状态', async () => {
  const delayed = Promise.withResolvers()
  const ui = useWorkspace({
    current: async id => id === event ? delayed.promise : incomplete.result,
  })
  const previous = ui.load(event)
  await ui.load(incomplete.input.event_id)
  delayed.resolve(normal.result)
  await previous
  assert.deepEqual(ui.result.value, incomplete.result)
  assert.equal(ui.result.value.situation.draft, null)
})

test('处理中 409 只轮询 GET，首次 404 和旧稿都隐藏，直到目标运行或更晚的快照', async () => {
  const target = { ...conflict.input, event_id: event, snapshot_at: '2026-01-15T09:31:00+08:00' }
  for (const [message, saved] of [
    ['该运行仍在处理中', { ...conflict.result, event_id: event, snapshot_at: target.snapshot_at }],
    ['该事件仍在处理中', { ...incomplete.result, event_id: event, snapshot_at: '2026-01-15T09:32:00+08:00' }],
  ]) {
    let submits = 0
    let reads = 0
    const ui = useWorkspace({
      async submit() { submits++; throw new ServiceError(409, message) },
      async current() {
        reads++
        if (reads === 1) throw new ServiceError(404, '尚未完成')
        if (reads === 2) return normal.result
        if (reads === 3) return { ...normal.result, snapshot_at: target.snapshot_at }
        return saved
      },
    }, async () => {
      assert.equal(ui.result.value, undefined)
      assert.equal(ui.busy.value, true)
    })
    await ui.load(event, JSON.stringify(target))
    assert.equal(submits, 1)
    assert.equal(reads, 4)
    assert.equal(ui.error.value, '')
    assert.deepEqual(ui.result.value, saved)
    assert.equal(ui.result.value.situation.draft, null)
  }
})

test('处理中 409 查询次数有上限，未确认时不展示旧稿', async () => {
  let reads = 0
  const ui = useWorkspace({
    async submit() { throw new ServiceError(409, '该事件仍在处理中') },
    async current() { reads++; return normal.result },
  }, async () => {})
  await ui.load(event, JSON.stringify({ ...normal.input, run_id: 'RUN-NEW' }))
  assert.equal(reads, 18)
  assert.match(ui.error.value, /草稿已隐藏/)
  assert.equal(ui.result.value, undefined)
  assert.equal(ui.busy.value, false)
})

test('停止等待保留运行编号和原文，原样重试后忽略旧响应', async () => {
  const late = Promise.withResolvers()
  const requests = []
  const ui = useWorkspace({
    submit(text) {
      requests.push(text)
      return requests.length === 1 ? late.promise : normal.result
    },
    current: async () => normal.result,
  })
  const first = ui.load(event, body)
  ui.stop()
  assert.equal(ui.busy.value, false)
  assert.match(ui.notice.value, /RUN-001/)
  assert.equal(ui.lastBody.value, body)
  await ui.retry()
  late.resolve(incomplete.result)
  await first
  assert.deepEqual(requests, [body, body])
  assert.deepEqual(ui.result.value, normal.result)
})

test('422 保留自定义报文等待修改，禁止直接重试', async () => {
  const invalid = body.replace('320', '777').replace('medium', 'bad')
  let submits = 0
  const ui = useWorkspace({
    async submit() { submits++; throw new ServiceError(422, 'inputs.passenger.pressure') },
  })
  await ui.load(event, invalid)
  await ui.retry()
  assert.equal(submits, 1)
  assert.equal(ui.needsEdit.value, true)
  assert.equal(ui.lastBody.value, invalid)
  ui.clear()
  assert.equal(ui.needsEdit.value, false)
})

test('审计抽屉跟进研判结果，手工输入后不再覆盖历史查询', async () => {
  const initial = ref('')
  const audit = useAuditSelection(() => initial.value)
  initial.value = 'RUN-001'
  await nextTick()
  assert.equal(audit.run.value.key, 'RUN-001')
  assert.equal(audit.input.value, 'RUN-001')
  audit.input.value = 'RUN-HISTORY'
  audit.edit()
  audit.run.value = { key: audit.input.value }
  initial.value = 'RUN-002'
  await nextTick()
  assert.equal(audit.run.value.key, 'RUN-HISTORY')
  assert.equal(audit.input.value, 'RUN-HISTORY')
})

test('请求未能确认时隐藏草稿，重试沿用完整原文', async t => {
  const ui = useWorkspace()
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json(normal.result))
  fetch.mock.mockImplementationOnce(async () => { throw new Error('network') })
  await ui.load(event, body)
  assert.match(ui.error.value, /无法连接/)
  assert.equal(ui.result.value, undefined)
  await ui.retry()
  assert.equal(fetch.mock.calls[1].arguments[1].body, body)
  assert.deepEqual(ui.result.value, normal.result)
})

test('请求失败显示 HTTP 状态和错误字段，不回退到样例', async t => {
  const ui = useWorkspace()
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json(normal.result))
  for (const status of [404, 422, 503]) {
    await ui.load(event)
    assert.ok(ui.result.value)
    const error = { path: 'inputs.passenger.pressure', message: '不支持该值' }
    fetch.mock.mockImplementationOnce(async () => Response.json({ error }, { status }))
    await ui.load(event, status === 404 ? undefined : body)
    assert.equal(ui.result.value, undefined)
    assert.match(ui.error.value, new RegExp('HTTP ' + status))
    if (status === 422) assert.match(ui.error.value, /不支持该值.*inputs.passenger.pressure/)
    if (status === 503) assert.match(ui.error.value, /服务暂不可用/)
  }
})

test('运行编号不匹配、缺失证据、草稿来源异常或待会商夹带草稿时拒绝展示', async t => {
  const ui = useWorkspace()
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json(normal.result))
  for (const change of [
    r => { r.run_id = 'OTHER' },
    r => { r.domains.operations.evidence_ids = [] },
    r => { r.situation.draft.sources = ['equipment'] },
    r => { r.situation.status = 'needs_consultation' },
  ]) {
    const forged = structuredClone(normal.result)
    change(forged)
    fetch.mock.mockImplementationOnce(async () => Response.json(forged))
    await ui.load(event, body)
    assert.equal(ui.result.value, undefined)
    assert.ok(ui.error.value)
  }
})

test('审计按运行编号查询并拒绝混入其他运行的记录', async t => {
  const records = [{ run_id: 'RUN-001', agent: 'operations' }]
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json(records))
  const { signal } = new AbortController()
  assert.deepEqual(await api.audit('RUN-001', signal), records)
  assert.equal(fetch.mock.calls[0].arguments[0], '/api/v1/runs/RUN-001/audit')
  await assert.rejects(api.audit('RUN-002', signal), /运行编号不一致/)
})
