export const DEFAULT_COLOR_THEME = 'march7th'

export const M3_THEMES = [
  {
    id: 'march7th',
    name: '三月七 · 虹彩樱',
    subtitle: '默认鸢尾紫与樱粉动态调色板',
    lightSwatches: ['#5e479c', '#e7deff', '#ffd8e8'],
    darkSwatches: ['#ccbdff', '#462f83', '#f7b1d3'],
  },
  {
    id: 'evernight',
    name: '长夜星穹 · 深海靛',
    subtitle: '澄澈星夜靛蓝与冰灰冷调',
    lightSwatches: ['#335599', '#d8e4ff', '#efdfff'],
    darkSwatches: ['#a9c7ff', '#1e407b', '#dbb9ff'],
  },
  {
    id: 'amber',
    name: '星轨鎏金 · 琥珀暖阳',
    subtitle: '帕姆车票暖金与柔光米白',
    lightSwatches: ['#8a5400', '#ffddb5', '#d4eabb'],
    darkSwatches: ['#ffb95c', '#683e00', '#b8cea2'],
  },
  {
    id: 'jade',
    name: '丹恒冷翠 · 青岚松竹',
    subtitle: '清润翡翠青碧与月白透雾',
    lightSwatches: ['#0c6b58', '#a7f2dc', '#c4e7ff'],
    darkSwatches: ['#8bd6c0', '#005142', '#a8cbe4'],
  },
  {
    id: 'rose',
    name: '卡芙卡 · 绯樱暮红',
    subtitle: '丝绒酒红与琥珀香槟对比色',
    lightSwatches: ['#a33757', '#ffd9e1', '#ffddba'],
    darkSwatches: ['#ffb1c5', '#832040', '#eac090'],
  },
]

const VALID_THEME_IDS = new Set(M3_THEMES.map((t) => t.id))

export function normalizeColorTheme(raw) {
  const clean = String(raw || '').trim().toLowerCase()
  return VALID_THEME_IDS.has(clean) ? clean : DEFAULT_COLOR_THEME
}
