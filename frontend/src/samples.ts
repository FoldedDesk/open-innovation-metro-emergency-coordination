import normal from '../../docs/examples/normal.response.json' with { type: 'json' }
import conflict from '../../docs/examples/conflict.response.json' with { type: 'json' }
import incomplete from '../../docs/examples/incomplete.response.json' with { type: 'json' }
import base from '../../docs/examples/normal.request.json' with { type: 'json' }
import different from '../../docs/examples/conflict.request.json' with { type: 'json' }
import missing from '../../docs/examples/incomplete.request.json' with { type: 'json' }
import catalog from '../../docs/examples/replay.json' with { type: 'json' }
import type { Assessment, Result } from './types/contract'

type Sample = { label: string; input: Assessment; result: Result }

export const basics = [
  { label: '三域确认', input: base, result: normal },
  { label: '数据缺失', input: missing, result: incomplete },
  { label: '区间冲突', input: different, result: conflict },
] as Sample[]

export const samples = [...basics, ...catalog] as Sample[]

// Both selectors share the same indices, even if the catalog is reordered.
export const groups = new Map<string, number[]>()
catalog.forEach(({ group }, i) => {
  const indices = groups.get(group) ?? []
  indices.push(basics.length + i)
  groups.set(group, indices)
})

function id(prefix: string) {
  return prefix + '-' + crypto.randomUUID().replaceAll('-', '').slice(0, 16).toUpperCase()
}

function iso8(time: number) {
  return new Date(time + 8 * 3600_000).toISOString().slice(0, 19) + '+08:00'
}

export function prepare(input: Assessment, current?: Result) {
  const body = structuredClone(input)
  const time = Math.max(Date.now(), current ? Date.parse(current.snapshot_at) + 1000 : 0)
  const passenger = body.inputs.passenger
  if (passenger) {
    const age = Date.parse(body.snapshot_at) - Date.parse(passenger.observed_at)
    passenger.observed_at = iso8(time - age)
  }
  body.event_id = current?.event_id || id('EVT')
  body.run_id = id('RUN')
  body.snapshot_at = iso8(time)
  return body
}
