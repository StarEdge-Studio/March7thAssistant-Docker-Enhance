export const DEFAULT_COLOR_THEME = 'default'

export const M3_THEMES = [
  {
    id: 'default',
    name: '默认 · 鸢尾星堇',
    subtitle: '原有经典鸢尾紫与樱粉动态调色板',
    lightSwatches: ['#5e479c', '#e7deff', '#ffd8e8'],
    darkSwatches: ['#ccbdff', '#462f83', '#f7b1d3'],
  },
  {
    id: 'march7th',
    name: '三月七 · 冰晶樱云',
    subtitle: '冰晶天蓝主调搭配樱粉双瞳点缀',
    lightSwatches: ['#0f6ea8', '#cce9ff', '#ffd9e6'],
    darkSwatches: ['#8bceff', '#004b74', '#f7a6cb'],
  },
  {
    id: 'evernight',
    name: '长夜月 · 永夜绯伞',
    subtitle: '永夜暗调银灰辅以绯红花瓣与暮紫',
    lightSwatches: ['#a12b42', '#ffd9dd', '#e6deff'],
    darkSwatches: ['#ff9ca8', '#82162f', '#c8b8f2'],
  },
  {
    id: 'tenghuang',
    name: '丹恒·腾荒 · 玄墨鎏金',
    subtitle: '玄石厚重黑灰搭配黄金龙角与丹枫红',
    lightSwatches: ['#7d5700', '#ffdf9e', '#ffdad2'],
    darkSwatches: ['#f3be48', '#5e4000', '#ffb4a4'],
  },
  {
    id: 'hyacine',
    name: '风堇 · 晴空风信',
    subtitle: '晴空天青渐变交织粉紫短裙与翠绿明眸',
    lightSwatches: ['#1f6e8c', '#c2ecff', '#ffd7f7'],
    darkSwatches: ['#8fd4f5', '#004d67', '#eab6e4'],
  },
  {
    id: 'cyrene',
    name: '昔涟 · 粉蓝幻梦',
    subtitle: '浪漫花瓣粉结合紫玫发饰与星眸晶蓝',
    lightSwatches: ['#a83b72', '#ffd8e8', '#cde5ff'],
    darkSwatches: ['#ffafd2', '#862156', '#99cbff'],
  },
]

const VALID_THEME_IDS = new Set(M3_THEMES.map((t) => t.id))

export function normalizeColorTheme(raw) {
  const clean = String(raw || '').trim().toLowerCase()
  return VALID_THEME_IDS.has(clean) ? clean : DEFAULT_COLOR_THEME
}
