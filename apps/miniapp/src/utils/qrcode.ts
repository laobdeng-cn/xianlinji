/**
 * Lightweight zero-dependency ISO/IEC 18004 QR Code matrix generator (Byte mode, ECC Level M, Versions 1..8).
 * Produces a standard scannable boolean[][] matrix (true = dark module) suitable for HTML5 Canvas & WeChat Canvas.
 */

// Version 1..8 ECC Level M parameters: [totalCodewords, eccPerBlock, numBlocks, alignmentCenters]
const VERSION_TABLE: Array<[number, number, number, number[]]> = [
  [0, 0, 0, []],
  [26, 10, 1, []],               // v1 (21x21, max 14 bytes)
  [44, 16, 1, [6, 18]],          // v2 (25x25, max 26 bytes)
  [70, 26, 1, [6, 22]],          // v3 (29x29, max 42 bytes)
  [100, 18, 2, [6, 26]],         // v4 (33x33, max 62 bytes)
  [134, 24, 2, [6, 30]],         // v5 (37x37, max 84 bytes)
  [172, 16, 4, [6, 34]],         // v6 (41x41, max 106 bytes)
  [196, 18, 4, [6, 22, 38]],     // v7 (45x45, max 122 bytes)
  [242, 22, 4, [6, 24, 42]],     // v8 (49x49, max 152 bytes)
]

// GF(256) with primitive polynomial 0x11d
const GF_EXP = new Uint8Array(512)
const GF_LOG = new Uint8Array(256)
{
  let x = 1
  for (let i = 0; i < 255; i++) {
    GF_EXP[i] = x
    GF_LOG[x] = i
    x <<= 1
    if (x & 0x100) x ^= 0x11d
  }
  for (let i = 255; i < 512; i++) GF_EXP[i] = GF_EXP[i - 255]!
}

function gfMul(a: number, b: number): number {
  if (a === 0 || b === 0) return 0
  return GF_EXP[GF_LOG[a]! + GF_LOG[b]!]!
}

function rsGeneratorPoly(degree: number): number[] {
  let poly = [1]
  for (let i = 0; i < degree; i++) {
    const next = new Array<number>(poly.length + 1).fill(0)
    const root = GF_EXP[i]!
    for (let j = 0; j < poly.length; j++) {
      next[j] ^= poly[j]!
      next[j + 1] ^= gfMul(poly[j]!, root)
    }
    poly = next
  }
  return poly
}

function rsRemainder(data: number[], eccLen: number): number[] {
  const gen = rsGeneratorPoly(eccLen)
  const buf = new Array<number>(data.length + eccLen).fill(0)
  for (let i = 0; i < data.length; i++) buf[i] = data[i]!
  for (let i = 0; i < data.length; i++) {
    const factor = buf[i]!
    if (factor !== 0) {
      for (let j = 0; j < gen.length; j++) {
        buf[i + j] ^= gfMul(gen[j]!, factor)
      }
    }
  }
  return buf.slice(data.length)
}

function toUtf8Bytes(text: string): number[] {
  const out: number[] = []
  for (let i = 0; i < text.length; i++) {
    let code = text.charCodeAt(i)
    if (code < 0x80) {
      out.push(code)
    } else if (code < 0x800) {
      out.push(0xc0 | (code >> 6), 0x80 | (code & 0x3f))
    } else if (code >= 0xd800 && code <= 0xdbff && i + 1 < text.length) {
      const next = text.charCodeAt(++i)
      code = 0x10000 + (((code - 0xd800) << 10) | (next - 0xdc00))
      out.push(
        0xf0 | (code >> 18),
        0x80 | ((code >> 12) & 0x3f),
        0x80 | ((code >> 6) & 0x3f),
        0x80 | (code & 0x3f),
      )
    } else {
      out.push(0xe0 | (code >> 12), 0x80 | ((code >> 6) & 0x3f), 0x80 | (code & 0x3f))
    }
  }
  return out
}

