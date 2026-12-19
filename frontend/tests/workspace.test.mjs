import assert from 'node:assert/strict'
import { test } from 'node:test'
import { api } from '../src/api/index.ts'
import { prepare, samples } from '../src/samples.ts'
import { useWorkspace } from '../src/workspace.ts'
import sequence from '../../docs/examples/sequence.json' with { type: 'json' }

const [normal, incomplete, conflict] = samples
const event = normal.input.event_id
const body = JSON.stringify(normal.input)

test('三份模拟快照各自生成新编号，保留客运数据延迟且不改写样例', () => {
  const before = structuredClone(samples)
  for (const sample of samples) {
    const current = { ...normal.result, snapshot_at: '2099-05-10T20:30:00+08:00' }
    const input = prepare(sample.input, current)
    assert.equal(input.event_id, current.event_id)
    assert.notEqual(input.run_id, prepare(sample.input, current).run_id)
    assert.notEqual(prepare(sample.input).event_id, current.event_id)
    assert.equal(input.snapshot_at, '2099-05-10T20:30:01+08:00')
    const age = data => Date.parse(data.snapshot_at) - Date.parse(data.inputs.passenger.observed_at)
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
