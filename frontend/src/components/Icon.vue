<script setup lang="ts">
const paths = {
  history: 'M3 11a9 9 0 1 1 2.2 7M3 5v6h6M12 7v5l3 2',
  edit: 'M12 4H4v16h16v-8M10 11l8-8 3 3-8 8-4 1z',
  close: 'M6 6l12 12M6 18 18 6',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6',
  reload: 'M3 10a9 9 0 0 1 16-4l2 3M21 4v5h-5 M21 14a9 9 0 0 1-16 4l-2-3 M3 20v-5h5',
  train: 'M5 5q0-3 7-3t7 3v10q0 3-3 3H8q-3 0-3-3z M5 11h14 M5 6h14 M12 6v5 M8 14h1 M15 14h1 M8 18l-3 4 M16 18l3 4 M7 21h10',
  people: 'M13 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M2 20v-1q0-4 7-4t7 4v1M16 5a3.4 3.4 0 0 1 0 6.6 M18 15q4 .3 4 4v1',
  gear: 'M15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0 M10 2h4l.6 2.8 2.4 1.4 2.8-.7 2 3.5-2 2v2l2 2-2 3.5-2.8-.7-2.4 1.4L14 22h-4l-.6-2.8L7 17.8l-2.8.7-2-3.5 2-2v-2l-2-2 2-3.5 2.8.7 2.4-1.4Z',
  node: 'M5 8a2 2 0 1 1 0-4 2 2 0 0 1 0 4 M19 20a2 2 0 1 1 0-4 2 2 0 0 1 0 4 M7 6h10a3 3 0 0 1 0 6H7a3 3 0 0 0 0 6h10',
  shield: 'M12 2q4.5 3 8.5 3 1 13-8.5 17Q2.5 18 3.5 5q4 0 8.5-3z M8.5 12l2.5 2.5 5-5',
  local: 'M3 5h18v12H3z M12 17v4 M8 21h8',
  api: 'M7 9l-2 2a5 5 0 0 0 7 7l3-3M17 15l2-2a5 5 0 0 0-7-7L9 9M9 15l6-6',
  code: 'M6 6l-5 6 5 6 M18 6l5 6-5 6 M14 4l-4 16',
  info: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5 M12 8v.2',
  lock: 'M5 10h14v11H5z M8 10V7a4 4 0 1 1 8 0v3 M12 14v3',
}
defineProps<{ name: keyof typeof paths }>()
</script>

<template>
  <svg class="icon" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor"
    stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path :d="paths[name]"/>
  </svg>
</template>
