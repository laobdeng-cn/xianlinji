export const securityHome = '/pages/security/index'
export const securityPhone = '/pages/security/phone'

export function securityTime(timestamp: number) {
  return new Date(timestamp + 8 * 60 * 60 * 1000).toISOString().slice(0, 16).replace('T', ' ')
}