function computeFormatBits(mask: number): number {
  // ECC Level M = 00 (2 bits), mask = 3 bits -> 5 data bits
  const data = (0b00 << 3) | (mask & 0b111)
  let rem = data << 10
  for (let i = 14; i >= 10; i--) {
    if (rem & (1 << i)) rem ^= 0x537 << (i - 10)
  }
  return ((data << 10) | rem) ^ 0x5412
}

function computeVersionBits(version: number): number {
  let rem = version << 12
  for (let i = 17; i >= 12; i--) {
    if (rem & (1 << i)) rem ^= 0x1f25 << (i - 12)
  }
  return (version << 12) | rem
}

export function generateQrMatrix(text: string): boolean[][] {
  const bytes = toUtf8Bytes(text)
  let version = 1
  while (version < VERSION_TABLE.length) {
    const [totalCw, eccPerBlock, numBlocks] = VERSION_TABLE[version]!
    const dataCw = totalCw - eccPerBlock * numBlocks
    // Byte mode header = 4 bits mode + 8 bits length + 4 bits terminator = 16 bits = 2 bytes
    if (bytes.length + 2 <= dataCw) break
    version++
  }
  if (version >= VERSION_TABLE.length) {
    throw new Error('QR payload exceeds max supported length (152 bytes)')
  }

  const [totalCw, eccPerBlock, numBlocks, alignCenters] = VERSION_TABLE[version]!
  const totalDataCw = totalCw - eccPerBlock * numBlocks
  const size = 17 + version * 4

  // Build bit stream: Mode 0100 (Byte), 8-bit length, payload bytes, terminator, pad bytes
  const bits: number[] = []
  const pushBits = (val: number, len: number) => {
    for (let i = len - 1; i >= 0; i--) bits.push((val >> i) & 1)
  }
  pushBits(0b0100, 4)
  pushBits(bytes.length, 8)
  for (const b of bytes) pushBits(b, 8)
  pushBits(0, Math.min(4, totalDataCw * 8 - bits.length))
  while (bits.length % 8 !== 0) bits.push(0)

  const dataCw: number[] = []
  for (let i = 0; i < bits.length; i += 8) {
    let v = 0
    for (let j = 0; j < 8; j++) v = (v << 1) | bits[i + j]!
    dataCw.push(v)
  }
  let padIdx = 0
  while (dataCw.length < totalDataCw) {
    dataCw.push(padIdx++ % 2 === 0 ? 0xec : 0x11)
  }

  // Split into blocks & compute Reed-Solomon ECC
  const shortBlockLen = Math.floor(totalDataCw / numBlocks)
  const numLongBlocks = totalDataCw % numBlocks
  const numShortBlocks = numBlocks - numLongBlocks
  const dataBlocks: number[][] = []
  const eccBlocks: number[][] = []
  let offset = 0
  for (let b = 0; b < numBlocks; b++) {
    const len = shortBlockLen + (b >= numShortBlocks ? 1 : 0)
    const slice = dataCw.slice(offset, offset + len)
    offset += len
    dataBlocks.push(slice)
    eccBlocks.push(rsRemainder(slice, eccPerBlock))
  }

  // Interleave codewords
  const finalCw: number[] = []
  const maxDataLen = shortBlockLen + (numLongBlocks > 0 ? 1 : 0)
  for (let i = 0; i < maxDataLen; i++) {
    for (const blk of dataBlocks) if (i < blk.length) finalCw.push(blk[i]!)
  }
  for (let i = 0; i < eccPerBlock; i++) {
    for (const blk of eccBlocks) finalCw.push(blk[i]!)
  }

  // Initialize matrix & function mask
  const modules: boolean[][] = Array.from({ length: size }, () => Array<boolean>(size).fill(false))
  const isFunc: boolean[][] = Array.from({ length: size }, () => Array<boolean>(size).fill(false))

  const setFunc = (r: number, c: number, dark: boolean) => {
    if (r < 0 || c < 0 || r >= size || c >= size) return
    modules[r]![c] = dark
    isFunc[r]![c] = true
  }

  // Finder patterns + separators
  const drawFinder = (top: number, left: number) => {
    for (let dr = -1; dr <= 7; dr++) {
      for (let dc = -1; dc <= 7; dc++) {
        const dark = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6 && (
          dr === 0 || dr === 6 || dc === 0 || dc === 6 || (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4)
        )
        setFunc(top + dr, left + dc, dark)
      }
    }
  }
  drawFinder(0, 0)
  drawFinder(0, size - 7)
  drawFinder(size - 7, 0)

  // Timing patterns
  for (let i = 8; i < size - 8; i++) {
    setFunc(6, i, i % 2 === 0)
    setFunc(i, 6, i % 2 === 0)
  }

  // Alignment patterns
  for (const r of alignCenters) {
    for (const c of alignCenters) {
      if ((r === 6 && c === 6) || (r === 6 && c === size - 7) || (r === size - 7 && c === 6)) continue
      for (let dr = -2; dr <= 2; dr++) {
        for (let dc = -2; dc <= 2; dc++) {
          const dark = Math.max(Math.abs(dr), Math.abs(dc)) !== 1
          setFunc(r + dr, c + dc, dark)
        }
      }
    }
  }

  // Reserve format info areas & dark module
  for (let i = 0; i <= 8; i++) {
    if (i !== 6) {
      setFunc(8, i, false)
      setFunc(i, 8, false)
    }
  }
  for (let i = 0; i < 8; i++) setFunc(8, size - 1 - i, false)
  for (let i = 0; i < 7; i++) setFunc(size - 1 - i, 8, false)
  setFunc(size - 8, 8, true)

  // Version info for version >= 7
  if (version >= 7) {
    const vBits = computeVersionBits(version)
    for (let i = 0; i < 18; i++) {
      const dark = ((vBits >> i) & 1) === 1
      const r = Math.floor(i / 3)
      const c = size - 11 + (i % 3)
      setFunc(r, c, dark)
      setFunc(c, r, dark)
    }
  }

  // Place data bits (mask pattern 0: (r + c) % 2 === 0 — simple & balanced)
  const maskPattern = 0
  let bitIdx = 0
  const totalBits = finalCw.length * 8
  let upward = true
  for (let col = size - 1; col >= 1; col -= 2) {
    if (col === 6) col = 5
    for (let step = 0; step < size; step++) {
      const row = upward ? size - 1 - step : step
      for (let dx = 0; dx < 2; dx++) {
        const c = col - dx
        if (isFunc[row]![c]) continue
        let dark = false
        if (bitIdx < totalBits) {
          dark = ((finalCw[bitIdx >> 3]! >> (7 - (bitIdx & 7))) & 1) === 1
          bitIdx++
        }
        if ((row + c) % 2 === 0) dark = !dark
        modules[row]![c] = dark
      }
    }
    upward = !upward
  }

  // Write format info for ECC M + mask 0
  const fmt = computeFormatBits(maskPattern)
  for (let i = 0; i <= 5; i++) setFunc(8, i, ((fmt >> (14 - i)) & 1) === 1)
  setFunc(8, 7, ((fmt >> 8) & 1) === 1)
  setFunc(8, 8, ((fmt >> 7) & 1) === 1)
  setFunc(7, 8, ((fmt >> 6) & 1) === 1)
  for (let i = 0; i <= 5; i++) setFunc(5 - i, 8, ((fmt >> (5 - i)) & 1) === 1)

  for (let i = 0; i < 8; i++) setFunc(8, size - 1 - i, ((fmt >> i) & 1) === 1)
  for (let i = 0; i < 7; i++) setFunc(size - 7 + i, 8, ((fmt >> (14 - i)) & 1) === 1)

  return modules
}
