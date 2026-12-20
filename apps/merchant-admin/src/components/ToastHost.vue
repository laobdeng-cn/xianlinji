<script setup lang="ts">
import { dismissToast, toastState } from '../utils/toast'
import AppIcon from './AppIcon.vue'
</script>

<template>
  <div class="toast-host" aria-live="polite" aria-atomic="false">
    <TransitionGroup name="toast-fade">
      <div v-for="item in toastState.items" :key="item.id" class="toast-card" :class="'toast-card--' + item.kind" role="status">
        <span class="toast-icon">
          <AppIcon :name="item.kind === 'error' ? 'warning' : item.kind === 'info' ? 'info' : 'check'" :size="16" />
        </span>
        <span class="toast-text">{{ item.message }}</span>
        <button type="button" class="toast-close" aria-label="关闭提示" @click="dismissToast(item.id)">×</button>
      </div>
    </TransitionGroup>
  </div>
</template>

<style scoped>
.toast-host {
  position: fixed;
  top: 72px;
  right: 22px;
  z-index: 200;
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-width: min(380px, calc(100vw - 24px));
  pointer-events: none;
}
.toast-card {
  pointer-events: auto;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 14px;
  border-radius: 12px;
  background: #ffffff;
  border: 1px solid var(--border, #ececf1);
  box-shadow: 0 10px 26px rgba(15, 23, 42, 0.12);
  font-size: 13px;
  font-weight: 600;
  color: var(--ink, #1a1a1a);
}
.toast-card--success { border-color: #bbf7d0; background: #f0fdf4; color: #166534; }
.toast-card--error { border-color: #fecdd3; background: #fff1f2; color: #b91c1c; }
.toast-card--info { border-color: #dbeafe; background: #eff6ff; color: #1d4ed8; }
.toast-icon { display: grid; place-items: center; flex: none; }
.toast-text { flex: 1; line-height: 1.4; }
.toast-close {
  border: 0;
  background: transparent;
  color: currentColor;
  opacity: 0.65;
  font-size: 17px;
  line-height: 1;
  cursor: pointer;
  padding: 0 2px;
}
.toast-close:hover { opacity: 1; }
.toast-fade-enter-active, .toast-fade-leave-active { transition: all 0.2s ease; }
.toast-fade-enter-from, .toast-fade-leave-to { opacity: 0; transform: translateY(-8px); }
</style>
