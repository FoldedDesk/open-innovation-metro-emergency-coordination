<script setup lang="ts">
import { computed, ref, useTemplateRef } from 'vue'
import Overview from './components/Overview.vue'
import Icon from './components/Icon.vue'
import AuditTrail from './components/AuditTrail.vue'
import ReplayOptions from './components/ReplayOptions.vue'
import { basics, prepare, samples } from './samples'
import { useWorkspace, validId } from './workspace'
import './style.css'

const backend = ref(false)
const selected = ref(0)
const sample = computed(() => samples[selected.value]!)
const { result, busy, error, notice, lastBody, needsEdit, load, clear, stop, retry } = useWorkspace()
const visible = computed(() => backend.value ? result.value : sample.value.result)
const mode = computed(() => !backend.value ? '本地样例' :
  result.value?.mode === 'model' ? '模型研判' : result.value?.mode === 'replay' ? '离线回放' : '后端联调')
const eventInput = ref('')
const modal = useTemplateRef('modal')
const drawer = ref<'研判报文' | '审计轨迹' | '提交研判' | ''>('')
const body = ref('')
const same = ref(false)
const invalid = ref('')

function open(title: typeof drawer.value) {
  drawer.value = title
  modal.value?.showModal()
}

function selectPreset() {
  body.value = JSON.stringify(prepare(sample.value.input, same.value ? result.value : undefined), null, 2)
  invalid.value = ''
}

function beginSubmit() {
  same.value = !!result.value
  if (needsEdit.value) {
    body.value = lastBody.value
    invalid.value = error.value
  } else {
    selectPreset()
  }
  open('提交研判')
}

function switchMode(toServer: boolean) {
  if (backend.value === toServer) return
  clear()
  eventInput.value = ''
  backend.value = toServer
}

function submit() {
  let input
  try {
    input = JSON.parse(body.value)
  } catch {
    invalid.value = '无法读取 JSON，请检查括号和引号。'
    return
  }
  if (typeof input?.event_id !== 'string' || !validId(input.event_id)) {
    invalid.value = '请输入大写字母开头的事件编号。'
    return
  }
  eventInput.value = input.event_id
  modal.value?.close()
  void load(input.event_id, body.value)
}

function query() {
  eventInput.value = eventInput.value.trim()
  void load(eventInput.value)
}
</script>

