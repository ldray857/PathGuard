<script setup lang="ts">
import {
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogOverlay,
  AlertDialogPortal,
  AlertDialogRoot,
  AlertDialogTitle,
  AlertDialogTrigger
} from 'reka-ui'

withDefaults(
  defineProps<{
    title: string
    description?: string
    confirmText?: string
    cancelText?: string
    tone?: 'primary' | 'danger' | 'success'
    open?: boolean
  }>(),
  {
    description: '',
    confirmText: '确认',
    cancelText: '取消',
    tone: 'primary',
    open: undefined
  }
)

const emit = defineEmits<{
  confirm: []
  'update:open': [value: boolean]
}>()
</script>

<template>
  <AlertDialogRoot
    :open="open"
    @update:open="(v) => emit('update:open', v)"
  >
    <AlertDialogTrigger v-if="$slots.trigger" as-child>
      <slot name="trigger" />
    </AlertDialogTrigger>

    <AlertDialogPortal>
      <AlertDialogOverlay
        class="pg-overlay-anim fixed inset-0 z-[1000] bg-pg-ink/30 backdrop-blur-[2px]"
      />
      <AlertDialogContent
        class="pg-dialog-anim fixed left-1/2 top-1/2 z-[1010] w-[min(92vw,360px)] -translate-x-1/2 -translate-y-1/2 rounded-2xl border border-pg-border-strong bg-white p-5 shadow-apple-lg"
      >
        <AlertDialogTitle class="text-[15px] font-semibold text-pg-ink">
          {{ title }}
        </AlertDialogTitle>
        <AlertDialogDescription
          v-if="description"
          class="mt-1.5 text-[14px] leading-relaxed text-pg-ink-muted"
        >
          {{ description }}
        </AlertDialogDescription>

        <div class="mt-4 flex items-center justify-end gap-2">
          <AlertDialogCancel
            class="apple-press inline-flex h-8 items-center justify-center rounded-lg border border-pg-border-strong bg-white px-3.5 text-[14px] font-medium text-pg-ink-secondary hover:bg-pg-muted hover:text-pg-ink"
          >
            {{ cancelText }}
          </AlertDialogCancel>
          <AlertDialogAction
            class="apple-press inline-flex h-8 items-center justify-center rounded-lg px-3.5 text-[14px] font-semibold text-white"
            :class="
              tone === 'danger'
                ? 'bg-red-600 hover:bg-red-700'
                : 'bg-zju-800 hover:bg-zju-hover'
            "
            @click="emit('confirm')"
          >
            {{ confirmText }}
          </AlertDialogAction>
        </div>
      </AlertDialogContent>
    </AlertDialogPortal>
  </AlertDialogRoot>
</template>
