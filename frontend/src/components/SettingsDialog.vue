<script setup lang="ts">
import {
  Database,
  Keyboard,
  RefreshCw,
  RotateCcw,
  Sliders,
  Sparkles,
  Users,
  X
} from 'lucide-vue-next'
import {
  DialogClose,
  DialogContent,
  DialogOverlay,
  DialogPortal,
  DialogRoot,
  DialogTitle,
  TabsContent,
  TabsList,
  TabsRoot,
  TabsTrigger
} from 'reka-ui'
import { usePathGuardStore } from '@/stores/pathguard'
import { usePreferencesStore } from '@/stores/preferences'
import { ROLE_META } from '@/utils/format'
import AppleSwitch from '@/components/ui/AppleSwitch.vue'
import AppleButton from '@/components/ui/AppleButton.vue'
import SegmentedControl, { type SegmentOption } from '@/components/ui/SegmentedControl.vue'

const store = usePathGuardStore()
const prefs = usePreferencesStore()

const speedOptions: SegmentOption<number>[] = [
  { value: 1, label: '1x' },
  { value: 5, label: '5x' },
  { value: 15, label: '15x' },
  { value: 30, label: '30x' },
  { value: 60, label: '60x' }
]

const shortcuts = [
  { key: 'Space', label: '播放或暂停轨迹回放' },
  { key: '← / →', label: '后退或前进一个定位点' },
  { key: 'Ctrl + I', label: '展开或收起右侧边栏' },
  { key: 'Ctrl + ,', label: '打开系统设置' },
  { key: 'Esc', label: '关闭当前弹层或对话框' }
]

function toggleAccountLogin(userId: number, checked: boolean) {
  if (checked) {
    prefs.ensureLoggedIn(userId)
  } else {
    if (userId === store.currentUserId) return
    prefs.signOutUser(userId)
  }
}
</script>

