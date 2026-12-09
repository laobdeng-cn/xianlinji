export const GALLERY_LIMIT = 6
export const IMAGE_ACCEPT = 'image/jpeg,image/png,image/webp'
const MAX_IMAGE_BYTES = 8 * 1024 * 1024

export function validCatalogImage(file: File): boolean {
  return file.size > 0 && file.size <= MAX_IMAGE_BYTES && IMAGE_ACCEPT.split(',').includes(file.type)
}
