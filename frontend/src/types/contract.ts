export interface Snapshot {
  schema_version: '1.0'
  event_id: string
  run_id: string
  snapshot_at: string
}

type AtSection = { section_id: string }
type Operations = AtSection & { affected_sections: string[] }
type Passenger = AtSection & {
  observed_at: string
  passenger_count: number
  pressure: 'low' | 'medium' | 'high'
}
type Equipment = AtSection & { device_id: string; alarm_code: string }
type Evidence<T> = (T & { evidence_id: string }) | null

export interface Assessment extends Snapshot {
  inputs: {
    operations: Evidence<Operations>
    passenger: Evidence<Passenger>
    equipment: Evidence<AtSection & { device_id: string | null; alarm_code: string | null }>
  }
}

type Conclusion<Facts, Pending> = {
  summary: string
  evidence_ids: string[]
} & ({ status: 'confirmed'; facts: Facts } | { status: Pending; facts: null })

export interface Result extends Snapshot {
  mode: 'replay' | 'model'
  domains: {
    operations: Conclusion<Operations, 'pending_collection'>
    passenger: Conclusion<Passenger, 'pending_verification'>
    equipment: Conclusion<Equipment, 'pending_investigation'>
  }
  situation: { summary: string } & (
    | {
        status: 'ready'
        response_level: 'DEMO_1' | 'DEMO_2' | 'DEMO_3'
        rule_id: 'R1' | 'R2' | 'R3'
        draft: { version: number; text: string; sources: ['operations'] }
      }
    | {
        status: 'incomplete' | 'needs_consultation'
        response_level: null
        rule_id: 'R_INCOMPLETE' | 'R_CONFLICT' | 'R_ERROR'
        draft: null
      }
  )
}

export interface AuditRecord {
  attempt_id?: number | null
  committed?: boolean | null
  event_id: string
  run_id: string
  snapshot_at: string
  recorded_at: string
  agent: string
  layer: string
  mode: Result['mode']
  implementation?: 'agent' | 'replay_stand_in' | 'unavailable'
  response_level: string | null
  draft_version: number | null
  decision: string
  rule_ids: string[]
  error_code: string | null
  input: unknown
  output: unknown
}

export interface ErrorBody {
  error: { code: string; message: string; path: string | null }
}
