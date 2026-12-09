export type SettingsFont = 'standard' | 'large' | 'extra-large'
export type SettingsTheme = 'system' | 'light' | 'dark'

interface Preferences {
  orderBadges: boolean
  font: SettingsFont
  theme: SettingsTheme
}

const key = 'xianlinji:preferences:v1'
const defaults: Preferences = { orderBadges: true, font: 'standard', theme: 'system' }

export function readPreferences(): Preferences {
  try {
    const saved: Partial<Preferences> | null = uni.getStorageSync(key)
    return {
      orderBadges: typeof saved?.orderBadges === 'boolean' ? saved.orderBadges : defaults.orderBadges,
      font: saved?.font === 'large' || saved?.font === 'extra-large' ? saved.font : defaults.font,
      theme: saved?.theme === 'light' || saved?.theme === 'dark' ? saved.theme : defaults.theme,
    }
  } catch {
    return { ...defaults }
  }
}

export function savePreferences(preferences: Preferences) {
  uni.setStorageSync(key, preferences)
}
