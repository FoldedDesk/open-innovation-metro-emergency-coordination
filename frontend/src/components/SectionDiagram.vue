<script setup lang="ts">
import type { Result } from '../types/contract'
import Icon from './Icon.vue'
defineProps<{ operations: Result['domains']['operations'] }>()
</script>

<template>
  <section class="diagram" aria-labelledby="map-label">
    <header class="line">
      <h2 id="map-label"><Icon name="node"/>行车区间示意</h2>
      <span class="rail-key" :class="{ pending: !operations.facts }">{{ operations.facts ? '受影响区间' : '区间待采集' }}</span>
    </header>
    <svg class="map" viewBox="0 0 760 186" aria-hidden="true">
      <defs>
        <pattern id="steps" width="13" height="14" patternUnits="userSpaceOnUse">
          <path d="M1 0v14" stroke="#81b1c5" stroke-width="3"/>
        </pattern>
        <pattern id="windows" width="12" height="7" patternUnits="userSpaceOnUse">
          <rect width="9" height="7" rx="2" fill="#143b4a"/>
        </pattern>
        <linearGradient id="train" x1="0" x2="0" y1="0" y2="1">
          <stop stop-color="#edf9ff"/><stop offset="1" stop-color="#a7c6d3"/>
        </linearGradient>
        <linearGradient id="glow">
          <stop stop-color="#ffbb56" stop-opacity="0"/>
          <stop offset=".5" stop-color="#ffbb56" stop-opacity=".19"/>
          <stop offset="1" stop-color="#ffbb56" stop-opacity="0"/>
        </linearGradient>
        <g id="car">
          <rect width="58" height="20" rx="2" fill="url(#train)"/>
          <rect x="3" y="4" width="52" height="7" rx="1" fill="url(#windows)"/>
          <path d="M0 14h58" stroke="#059994" stroke-width="3"/>
          <path d="M4 21h11m28 0h11" stroke="#7492a1" stroke-width="3"/>
        </g>
      </defs>

      <!-- Abstract, unlabelled parallel tracks. Only the highlighted section carries incident data. -->
      <g stroke="#558899" fill="none" stroke-width="2" opacity=".45">
        <path d="M-40 15H85q12 0 22 10l75 75q10 10 22 10 M125 110q20 0 30 10l36 36q10 10 26 10h54"/>
        <path d="M800 175H642q-12 0-22-10l-45-45q-10-10-22-10 M602 110q20 0 30-10l52-52q10-10 26-10h90"/>
        <path d="M-30 27H78q10 0 20 10l61 61q12 12 24 12 M800 187H635q-12 0-22-10l-56-56q-11-11-22-11"/>
      </g>
      <g fill="#123444" stroke="#497084" stroke-width="2">
        <circle cx="54" cy="15" r="5"/><circle cx="271" cy="166" r="5"/>
        <circle cx="714" cy="38" r="5"/><circle cx="661" cy="175" r="5"/>
      </g>
      <rect x="0" y="102" width="760" height="16" fill="url(#steps)" opacity=".45"/>
      <path d="M-40 105h840 M-40 115h840" stroke="#6c97a7" stroke-width="3"/>
      <g v-if="operations.facts">
        <rect x="182" y="58" width="396" height="80" fill="url(#glow)"/>
        <path d="M193 110h374" stroke="#ffb444" stroke-width="24" opacity=".09"/>
        <path d="M193 105h374M193 115h374" stroke="#ffbd62" stroke-width="3"/>
        <g v-for="x in [193,567]" :key="x">
          <circle :cx="x" cy="110" r="19" fill="#ffbf56" opacity=".16"/>
          <circle :cx="x" cy="110" r="11" fill="#153447" stroke="#f7b348" stroke-width="4"/>
          <circle :cx="x" cy="110" r="5" fill="white"/>
        </g>
        <g transform="translate(277,77)">
          <path d="M57 20h93q4-1 4-7V3q-1-3-5-3H57q-6 0-11 4l-9 8q-5 6 3 8Z" fill="#243f4d"/>
          <use href="#car" x="72"/>
          <g v-for="direction in [-1,1]" :key="direction"
            :transform="direction === -1 ? 'translate(202,0) scale(-1,1)' : ''">
            <path d="M69 0v20H5q-7-1-3-7l9-10q3-3 9-3z" fill="url(#train)"/>
            <path d="M7 10l6-6q2-1 5-1h6v7z" fill="#173749"/>
            <rect x="28" y="4" width="38" height="7" rx="1" fill="url(#windows)"/>
            <path d="M3 14h66" stroke="#069894" stroke-width="3"/>
            <path d="M12 21h11m30 0h11" stroke="#7492a1" stroke-width="3"/>
          </g>
        </g>
        <path d="M380 53v18" stroke="#ffc067" stroke-width="2" stroke-dasharray="3 3"/>
        <rect x="291" y="12" width="178" height="39" rx="7" fill="#ffbd62"/>
        <text x="380" y="38" fill="#142939" font-size="19" text-anchor="middle" font-weight="700">
          {{ operations.facts.section_id }} 停车
        </text>
      </g>
      <g v-else>
        <text x="380" y="77" fill="#b8d4e1" font-size="20" text-anchor="middle">等待行车记录</text>
      </g>
    </svg>
    <footer>
      <span>行车影响范围</span>
      <strong>{{ operations.facts?.affected_sections.join(' · ') || '待采集' }}</strong>
    </footer>
  </section>
</template>
