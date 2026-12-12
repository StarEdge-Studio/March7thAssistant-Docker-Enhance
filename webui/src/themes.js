export const DEFAULT_COLOR_THEME = 'default'

export const M3_THEMES = [
  {
    id: 'default',
    name: '默认 · 鸢尾星堇',
    subtitle: '原有经典鸢尾紫与樱粉动态调色板',
  },
  {
    id: 'march7th',
    name: '三月七 · 冰晶樱云',
    subtitle: '冰蓝弓光、樱粉花瓣与蓝紫缎带',
  },
  {
    id: 'evernight',
    name: '长夜月 · 镜中绯月',
    subtitle: '绯红花瓣、银紫月光与暗梅色镜框',
  },
  {
    id: 'tenghuang',
    name: '丹恒·腾荒 · 青山鎏金',
    subtitle: '鎏金飞鸟、青玉山色与墨蓝衣襟',
  },
  {
    id: 'firefly',
    name: '流萤 · 星海萤光',
    subtitle: '深蓝夜空、萤青光翼与月白金辉',
  },
  {
    id: 'cyrene',
    name: '昔涟 · 花海星辉',
    subtitle: '蔷薇粉、鸢尾紫与星海蓝',
  },
]

const VALID_THEME_IDS = new Set(M3_THEMES.map((t) => t.id))

export function normalizeColorTheme(raw) {
  const clean = String(raw || '').trim().toLowerCase()
  if (clean === 'hyacine') return 'firefly'
  return VALID_THEME_IDS.has(clean) ? clean : DEFAULT_COLOR_THEME
}
