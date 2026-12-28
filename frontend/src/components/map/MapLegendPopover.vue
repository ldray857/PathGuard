<script setup lang="ts">
import { BookOpen, X } from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'

const store = usePathGuardStore()
</script>

<template>
  <section
    class="apple-glass-strong w-[min(88vw,288px)] rounded-3xl p-4"
    role="dialog"
    aria-label="地图符号图例"
  >
    <div class="flex items-center justify-between gap-2 pb-3 border-b border-pg-border/80">
      <div class="flex items-center gap-2">
        <div class="flex h-8 w-8 items-center justify-center rounded-xl bg-zju-50 text-zju-800">
          <BookOpen class="h-4 w-4" aria-hidden="true" />
        </div>
        <h3 class="text-sm font-bold text-pg-ink">地图图例</h3>
      </div>
      <button
        type="button"
        class="apple-press flex h-8 w-8 items-center justify-center rounded-full text-pg-ink-subtle hover:bg-pg-muted hover:text-pg-ink"
        aria-label="关闭图例"
        @click="store.closeMapPopover()"
      >
        <X class="h-4 w-4" aria-hidden="true" />
      </button>
    </div>

    <ul class="mt-3 space-y-2.5 text-xs text-pg-ink-muted">
      <li class="flex items-center gap-2.5">
        <span class="inline-block h-3 w-4 shrink-0 rounded border-2 border-zju-800 bg-zju-500/25" />
        <span>习惯走廊 (EPSG:4549 缓冲区)</span>
      </li>
      <li class="flex items-center gap-2.5">
        <span class="inline-block h-3 w-4 shrink-0 rounded-full border border-dashed border-slate-500 bg-slate-200/30" />
        <span>传统 615m 圆形围栏对照</span>
      </li>
      <li class="flex items-center gap-2.5">
        <span class="inline-block h-3 w-4 shrink-0 rounded border-2 border-red-600 bg-red-500/30" />
        <span>临水禁入区 (进入直触三级)</span>
      </li>
      <li class="flex items-center gap-2.5">
        <span class="inline-block h-1.5 w-4 shrink-0 rounded-full bg-sky-600" />
        <span>参考步道 (ST_ClosestPoint)</span>
      </li>
      <li class="flex items-center gap-2.5">
        <span class="inline-block h-3 w-3 shrink-0 rounded-full bg-emerald-600 ring-2 ring-emerald-200" />
        <span>常去地点与 25m 容忍圈</span>
      </li>
      <li class="border-t border-pg-border/70 pt-2.5">
        <div class="mb-1.5 text-[11px] font-semibold text-pg-ink">轨迹点质量分级</div>
        <div class="flex flex-wrap items-center gap-3 text-[11px]">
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
