<script setup lang="ts">
import { BookOpen, X } from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'

const store = usePathGuardStore()
</script>

<template>
  <section
    class="apple-glass-strong w-[min(86vw,252px)] rounded-2xl p-3.5"
    role="dialog"
    aria-label="地图符号图例"
  >
    <div class="flex items-center justify-between gap-2 border-b border-pg-border/80 pb-2.5">
      <div class="flex items-center gap-2">
        <div class="flex h-7 w-7 items-center justify-center rounded-xl bg-zju-50 text-zju-800">
          <BookOpen class="h-3.5 w-3.5" aria-hidden="true" />
        </div>
        <h3 class="text-xs font-bold text-pg-ink">图例</h3>
      </div>
      <button
        type="button"
        class="apple-press flex h-7 w-7 items-center justify-center rounded-full text-pg-ink-subtle hover:bg-pg-muted hover:text-pg-ink"
        aria-label="关闭图例"
        @click="store.closeMapPopover()"
      >
        <X class="h-3.5 w-3.5" aria-hidden="true" />
      </button>
    </div>

    <ul class="mt-2.5 space-y-2 text-xs text-pg-ink-muted">
      <li class="flex items-center gap-2.5">
        <span class="inline-block h-3 w-4 shrink-0 rounded border-2 border-zju-800 bg-zju-500/25" />
        <span>习惯走廊</span>
      </li>
      <li class="flex items-center gap-2.5">
        <span class="inline-block h-3 w-4 shrink-0 rounded-full border border-dashed border-slate-500 bg-slate-200/30" />
        <span>圆形围栏</span>
      </li>
      <li class="flex items-center gap-2.5">
        <span class="inline-block h-3 w-4 shrink-0 rounded border-2 border-red-600 bg-red-500/30" />
        <span>禁入区 (L3)</span>
      </li>
      <li class="flex items-center gap-2.5">
        <span class="inline-block h-1.5 w-4 shrink-0 rounded-full bg-sky-600" />
        <span>参考步道</span>
      </li>
      <li class="flex items-center gap-2.5">
        <span class="inline-block h-3 w-3 shrink-0 rounded-full bg-emerald-600 ring-2 ring-emerald-200" />
        <span>常去地点</span>
      </li>
      <li class="border-t border-pg-border/70 pt-2">
        <div class="flex items-center justify-between text-[11px]">
          <span class="inline-flex items-center gap-1.5">
            <span class="inline-block h-2.5 w-2.5 rounded-full bg-zju-800" />
            有效
          </span>
          <span class="inline-flex items-center gap-1.5">
            <span class="inline-block h-2.5 w-2.5 rounded-full border border-dashed border-amber-600 bg-amber-100" />
            待核
          </span>
          <span class="inline-flex items-center gap-1.5">
            <span class="inline-block h-2.5 w-2.5 rotate-45 bg-violet-600" />
            漂移
          </span>
        </div>
      </li>
    </ul>
  </section>
</template>
