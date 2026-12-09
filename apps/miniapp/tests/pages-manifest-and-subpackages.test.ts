import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { describe, it } from 'node:test'

const srcDir = path.resolve(import.meta.dirname, '..', 'src')

describe('miniapp pages.json & manifest.json contracts', () => {
  it('enforces subPackages optimization and valid page file resolution', () => {
    const pagesConfig = JSON.parse(fs.readFileSync(path.join(srcDir, 'pages.json'), 'utf8'))
    const mainPages: string[] = pagesConfig.pages.map((p: { path: string }) => p.path)
    const subPages: string[] = (pagesConfig.subPackages || []).flatMap(
      (pkg: { root: string; pages: Array<{ path: string }> }) =>
        pkg.pages.map((p) => `${pkg.root}/${p.path}`),
    )

    // No duplicate page paths between main package and subPackages
    const mainSet = new Set(mainPages)
    for (const sp of subPages) {
      assert.equal(mainSet.has(sp), false, `subPackage page duplicated in main pages: ${sp}`)
    }

    // Every declared page must exist on disk as a .vue file
    for (const rel of [...mainPages, ...subPages]) {
      const fullPath = path.join(srcDir, `${rel}.vue`)
      assert.equal(fs.existsSync(fullPath), true, `Missing page file: ${rel}.vue`)
    }

    // All tabBar pages must live in the main package (WeChat requirement)
    for (const tab of pagesConfig.tabBar?.list || []) {
      assert.equal(mainSet.has(tab.pagePath), true, `tabBar page must be in main package: ${tab.pagePath}`)
    }
  })

  it('enables WeChat lazyCodeLoading and subPackages optimization in manifest.json', () => {
    const raw = fs.readFileSync(path.join(srcDir, 'manifest.json'), 'utf8')
    const stripped = raw.replace(/\/\*[\s\S]*?\*\//g, '')
    const manifest = JSON.parse(stripped)
    assert.equal(manifest['mp-weixin']?.lazyCodeLoading, 'requiredComponents')
    assert.equal(manifest['mp-weixin']?.optimization?.subPackages, true)
  })
})
