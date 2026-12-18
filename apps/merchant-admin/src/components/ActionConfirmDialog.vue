<script setup lang="ts">
import { onBeforeUnmount, ref, useId } from 'vue'

interface Confirmation {
  title: string
  description: string
  action: string
  destructive?: boolean
}

const titleId = useId()
const descriptionId = useId()
const dialog = ref<HTMLDialogElement | null>(null)
const prompt = ref<Confirmation>()
let resolveConfirmation: ((accepted: boolean) => void) | undefined

function ask(confirmation: Confirmation): Promise<boolean> {
  const element = dialog.value
  if (!element || resolveConfirmation) return Promise.resolve(false)
  prompt.value = confirmation
  element.returnValue = ''
  return new Promise(resolve => {
    resolveConfirmation = resolve
    element.showModal()
  })
}

function finish(confirmed: boolean) {
  const resolve = resolveConfirmation
  resolveConfirmation = undefined
  resolve?.(confirmed)
}

onBeforeUnmount(() => finish(false))
defineExpose({ ask })
</script>

<template>
  <dialog ref="dialog" class="confirm-dialog" :aria-labelledby="titleId" :aria-describedby="descriptionId"
    @close="finish(dialog?.returnValue === 'confirm')">
    <form method="dialog">
      <h2 :id="titleId">{{ prompt?.title }}</h2>
      <p :id="descriptionId">{{ prompt?.description }}</p>
      <footer>
        <button type="submit" value="cancel" class="outline-button" autofocus>取消</button>
        <button type="submit" value="confirm" class="primary-button" :class="{ destructive: prompt?.destructive }">{{ prompt?.action }}</button>
      </footer>
    </form>
  </dialog>
</template>

<style scoped>
.confirm-dialog {
  width:min(420px, calc(100% - 32px));
  border:1px solid var(--border);
  color:var(--ink);
  background:#fff;
  border-radius:16px;
  padding:22px;
}
.confirm-dialog::backdrop { background:#1415198c; }
h2 { margin:0; font-size:19px; }
p { font-size:14px; color:#666666; line-height:1.7; margin:12px 0 20px; }
footer { display:flex; flex-wrap:wrap; gap:9px; justify-content:flex-end; }
.confirm-dialog .destructive { background:var(--danger, #dc2430); border-color:var(--danger, #dc2430); }
</style>
