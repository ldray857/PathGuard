import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url))
    }
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes('node_modules')) return
          if (id.includes('zrender')) {
            return 'vendor-zrender'
          }
          if (id.includes('echarts') || id.includes('vue-echarts')) {
            return 'vendor-echarts'
          }
          if (id.includes('leaflet')) {
            return 'vendor-leaflet'
          }
          if (id.includes('reka-ui') || id.includes('lucide-vue-next') || id.includes('vue-sonner')) {
            return 'vendor-ui'
          }
          if (id.includes('/vue/') || id.includes('/@vue/') || id.includes('pinia') || id.includes('@vueuse')) {
            return 'vendor-vue'
          }
        }
      }
    }
  },
  server: {
    host: '127.0.0.1',
    port: 3000,
    strictPort: false,
    proxy: {
      '/api/stream': {
        target: process.env.PATHGUARD_API || 'http://127.0.0.1:8000',
        changeOrigin: true,
        ws: false,
        configure: (proxy) => {
          proxy.on('proxyReq', (proxyReq) => {
            proxyReq.setHeader('Cache-Control', 'no-cache')
            proxyReq.setHeader('Connection', 'keep-alive')
            proxyReq.setHeader('Accept', 'text/event-stream')
          })
          proxy.on('proxyRes', (proxyRes) => {
            proxyRes.headers['cache-control'] = 'no-cache, no-transform'
            proxyRes.headers['x-accel-buffering'] = 'no'
          })
        }
      },
      '/api': {
        target: process.env.PATHGUARD_API || 'http://127.0.0.1:8000',
        changeOrigin: true
      }
    }
  }
})
