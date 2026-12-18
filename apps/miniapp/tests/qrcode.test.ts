import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import { generateQrMatrix } from '../src/utils/qrcode.ts'

describe('ISO-18004 QR matrix generator', () => {
  it('generates a valid version-4+ matrix with standard 7x7 finder patterns for invite URLs', () => {
    const url = 'https://shop.zironggonggeng.cn/#/pages/mine/membership?invite=ZRGG-YSZBUE'
    const matrix = generateQrMatrix(url)
    const n = matrix.length
    assert.ok(n >= 33 && (n - 17) % 4 === 0, `unexpected matrix size ${n}`)
    // Verify top-left 7x7 finder pattern outer ring & 3x3 center
    for (let i = 0; i < 7; i++) {
      assert.equal(matrix[0]![i], true)
      assert.equal(matrix[6]![i], true)
      assert.equal(matrix[i]![0], true)
      assert.equal(matrix[i]![6], true)
    }
    assert.equal(matrix[3]![3], true)
    // Verify dark module at (n - 8, 8)
    assert.equal(matrix[n - 8]![8], true)
  })
})
