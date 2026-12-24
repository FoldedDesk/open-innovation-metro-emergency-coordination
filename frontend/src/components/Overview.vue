<script setup lang="ts">
import { computed } from 'vue'
import type { Result } from '../types/contract'
import SectionDiagram from './SectionDiagram.vue'
import Icon from './Icon.vue'

const props = defineProps<{ result: Result }>()
const names = { operations: '行车', passenger: '客运', equipment: '设备' }
const icons = { operations: 'train', passenger: 'people', equipment: 'gear' } as const
const status = {
  confirmed: '已确认',
  pending_collection: '待采集',
  pending_verification: '待核实',
  pending_investigation: '待排查',
  ready: '已研判',
  incomplete: '待补充',
  needs_consultation: '待会商',
}
const situation = computed(() => props.result.situation)
const confirmed = computed(() => Object.values(props.result.domains).filter(r => r.status === 'confirmed').length)
</script>

<template>
  <div class="workspace">
    <div class="stack">
      <SectionDiagram :operations="result.domains.operations"/>
      <section class="panel domains">
        <header class="line">
          <h2>专业域研判</h2>
          <span class="fine"><b>{{ confirmed }} / 3</b> 已确认</span>
        </header>
        <article v-for="(title, key) in names" :key="key" class="domain">
          <div class="tile"><Icon :name="icons[key]"/></div>
          <div class="domain-info">
            <header>
              <h3>{{ title }}研判</h3>
              <span class="status" :class="{ warn: result.domains[key].status !== 'confirmed' }">
                {{ status[result.domains[key].status] }}
              </span>
              <small>证据 <code>{{ result.domains[key].evidence_ids.join(' · ') || '—' }}</code></small>
            </header>
            <p>{{ result.domains[key].summary }}</p>
          </div>
        </article>
      </section>
    </div>

    <div class="stack">
      <section class="panel situation">
        <header class="line">
          <h2>综合态势</h2>
          <span class="status" :class="{ warn: situation.status !== 'ready' }">
            {{ situation.rule_id === 'R_ERROR' ? '综合研判失败' : status[situation.status] }}
          </span>
        </header>
        <div class="level">
          <div>
            <span class="label">建议响应级别</span>
            <strong v-if="situation.status === 'ready'" :class="situation.response_level">
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <rect v-for="i in 3" :key="i" :x="(i - 1) * 8" :y="24 - i * 8" width="6" :height="i * 8"
                  rx="1" fill="currentColor" :opacity="i > Number(situation.response_level.slice(-1)) ? .18 : 1"/>
              </svg>
              {{ situation.response_level }}
            </strong>
            <strong v-else class="hold">暂缓分级</strong>
          </div>
          <div>
            <span class="label">命中规则</span>
            <code>{{ situation.rule_id }}</code>
          </div>
        </div>
        <p>{{ situation.summary }}</p>
      </section>
      <section class="panel draft">
        <header class="line">
          <h2>对外口径草稿</h2>
          <span v-if="situation.status === 'ready' && situation.draft" class="version">V{{ situation.draft.version }}</span>
        </header>
        <template v-if="situation.status === 'ready' && situation.draft">
          <blockquote>{{ situation.draft.text }}</blockquote>
          <p class="source">事实来源　行车研判 · {{ result.domains.operations.evidence_ids.join(' · ') }}</p>
          <div class="boundary"><Icon name="lock"/>演练草稿，待授权岗位审核</div>
        </template>
        <div v-else class="blocked">
          <Icon name="lock"/>
          <h3>暂无有效草稿</h3>
          <p v-if="situation.rule_id === 'R_ERROR'">三域已确认，综合研判未通过复核。请查看审计轨迹，使用新运行编号重新研判。</p>
          <p v-else-if="situation.status === 'needs_consultation'">请先会商确认事件区间。</p>
          <p v-else>请核实并补充研判所需的信息。</p>
        </div>
      </section>
    </div>
  </div>
</template>
