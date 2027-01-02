/**
 * 共享医院矢量 SVG 图标（纯白底座 + 现代医院建筑剪影 + 负空间医疗十字）
 * 在浅色底图上具备清晰对比度，缩小至 20px 与放大至 36px 均锐利美观。
 */
export function buildHospitalSvg(options: {
  size: number
  target?: boolean
  shadow?: boolean
}): string {
  const { size, target = false, shadow = true } = options
  const bg = target ? '#be123c' : '#ffffff'
  const border = target ? '#ffffff' : '#e11d48'
  const borderWidth = target ? 2 : 1.5
  const building = target ? '#ffffff' : '#be123c'
  const cutout = target ? '#be123c' : '#ffffff'
  const roofAccent = target ? '#ffe4e6' : '#9f1239'
  const filterStyle = shadow
    ? target
      ? 'filter:drop-shadow(0 4px 10px rgba(190,18,60,0.42));'
      : 'filter:drop-shadow(0 2px 5px rgba(15,23,42,0.18));'
    : ''

  return `<svg width="${size}" height="${size}" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg" style="display:block;${filterStyle}" aria-hidden="true">
  <rect x="2" y="2" width="28" height="28" rx="9" fill="${bg}" stroke="${border}" stroke-width="${borderWidth}"/>
  <path d="M5.5 14.2C5.5 13.43 6.13 12.8 6.9 12.8H9.2V24.6H5.5V14.2Z" fill="${building}" fill-opacity="${target ? '0.88' : '0.86'}"/>
  <path d="M22.8 12.8H25.1C25.87 12.8 26.5 13.43 26.5 14.2V24.6H22.8V12.8Z" fill="${building}" fill-opacity="${target ? '0.88' : '0.86'}"/>
  <rect x="9" y="6.8" width="14" height="17.8" rx="2.2" fill="${building}"/>
  <rect x="12.2" y="5.5" width="7.6" height="2.2" rx="1.1" fill="${roofAccent}"/>
  <rect x="14.75" y="9.4" width="2.5" height="7.4" rx="0.85" fill="${cutout}"/>
  <rect x="12.3" y="11.85" width="7.4" height="2.5" rx="0.85" fill="${cutout}"/>
  <rect x="13.9" y="19.1" width="4.2" height="5.5" rx="1.1" fill="${cutout}"/>
  <rect x="4.6" y="23.9" width="22.8" height="1.8" rx="0.9" fill="${building}"/>
</svg>`
}

/** 图例与小尺寸 UI 徽章使用的常规医院 SVG 字符串（20x20） */
export const HOSPITAL_LEGEND_SVG = buildHospitalSvg({ size: 22, target: false, shadow: false })
