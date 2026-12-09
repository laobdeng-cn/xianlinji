<template>
  <view class="title-fields">
    <view class="title-tabs" aria-label="抬头类型">
      <button
        v-for="option in options"
        :key="option.id"
        class="title-tab-btn"
        :class="{ selected: modelValue.kind === option.id }"
        :aria-pressed="modelValue.kind === option.id"
        :disabled="companyOnly && option.id === 'person'"
        @tap="update({ kind: option.id })"
      >
        {{ option.label }}
      </button>
    </view>
    <view class="invoice-field">
      <text class="invoice-field-label">
        {{ modelValue.kind === 'company' ? '企业名称' : '发票抬头' }} <text class="invoice-required">*</text>
      </text>
      <input
        class="invoice-input"
        :value="modelValue.name"
        maxlength="80"
        aria-label="发票抬头"
        :placeholder="modelValue.kind === 'company' ? '请输入企业名称' : '请输入抬头名称'"
        placeholder-style="color:#999999"
        @input="input('name', $event)"
      />
    </view>
    <view v-if="modelValue.kind === 'company'" class="invoice-field">
      <text class="invoice-field-label">
        纳税识别号 <text class="invoice-required">*</text>
      </text>
      <input
        class="invoice-input"
        :value="modelValue.taxId"
        maxlength="20"
        aria-label="纳税人识别号"
        placeholder="请输入纳税人识别号"
        placeholder-style="color:#999999"
        @input="input('taxId', $event)"
      />
    </view>
  </view>
</template>

<script setup lang="ts">
import type { InvoiceTitle } from '@/services/invoices-ui'

const props = defineProps<{ modelValue: InvoiceTitle; companyOnly?: boolean }>()
const emit = defineEmits<{ (event: 'update:modelValue', value: InvoiceTitle): void }>()
const options = [
  { id: 'person', label: '个人 / 非企业' },
  { id: 'company', label: '企业单位' },
] as const

function update(next: Partial<InvoiceTitle>) {
  emit('update:modelValue', { ...props.modelValue, ...next })
}

function input(field: 'name' | 'taxId', event: Event) {
  update({ [field]: (event as CustomEvent<{ value: string }>).detail.value })
}
</script>

<style scoped src="../pages/invoices/invoice.css"></style>
<style scoped>
.title-tabs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 4px;
  padding: 4px;
  border-radius: 999px;
  background: #f2f3f5;
}

.title-tab-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 36px;
  margin: 0;
  padding: 0 8px;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: #666666;
  font-size: 13px;
  font-weight: 600;
  line-height: 1;
}

.title-tab-btn::after {
  border: 0;
}

.title-tab-btn.selected {
  background: linear-gradient(100deg, #eb323f 0%, #d41c2b 100%);
  color: #ffffff;
  font-weight: 700;
}

.title-tab-btn[disabled] {
  color: #b4b4bc;
}
</style>