<template>
  <nav class="topbar">
    <div class="wrap line">
      <div class="brand"><img src="/metro.svg" alt=""/>城市轨交应急处置协同</div>
      <div class="segment" aria-label="数据来源">
        <button :aria-pressed="!backend" @click="switchMode(false)"><Icon name="local"/>本地样例</button>
        <button :aria-pressed="backend" @click="switchMode(true)"><Icon name="api"/>后端联调</button>
      </div>
    </div>
  </nav>

  <main class="wrap">
    <div class="title line">
      <h1>区间停车 <span>演练</span></h1>
      <div v-if="!backend" class="actions" aria-label="演练场景">
        <div class="segment scenarios">
          <button v-for="(preset, i) in basics" :key="i" :aria-pressed="i === selected" @click="selected = i">
            {{ preset.label }}
          </button>
        </div>
        <select v-model="selected" class="more" aria-label="更多场景" :class="{ active: selected >= basics.length }">
          <option v-if="selected < basics.length" disabled :value="selected">更多场景 · {{ samples.length - basics.length }} 组</option>
          <ReplayOptions/>
        </select>
      </div>
      <form v-else class="actions" @submit.prevent="query">
        <input v-model="eventInput" placeholder="输入事件编号" aria-label="查询事件编号" maxlength="64" required
               @input="clear()"/>
        <button class="secondary" :disabled="busy"><Icon name="search"/>查询</button>
        <button type="button" class="primary" :disabled="busy" @click="beginSubmit"><Icon name="edit"/>提交研判</button>
        <button type="button" class="secondary" @click="open('审计轨迹')"><Icon name="history"/>审计轨迹</button>
      </form>
    </div>

    <div v-if="backend && (notice || error)" class="alert" role="alert">
      <Icon name="info"/>{{ error || notice }}
      <button v-if="needsEdit" class="text-link" @click="beginSubmit"><Icon name="edit"/>修改后提交</button>
      <button v-else-if="lastBody && !busy && !result" class="text-link" @click="retry"><Icon name="reload"/>原样重试</button>
    </div>
    <template v-if="visible">
      <div class="metadata">
        <span class="origin" aria-live="polite">{{ mode }}</span>
        <span>事件编号 <code>{{ visible.event_id }}</code></span>
        <span>态势时点 <code>{{ visible.snapshot_at.slice(0,19).replace('T',' ') }}</code></span>
        <span>运行编号 <code>{{ visible.run_id }}</code></span>
        <button class="text-link" @click="open('研判报文')"><Icon name="code"/>查看报文</button>
      </div>
      <Overview :result="visible"/>
    </template>
    <section v-else class="panel empty" role="status">
      <Icon :name="busy ? 'reload' : 'api'"/>
      <h2>{{ busy ? '正在核对研判结果…' : error ? '未获取当前快照' : '连接研判服务' }}</h2>
      <p v-if="busy">正在等待最新快照。当前草稿已隐藏。</p>
      <p v-else-if="needsEdit">已保留原始请求。请修改标出的字段后重新提交。</p>
      <p v-else>可提交一份模拟快照，或用已有事件编号查询后端最新结果。</p>
      <button v-if="busy" class="secondary" @click="stop">停止等待</button>
      <button v-else-if="!needsEdit" class="primary" @click="beginSubmit"><Icon name="edit"/>准备模拟快照</button>
    </section>
    <footer class="page-footer line">
      <span><Icon name="shield"/>仅供演练 · 行车指令与广播由授权岗位执行</span>
      <code>CASE 45</code>
    </footer>
  </main>

  <dialog ref="modal" aria-labelledby="panel-title" @close="drawer = ''">
    <header class="line">
      <h2 id="panel-title">{{ drawer }}</h2>
      <button class="close" aria-label="关闭" @click="modal?.close()"><Icon name="close"/></button>
    </header>
    <div class="drawer">
      <AuditTrail v-if="drawer === '审计轨迹'" :initial="result?.run_id || ''" :pending="busy"/>
      <form v-if="drawer === '提交研判'" @submit.prevent="submit">
        <div class="actions">
          <select v-model="selected" aria-label="请求样例" @change="selectPreset">
            <optgroup label="基础样例">
              <option v-for="(preset, i) in basics" :key="i" :value="i">{{ preset.label }}</option>
            </optgroup>
            <ReplayOptions/>
          </select>
          <label v-if="result"><input type="checkbox" v-model="same" @change="selectPreset"/>沿用当前事件</label>
          <button type="button" class="text-link" @click="selectPreset"><Icon name="reload"/>重新生成</button>
        </div>
        <p>切换样例会重置编辑内容。仅可提交虚构数据，请勿填写真实运营信息。</p>
        <textarea v-model="body" spellcheck="false" aria-label="研判请求 JSON" @input="invalid = ''"/>
        <p v-if="invalid" role="alert">{{ invalid }}</p>
        <button class="primary" type="submit">提交研判</button>
      </form>
      <template v-if="drawer === '研判报文' && visible">
        <p>{{ mode }} · 当前快照</p>
        <pre>{{ JSON.stringify(visible, null, 2) }}</pre>
        <details v-if="!backend || lastBody">
          <summary>{{ backend ? '最近一次提交' : '样例请求' }}</summary>
          <pre>{{ backend ? lastBody : JSON.stringify(sample.input, null, 2) }}</pre>
        </details>
      </template>
    </div>
  </dialog>
</template>
