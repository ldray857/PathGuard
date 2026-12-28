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
          50: '#F2F7FE',
          100: '#E2EEFD',
          200: '#C2DCFA',
          300: '#8EBDF6',
          400: '#4F98EE',
          500: '#1A73E8',
          600: '#0A58B8',
          700: '#004699',
          800: '#003F88', // 浙大求是蓝主色
          900: '#002F68',
          950: '#001E44'
        },
        pg: {
          canvas: '#F4F7FB',
          surface: '#FFFFFF',
          muted: '#EDF2F8',
          border: '#DCE5F1',
          'border-strong': '#C2D2E6',
          ink: '#0F1D2F',
          'ink-muted': '#4A5D75',
          'ink-subtle': '#72859E',
          primary: '#003F88',
          'primary-hover': '#00326E',
          'primary-soft': '#EBF3FD',
          accent: '#0A66C2',
          l1: '#B45309',
          'l1-bg': '#FFFBEB',
          'l1-border': '#F59E0B',
          l2: '#C2410C',
          'l2-bg': '#FFF7ED',
          'l2-border': '#EA580C',
          l3: '#B91C1C',
          'l3-bg': '#FEF2F2',
          'l3-border': '#DC2626',
          safe: '#059669',
          'safe-bg': '#ECFDF5',
          walkway: '#0284C7',
          drift: '#7C3AED'
        }
      },
      fontFamily: {
        sans: [
          '-apple-system',
          'BlinkMacSystemFont',
          '"SF Pro Display"',
          '"Plus Jakarta Sans"',
          '"Noto Sans SC"',
          '"PingFang SC"',
          '"Hiragino Sans GB"',
          '"Microsoft YaHei"',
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
        '2xl': '1rem',
        '3xl': '1.375rem',
        '4xl': '1.75rem'
      },
      boxShadow: {
        'apple-sm': '0 2px 8px rgba(0, 47, 104, 0.06), 0 1px 2px rgba(15, 29, 47, 0.04)',
        'apple-md': '0 10px 28px rgba(0, 47, 104, 0.09), 0 2px 6px rgba(15, 29, 47, 0.05)',
        'apple-lg': '0 18px 46px rgba(0, 47, 104, 0.13), 0 4px 12px rgba(15, 29, 47, 0.06)',
        'apple-pill': '0 4px 14px rgba(0, 63, 136, 0.18)',
        panel: '0 8px 26px rgba(0, 47, 104, 0.09), 0 1px 3px rgba(15, 29, 47, 0.04)',
        popover: '0 18px 46px rgba(0, 47, 104, 0.14), 0 4px 12px rgba(15, 29, 47, 0.06)'
      },
      transitionTimingFunction: {
        apple: 'cubic-bezier(0.22, 1, 0.36, 1)'
      }
    }
  },
  plugins: []
}
