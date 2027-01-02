import assert from 'node:assert/strict'
import { mkdtemp, mkdir, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { apply } from '../index.js'

const root = await mkdtemp(join(tmpdir(), 'spec-writing-frontmatter-'))
try {
  const skillDir = join(root, 'spec-writing')
  await mkdir(skillDir, { recursive: true })
  const skillFile = join(skillDir, 'SKILL.md')
  await writeFile(skillFile, '---\nname: spec-writing\ndescription: >-\n  第一行描述\n  第二行描述\n---\n\n正文内容\n', 'utf8')
  const providers = []
  const ctx = { logger: { warn() {} }, skills: { registerProvider: (fn) => providers.push(fn) } }
  apply(ctx, { assetRoot: root })
  const provider = providers[0]({ invalidate() {} })
  const listed = await provider.list({})
  assert.equal(listed.candidates.length, 1)
  assert.equal(listed.candidates[0].description, '第一行描述 第二行描述')

  await writeFile(skillFile, '没有 YAML 头\n', 'utf8')
  const invalid = await provider.list({})
  assert.equal(invalid.candidates.length, 0)
  console.log('PASS: frontmatter folded description and invalid-header cases')
} finally {
  await rm(root, { recursive: true, force: true })
}
