<script setup>
/**
 * Info tip for the “i” icon.
 * Laptop/desktop (fine pointer + hover): HoverCard.
 * Mobile/touch (no hover): Popover on tap.
 */
import { computed } from 'vue'
import { useMediaQuery } from '@vueuse/core'
import { HoverCard, Popover } from 'frappe-ui'

const props = defineProps({
  /** Popover side: top | right | bottom | left */
  side: { type: String, default: 'bottom' },
  /** Alignment along the side: start | center | end */
  align: { type: String, default: 'start' },
  leaveDelay: { type: Number, default: 120 },
  hoverDelay: { type: Number, default: 80 },
})

const canHover = useMediaQuery('(hover: hover) and (pointer: fine)')
const Overlay = computed(() => (canHover.value ? HoverCard : Popover))
const overlayBind = computed(() =>
  canHover.value
    ? {
        side: props.side,
        align: props.align,
        hoverDelay: props.hoverDelay,
        leaveDelay: props.leaveDelay,
      }
    : { side: props.side, align: props.align },
)
</script>

<template>
  <component :is="Overlay" v-bind="overlayBind">
    <template #trigger>
      <button
        type="button"
        class="inline-flex size-5 shrink-0 items-center justify-center rounded-full text-gray-400 hover:bg-gray-100 hover:text-gray-700 active:bg-gray-200 active:text-gray-800"
        aria-label="More details"
        @click.stop
      >
        <FeatherIcon name="info" class="h-3.5 w-3.5" />
      </button>
    </template>
    <template #default="{ close }">
      <slot :close="close" />
    </template>
  </component>
</template>
