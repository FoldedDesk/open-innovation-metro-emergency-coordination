<script setup lang="ts">
import { groups, samples } from '../samples'
</script>

<template>
  <optgroup v-for="[name, indices] in groups" :key="name" :label="name">
    <option v-for="i in indices" :key="i" :value="i">{{ samples[i]!.label }}</option>
  </optgroup>
</template>
