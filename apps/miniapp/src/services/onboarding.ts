import { API_BASE } from './api'
import { consumerResponseError, request, token } from './consumer'

export type EntityType = 'farmer' | 'sole_proprietor' | 'company'
export type EvidenceType = 'identity_proof' | 'agriculture_proof' | 'business_license'
export type OnboardingDraft = {
  entity_type: EntityType
  legal_name: string
  registration_number: string | null
  contact_name: string
  contact_phone: string
  business_address: string
}
export type Evidence = { id: string; document_type: EvidenceType; original_filename: string }
export type OnboardingApplication = OnboardingDraft & {
  id: string
  status: 'draft' | 'submitted' | 'approved' | 'rejected'
  review_note: string | null
  documents: Evidence[]
}
export type OnboardingState = {
  enabled: boolean
  existing_merchant?: boolean
  merchant_status?: 'pending' | 'approved' | 'suspended'
  store_id?: string | null
  store_status?: 'draft' | 'active' | 'inactive' | null
  applications: OnboardingApplication[]
}

const path = '/api/v1/consumer/merchant-onboarding'
const applicationPath = (id: string) => path + '/' + encodeURIComponent(id)
export const loadOnboarding = () => request<OnboardingState>('GET', path)
export const saveOnboarding = (draft: OnboardingDraft, id?: string) =>
  id ? request<OnboardingApplication>('PUT', applicationPath(id), draft) : request<OnboardingApplication>('POST', path, draft)
export const submitOnboarding = (id: string) => request<OnboardingApplication>('POST', applicationPath(id) + '/submit')
export const deleteEvidence = (id: string, document: string) =>
  request<void>('DELETE', applicationPath(id) + '/documents/' + encodeURIComponent(document))

export function uploadEvidence(id: string, documentType: EvidenceType, filePath: string) {
  const access = token()
  if (!access) return Promise.reject(new Error('请先登录'))
  return new Promise<Evidence>((resolve, reject) => uni.uploadFile({
    url: API_BASE + applicationPath(id) + '/documents',
    filePath, name: 'file', header: { Authorization: 'Bearer ' + access },
    formData: { document_type: documentType }, timeout: 30000,
    success(result) {
      let data: unknown
      try {
        data = JSON.parse(result.data)
      } catch { /* Keep the HTTP status even if the response body is invalid. */ }
      if (result.statusCode < 200 || result.statusCode >= 300) {
        return reject(consumerResponseError(result.statusCode, data, access))
      }
      const evidence = data as Evidence | undefined
      if (typeof evidence?.id === 'string' && evidence.document_type === documentType) return resolve(evidence)
      reject(new Error('未能确认材料上传结果，请重试'))
    },
    fail: () => reject(new Error('材料上传失败，请检查网络后重试')),
  }))
}
