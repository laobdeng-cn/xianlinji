<script setup lang="ts">
import { computed } from 'vue'
const props = withDefaults(defineProps<{ name: string; size?: number }>(), { size: 20 })
const paths: Record<string, string[]> = {
  plus: ['M12 5v14', 'M5 12h14'],
  close: ['m6 6 12 12', 'M18 6 6 18'],
  image: ['M3 4h18v16H3z', 'M8 10h.01', 'm3 17 5-4 4 3 4-5 5 6'],
  grid: ['M3 3h8v8H3z', 'M13 3h8v8h-8z', 'M3 13h8v8H3z', 'M13 13h8v8h-8z'],
  bag: ['M4 8h16l-1.4 13H5.4z', 'M9 9V6a3 3 0 0 1 6 0v3'],
  package: ['m12 2 9 5-9 5-9-5 9-5z', 'M3 7v10l9 5 9-5V7', 'M12 12v10'],
  store: ['M3 9 5 3h14l2 6', 'M4 9v12h16V9', 'M9 21v-8h6v8', 'M3 9c0 3 4 4 6 1 2 3 4 3 6 0 2 3 6 2 6-1'],
  chart: ['M3 3v18h18', 'M7 16v-5', 'M12 16V7', 'M17 16v-9'],
  users: ['M16 20v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2', 'M9 10a4 4 0 1 0 0-8 4 4 0 0 0 0 8', 'M22 20v-2a4 4 0 0 0-3-3.87'],
  truck: ['M10 17H2V5h13v12', 'M15 9h4l3 4v4h-2', 'M7 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4', 'M18 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4'],
  tag: ['M12 2H3v9l10 10a2 2 0 0 0 3 0l5-5a2 2 0 0 0 0-3L12 2z', 'M7.5 7.5h.01'],
  wallet: ['M20 8V5a2 2 0 0 0-2-2H5a3 3 0 0 0-3 3v12a3 3 0 0 0 3 3h15V8H5a3 3 0 0 1 0-6', 'M16 14h2'],
  search: ['M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16', 'm21 21-4.3-4.3'],
  chevron: ['m9 18 6-6-6-6'],
  arrow: ['M5 12h14', 'm13 6 6 6-6 6'],
  refresh: ['M20 11a8 8 0 0 0-14-5L3 9', 'M3 3v6h6', 'M4 13a8 8 0 0 0 14 5l3-3', 'M21 21v-6h-6'],
  leaf: ['M20 4C9 4 4 9 4 16a4 4 0 0 0 4 4c7 0 12-5 12-16Z', 'M4 20c3-5 7-8 12-11'],
  info: ['M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20', 'M12 11v6', 'M12 7h.01'],
  location: ['M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z', 'M12 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4'],
  check: ['m20 6-11 11-5-5'],
  menu: ['M4 6h16', 'M4 12h16', 'M4 18h16'],
  sparkle: ['m12 3 1.6 5.4L19 10l-5.4 1.6L12 17l-1.6-5.4L5 10l5.4-1.6z', 'M19 17v4', 'M17 19h4'],
  video: ['M4 7h10v10H4z', 'm14 10 6-3v10l-6-3'],
  shield: ['M12 22s7-3.5 7-9V5l-7-3-7 3v8c0 5.5 7 9 7 9Z', 'm9 12 2 2 4-4'],
  logout: ['M10 4H4v16h6', 'M9 12h11', 'm16 8 4 4-4 4'],
  clock: ['M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20', 'M12 6v6l4 2'],
  home: ['M3 10.5 12 3l9 7.5', 'M5 9.5V20a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V9.5', 'M9 21v-6h6v6'],
  basket: ['M5 10h14l-1.5 9.5a1.5 1.5 0 0 1-1.48 1.25H7.98A1.5 1.5 0 0 1 6.5 19.5L5 10Z', 'M8.5 10 11 4.5', 'M15.5 10 13 4.5', 'M9.5 14.5h5'],
  headset: ['M4 13a8 8 0 0 1 16 0', 'M4 13v4a2 2 0 0 0 2 2h1v-6H6a2 2 0 0 0-2 2Z', 'M20 13v4a2 2 0 0 1-2 2h-1v-6h1a2 2 0 0 1 2 2Z', 'M18 19a3 3 0 0 1-3 3h-2'],
  warning: ['M12 3.5 21 19a1.5 1.5 0 0 1-1.3 2.25H4.3A1.5 1.5 0 0 1 3 19L12 3.5Z', 'M12 9.5v4.5', 'M12 17h.01'],
  bolt: ['M13 2 4.5 13H12l-1 9 8.5-11H12l1-9Z'],
  download: ['M12 4v11', 'm7.5 10.5 4.5 4.5 4.5-4.5', 'M4 19h16'],
  award: ['M12 15a6 6 0 1 0 0-12 6 6 0 0 0 0 12Z', 'M8.5 14.2 7 22l5-2.5L17 22l-1.5-7.8'],
  receipt: ['M4 3v18l2-1.5L8 21l2-1.5L12 21l2-1.5L16 21l2-1.5L20 21V3l-2 1.5L16 3l-2 1.5L12 3l-2 1.5L8 3 6 4.5 4 3Z', 'M8 9h8', 'M8 13h6'],
  star: ['m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3 6.4 20.2l1.1-6.2L3 9.6l6.2-.9L12 3Z'],
  megaphone: ['m3 11 14-5v12L3 13v-2Z', 'M17 9a3 3 0 0 1 0 6', 'M7 13.5 8.5 19a1.5 1.5 0 0 0 2.8-.6L10.3 14'],
  ticket: ['M3 9a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v1.5a1.5 1.5 0 0 0 0 3V15a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-1.5a1.5 1.5 0 0 0 0-3V9Z', 'M13 7v10'],
  fileText: ['M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z', 'M14 2v6h6', 'M8 13h8', 'M8 17h6'],
}
const segments = computed(() => paths[props.name] ?? paths.grid ?? [])
</script>
<template>
  <svg :width="size" :height="size" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path v-for="(segment, index) in segments" :key="index" :d="segment" />
  </svg>
</template>
