<script setup lang="ts">
import { ref, watch } from 'vue'
import { api } from '../api'
import { errorMessage, useAuditSelection, validId } from '../workspace'
import type { AuditRecord } from '../types/contract'

const props = defineProps<{ initial: string; pending: boolean }>()
const agents: Record<string, string> = {
  operations: '行车',
  passenger: '客运',
  equipment: '设备',
  situation: '态势与口径',
  audit: '审计',
}
const layers: Record<string, string> = {
  dispatch: '委托派发',
  domain: '专业结论',
  situation: '综合研判',
  version: '版本登记',
}
const source = { agent: '实际模块', replay_stand_in: '回放替身', unavailable: '模块未执行' }
const { input, run, manual, edit } = useAuditSelection(() => props.initial)
const busy = ref(false)
const records = ref<AuditRecord[]>([])
const error = ref('')

watch(run, async ({ key }, _, cleanup) => {
  error.value = ''
  records.value = []
  busy.value = false
  if (!key) return
  if (!validId(key)) {
    error.value = '请输入有效运行编号。'
    return
  }
  const controller = new AbortController()
  cleanup(() => controller.abort())
  busy.value = true
  try {
    const data = await api.audit(key, controller.signal)
    if (!controller.signal.aborted) records.value = data
  } catch (issue) {
    if (!controller.signal.aborted) error.value = errorMessage(issue)
  } finally {
    if (!controller.signal.aborted) busy.value = false
  }
}, { immediate: true })
</script>

<template>
  <form class="actions" @submit.prevent="run = { key: input.trim() }">
    <input aria-label="运行编号" v-model="input" required maxlength="64" placeholder="输入运行编号" @input="edit"/>
    <button class="primary">查询</button>
  </form>
  <p v-if="pending && !manual">正在等待研判完成，随后自动加载审计记录。</p>
  <p v-else-if="busy">加载审计记录中…</p>
  <p v-else-if="error" role="alert">{{ error }}</p>
  <p v-else-if="!records.length">暂无审计记录</p>
  <details v-for="(item, i) in records" :key="i">
    <summary>
      <code>{{ String(i + 1).padStart(2, '0') }}</code>
      <b>{{ agents[item.agent] ?? item.agent }} · {{ layers[item.layer] ?? item.layer }}</b>
      <small v-if="item.implementation"> · {{ source[item.implementation] }}</small>
      <small v-if="item.attempt_id && (item.attempt_id > 1 || item.committed === false)">
        · 第 {{ item.attempt_id }} 次{{ item.committed === false ? '（未提交）' : '（已提交）' }}
      </small>
      <small v-if="item.error_code" class="status warn">{{ item.error_code }}</small>
      <span>{{ item.recorded_at }}</span>
    </summary>
    <p>{{ item.decision }}</p>
    <pre>{{ JSON.stringify(item, null, 2) }}</pre>
  </details>
</template>
