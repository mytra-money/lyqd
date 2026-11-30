<script setup>
/**
 * DocType-style picker for LYQD Payment Category (CRM Link pattern).
 * Combobox shows category_name; v-model is the Link docname for insert/save.
 */
import { computed, ref, watch } from 'vue'
import { Button, Combobox } from 'frappe-ui'
import { fetchPaymentCategoryOptions } from '@/utils/paymentCategories'
import CreatePaymentCategoryDialog from '@/components/CreatePaymentCategoryDialog.vue'

const props = defineProps({
  company: { type: String, default: '' },
  /** Outflow | Inflow | Setoff — filters allow_* flags */
  cashEffect: { type: String, default: 'Outflow' },
  label: { type: String, default: 'Category' },
  placeholder: { type: String, default: 'Select category' },
  disabled: { type: Boolean, default: false },
  size: { type: String, default: 'sm' },
})

const model = defineModel({ type: String, default: '' })
const emit = defineEmits(['change', 'created'])

/** Only company categories for the current cash effect — never seed all defaults. */
const options = ref([])
const loading = ref(false)
const showCreate = ref(false)
const createSeed = ref('')

const comboboxOptions = computed(() => options.value)

function labelFor(linkOrLabel) {
  const want = (linkOrLabel || '').trim()
  if (!want) return ''
  const hit = (options.value || []).find(
    (o) => o.value === want || o.label === want,
  )
  return hit?.label || ''
}

function coerceToAllowed(preferred) {
  const list = options.value || []
  if (!list.length) return preferred || ''
  const want = (preferred || '').trim()
  if (want && list.some((o) => o.value === want)) return want
  if (want) {
    const lower = want.toLowerCase()
    const byLabel = list.find((o) => String(o.label).toLowerCase() === lower)
    if (byLabel) return byLabel.value
    // Autoname Company-Label (seed alias Vendor → …-Vendor while label is Vendor Invoice)
    const bySuffix = list.find((o) => {
      const v = String(o.value)
      return v.endsWith(`-${want}`) || v.toLowerCase().endsWith(`-${lower}`)
    })
    if (bySuffix) return bySuffix.value
    const starts = list.find((o) => String(o.label).toLowerCase().startsWith(lower))
    if (starts) return starts.value
    const includes = list.find((o) => String(o.label).toLowerCase().includes(lower))
    if (includes) return includes.value
  }
  const other = list.find((o) => o.label === 'Other')
  return other?.value || list[0]?.value || ''
}

function applyCoerced(preferred) {
  const next = coerceToAllowed(preferred)
  if (next !== (model.value || '')) {
    model.value = next
    emit('change', next, labelFor(next))
  } else if (!model.value && next) {
    model.value = next
  }
}

async function reload() {
  if (!props.company) {
    options.value = []
    return
  }
  loading.value = true
  try {
    const opts = await fetchPaymentCategoryOptions(props.company, props.cashEffect)
    options.value = opts || []
    applyCoerced(model.value)
  } catch {
    options.value = []
  } finally {
    loading.value = false
  }
}

watch(
  () => [props.company, props.cashEffect],
  () => reload(),
  { immediate: true },
)

// When accept/edit sets a label or stale Link before options load, coerce to Link
watch(
  () => model.value,
  (val) => {
    if (loading.value || !(options.value || []).length) return
    const coerced = coerceToAllowed(val)
    if (coerced && coerced !== val) {
      model.value = coerced
      emit('change', coerced, labelFor(coerced))
    }
  },
)

function onModelUpdate(val) {
  const next = val == null ? '' : String(val)
  model.value = next
  emit('change', next, labelFor(next))
}

function openCreate(query) {
  const fromQuery = (query || '').trim()
  createSeed.value = fromQuery || labelFor(model.value) || ''
  showCreate.value = true
}

function onCreated(row) {
  const linkName = row?.name
  const label = row?.category_name
  if (!linkName) return
  if (!options.value.some((o) => o.value === linkName)) {
    options.value = [{ label: label || linkName, value: linkName }, ...options.value]
  }
  model.value = linkName
  emit('change', linkName, label || labelFor(linkName))
  emit('created', row)
  reload()
}

defineExpose({ reload, labelFor })
</script>

<template>
  <div class="space-y-1.5">
    <Combobox
      :model-value="model || null"
      :options="comboboxOptions"
      :label="label"
      :placeholder="placeholder"
      :disabled="disabled"
      :size="size"
      :loading="loading"
      variant="subtle"
      empty-text="No categories"
      @update:model-value="onModelUpdate"
    >
      <template #footer="{ query, close }">
        <div class="flex flex-col gap-0.5 border-t border-outline-gray-1 p-1">
          <Button
            variant="ghost"
            class="w-full !justify-start"
            label="Create new"
            icon-left="lucide-plus"
            @click="
              () => {
                close?.()
                openCreate(query)
              }
            "
          />
          <Button
            v-if="model"
            variant="ghost"
            class="w-full !justify-start"
            label="Clear"
            icon-left="lucide-x"
            @click="
              () => {
                onModelUpdate('')
                close?.()
              }
            "
          />
        </div>
      </template>
    </Combobox>

    <CreatePaymentCategoryDialog
      v-model="showCreate"
      :company="company"
      :cash-effect="cashEffect"
      :seed-name="createSeed"
      @created="onCreated"
    />
  </div>
</template>
