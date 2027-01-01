/** @type {import('tailwindcss').Config} */
export default {
  content: [
    './index.html',
    './src/**/*.{vue,js,ts,jsx,tsx}'
  ],
  theme: {
    extend: {
      colors: {
        zju: {
          50: '#EEF4FB',   // 浅蓝选中背景
          100: '#E3EDF9',  // 浅蓝 hover / 次级底色
          200: '#C5D7EE',  // 淡蓝细边框
          300: '#9BBCE2',
          400: '#5B8FC9',
          500: '#2967B0',
          600: '#14509B',
          700: '#074590',
          800: '#003F88',  // 浙大求是蓝主色
          hover: '#003371',
          900: '#002F6C',  // 深阶
          950: '#002454',  // 最深阶
          soft: '#EEF4FB',
          tint: '#E3EDF9',
          border: '#C5D7EE'
        },
        pg: {
          canvas: '#F7F9FC',
          surface: '#FFFFFF',
          subtle: '#F7F9FC',
          muted: '#F0F4F9',
          border: '#E2E8F0',
          'border-strong': '#D8E1EC',
          ink: '#0F172A',
          'ink-secondary': '#334155',
          'ink-muted': '#64748B',
          'ink-subtle': '#64748B',
          primary: '#003F88',
          'primary-hover': '#003371',
          'primary-deep': '#002F6C',
          'primary-darker': '#002454',
          'primary-soft': '#EEF4FB',
          'primary-tint': '#E3EDF9',
          'primary-border': '#C5D7EE',
          accent: '#14509B',
          l1: '#B45309',
          'l1-bg': '#FFFBEB',
          'l1-border': '#F59E0B',
          l2: '#C2410C',
          'l2-bg': '#FFF7ED',
          'l2-border': '#EA580C',
          l3: '#B91C1C',
          'l3-bg': '#FEF2F2',
          'l3-border': '#DC2626',
          safe: '#003F88',
          'safe-bg': '#EEF4FB',
          'safe-border': '#C5D7EE',
          walkway: '#14509B',
          drift: '#475569'
        }
      },
      fontSize: {
        'pg-xs': ['var(--pg-text-xs)', { lineHeight: '1.45' }],
        'pg-sm': ['var(--pg-text-sm)', { lineHeight: '1.5' }],
        'pg-base': ['var(--pg-text-base)', { lineHeight: '1.5' }],
        'pg-lg': ['var(--pg-text-lg)', { lineHeight: '1.4' }],
        'pg-xl': ['var(--pg-text-xl)', { lineHeight: '1.35' }]
      },
      fontFamily: {
        sans: [
          '-apple-system',
          'BlinkMacSystemFont',
          '"PingFang SC"',
          '"Noto Sans SC"',
          '"Hiragino Sans GB"',
          '"Microsoft YaHei"',
          '"Segoe UI"',
          'system-ui',
          'sans-serif'
        ],
        mono: [
          '"SF Mono"',
          '"JetBrains Mono"',
          'ui-monospace',
          'SFMono-Regular',
          'Menlo',
          'monospace'
        ]
      },
      borderRadius: {
        '2xl': '0.875rem',
        '3xl': '1.125rem',
        '4xl': '1.375rem'
      },
      boxShadow: {
        'apple-sm': '0 1px 2px rgba(15, 23, 42, 0.05)',
        'apple-md': '0 4px 14px rgba(15, 23, 42, 0.08), 0 1px 3px rgba(15, 23, 42, 0.04)',
        'apple-lg': '0 12px 32px rgba(15, 23, 42, 0.11), 0 2px 6px rgba(15, 23, 42, 0.05)',
        'apple-pill': '0 1px 3px rgba(0, 47, 108, 0.16)',
        panel: '0 6px 20px rgba(15, 23, 42, 0.08), 0 1px 2px rgba(15, 23, 42, 0.04)',
        popover: '0 10px 28px rgba(15, 23, 42, 0.11), 0 2px 6px rgba(15, 23, 42, 0.04)'
      },
      transitionTimingFunction: {
        apple: 'cubic-bezier(0.22, 1, 0.36, 1)'
      }
    }
  },
  plugins: []
}