<template>
  <DialogRoot v-model:open="prefs.settingsOpen">
    <DialogPortal>
      <DialogOverlay
        class="pg-overlay-anim fixed inset-0 z-[900] bg-slate-900/25 backdrop-blur-[2px]"
      />
      <DialogContent
        class="pg-dialog-anim fixed left-1/2 top-1/2 z-[910] flex max-h-[82vh] w-[min(92vw,480px)] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl"
      >
        <!-- Header -->
        <div class="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <DialogTitle class="text-sm font-bold text-slate-900">系统设置</DialogTitle>
          <DialogClose
            class="apple-press flex h-8 w-8 items-center justify-center rounded-lg text-slate-400 hover:bg-slate-100 hover:text-slate-700"
            aria-label="关闭设置"
          >
            <X class="h-4 w-4" aria-hidden="true" />
          </DialogClose>
        </div>

        <!-- Tabs -->
        <TabsRoot v-model="prefs.settingsTab" class="flex min-h-0 flex-1 flex-col">
          <div class="border-b border-slate-200 px-5">
            <TabsList class="grid grid-cols-4 gap-1 text-xs">
              <TabsTrigger
                value="display"
                class="inline-flex h-10 items-center justify-center gap-1.5 border-b-2 border-transparent font-medium text-slate-500 transition-colors hover:text-slate-900 data-[state=active]:border-zju-800 data-[state=active]:font-semibold data-[state=active]:text-zju-800"
              >
                <Sparkles class="h-3.5 w-3.5" aria-hidden="true" />
                <span>界面</span>
              </TabsTrigger>
              <TabsTrigger
                value="playback"
                class="inline-flex h-10 items-center justify-center gap-1.5 border-b-2 border-transparent font-medium text-slate-500 transition-colors hover:text-slate-900 data-[state=active]:border-zju-800 data-[state=active]:font-semibold data-[state=active]:text-zju-800"
              >
                <Sliders class="h-3.5 w-3.5" aria-hidden="true" />
                <span>回放</span>
              </TabsTrigger>
              <TabsTrigger
                value="accounts"
                class="inline-flex h-10 items-center justify-center gap-1.5 border-b-2 border-transparent font-medium text-slate-500 transition-colors hover:text-slate-900 data-[state=active]:border-zju-800 data-[state=active]:font-semibold data-[state=active]:text-zju-800"
              >
                <Users class="h-3.5 w-3.5" aria-hidden="true" />
                <span>账号</span>
              </TabsTrigger>
              <TabsTrigger
                value="shortcuts"
                class="inline-flex h-10 items-center justify-center gap-1.5 border-b-2 border-transparent font-medium text-slate-500 transition-colors hover:text-slate-900 data-[state=active]:border-zju-800 data-[state=active]:font-semibold data-[state=active]:text-zju-800"
              >
                <Keyboard class="h-3.5 w-3.5" aria-hidden="true" />
                <span>快捷键</span>
              </TabsTrigger>
            </TabsList>
          </div>

          <div class="pg-scroll min-h-0 flex-1 overflow-y-auto px-5 py-4 text-xs">
            <!-- Display Tab -->
            <TabsContent value="display" class="divide-y divide-slate-100 outline-none">
              <div class="flex items-center justify-between py-3 first:pt-0">
                <div>
                  <div class="font-medium text-slate-900">轨迹方向箭头</div>
                  <div class="text-[11px] text-slate-500">沿出行轨迹显示行走方向箭头</div>
                </div>
                <AppleSwitch v-model="prefs.trackArrows" label="轨迹方向箭头" />
              </div>

              <div class="flex items-center justify-between py-3">
                <div>
                  <div class="font-medium text-slate-900">自由拖动侧边栏</div>
                  <div class="text-[11px] text-slate-500">将右侧面板转为可任意移动的悬浮窗口</div>
                </div>
                <AppleSwitch v-model="prefs.inspectorFloating" label="自由拖动侧边栏" />
              </div>

              <div class="flex items-center justify-between py-3">
                <div>
                  <div class="font-medium text-slate-900">隐藏地图浮层</div>
                  <div class="text-[11px] text-slate-500">收起地图上的工具条和回放控件，仅保留底图</div>
                </div>
                <AppleSwitch v-model="prefs.zenMode" label="隐藏地图浮层" />
              </div>

              <div class="flex items-center justify-between py-3">
                <div>
                  <div class="font-medium text-slate-900">玻璃折射滤镜</div>
                  <div class="text-[11px] text-slate-500">为地图工具条和回放栏启用半透明折射效果</div>
                </div>
                <AppleSwitch v-model="prefs.liquidGlass" label="玻璃折射滤镜" />
              </div>

              <div class="flex items-center justify-between pt-3.5">
                <div class="inline-flex items-center gap-2 text-[11px] text-slate-500">
                  <Database class="h-3.5 w-3.5 text-zju-800" aria-hidden="true" />
                  <span>{{ store.dataMode === 'postgres' ? 'PostGIS 实库' : '本地模拟数据' }}，推送 {{ store.sseState }}</span>
                </div>
                <div class="flex items-center gap-2">
                  <AppleButton size="xs" variant="secondary" :pill="false" @click="store.refreshDynamicData(true)">
                    <RefreshCw class="h-3 w-3" aria-hidden="true" />
                    <span>刷新</span>
                  </AppleButton>
                  <AppleButton size="xs" variant="secondary" :pill="false" @click="prefs.resetLayout()">
                    <RotateCcw class="h-3 w-3" aria-hidden="true" />
                    <span>恢复布局</span>
                  </AppleButton>
                </div>
              </div>
            </TabsContent>

            <!-- Playback Tab -->
            <TabsContent value="playback" class="space-y-4 outline-none">
              <div>
                <div class="mb-2 font-medium text-slate-900">默认回放倍速</div>
                <SegmentedControl
                  v-model="prefs.playbackSpeed"
                  :options="speedOptions"
                  size="sm"
                  full-width
                  aria-label="默认回放倍速"
                />
              </div>

              <div class="divide-y divide-slate-100 border-t border-slate-100">
                <div class="flex items-center justify-between py-3">
                  <div>
                    <div class="font-medium text-slate-900">启用键盘快捷键</div>
                    <div class="text-[11px] text-slate-500">使用 Space 播放或暂停，方向键逐点跳转</div>
                  </div>
                  <AppleSwitch v-model="prefs.shortcutsEnabled" label="启用键盘快捷键" />
                </div>

                <div class="flex items-center justify-between py-3">
                  <div>
                    <div class="font-medium text-slate-900">精简回放栏</div>
                    <div class="text-[11px] text-slate-500">将底部时间轴收起为紧凑播放条</div>
                  </div>
                  <AppleSwitch v-model="prefs.playbackCollapsed" label="精简回放栏" />
                </div>
              </div>
            </TabsContent>

            <!-- Accounts Tab -->
            <TabsContent value="accounts" class="space-y-2.5 outline-none">
              <div class="flex items-center justify-between">
                <span class="text-[11px] text-slate-500">显示在左下角快捷切换列表中的账号</span>
                <AppleButton size="xs" variant="secondary" :pill="false" @click="prefs.restoreDefaultAccounts()">
                  恢复默认
                </AppleButton>
              </div>
              <ul class="divide-y divide-slate-100 border-y border-slate-200/80">
                <li
                  v-for="u in store.users"
                  :key="u.user_id"
                  class="flex items-center justify-between py-2"
                >
                  <div class="min-w-0">
                    <div class="flex items-center gap-1.5 font-medium text-slate-900">
                      <span>{{ u.name }}</span>
                      <span class="tabular font-mono text-[10px] text-slate-400">#{{ u.user_id }}</span>
                    </div>
                    <div class="text-[11px] text-slate-500">
                      {{ ROLE_META[u.role]?.label }}<span v-if="u.community">，{{ u.community }}</span>
                    </div>
                  </div>
                  <AppleSwitch
                    size="sm"
                    :model-value="prefs.loggedInUserIds.includes(u.user_id)"
                    :disabled="u.user_id === store.currentUserId"
                    :label="`保留登录：${u.name}`"
                    @update:model-value="(v) => toggleAccountLogin(u.user_id, v)"
                  />
                </li>
              </ul>
            </TabsContent>

            <!-- Shortcuts Tab -->
            <TabsContent value="shortcuts" class="divide-y divide-slate-100 outline-none">
              <div
                v-for="item in shortcuts"
                :key="item.key"
                class="flex items-center justify-between py-2.5"
              >
                <span class="font-medium text-slate-800">{{ item.label }}</span>
                <kbd class="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-zju-800">
                  {{ item.key }}
                </kbd>
              </div>
            </TabsContent>
          </div>
        </TabsRoot>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>
