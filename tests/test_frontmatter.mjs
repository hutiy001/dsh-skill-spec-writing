// SKILL.md frontmatter 边界测试（自研 YAML 子集解析器的支持范围见 index.js 注释）。
// 覆盖：单/双引号、折叠/字面块、缺 name、name 不匹配、缺/空 description、
// CRLF、UTF-8 BOM、块内空行、缩进异常、多余字段、未闭合单引号、损坏后恢复。
import assert from 'node:assert/strict'
import { mkdtemp, mkdir, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { apply } from '../index.js'

const root = await mkdtemp(join(tmpdir(), 'spec-writing-frontmatter-'))
let passed = 0
try {
  const skillDir = join(root, 'spec-writing')
  await mkdir(skillDir, { recursive: true })
  const skillFile = join(skillDir, 'SKILL.md')
  const providers = []
  const ctx = { logger: { warn() {} }, skills: { registerProvider: (fn) => providers.push(fn) } }
  apply(ctx, { assetRoot: root })
  const provider = providers[0]({ invalidate() {} })

  async function listDescription() {
    const listed = await provider.list({})
    assert.equal(listed.candidates.length, 1)
    return listed.candidates[0].description
  }
  async function expectRejected(label) {
    const listed = await provider.list({})
    assert.equal(listed.candidates.length, 0, label)
    assert.equal(listed.complete, true, `${label}（解析失败属持久性失败，complete 应为 true）`)
    passed++
  }
  async function writeSkill(text) { await writeFile(skillFile, text, 'utf8') }

  // 1. 折叠块 >- 多行合并为单行
  await writeSkill('---\nname: spec-writing\ndescription: >-\n  第一行描述\n  第二行描述\n---\n\n正文内容\n')
  assert.equal(await listDescription(), '第一行描述 第二行描述'); passed++
  // 2. 字面块 | 保留换行
  await writeSkill('---\nname: spec-writing\ndescription: |\n  甲线\n  乙线\n---\n正文\n')
  assert.equal(await listDescription(), '甲线\n乙线'); passed++
  // 3. 双引号（合法 JSON 转义）
  await writeSkill('---\nname: spec-writing\ndescription: "含\\"引号\\"的描述"\n---\n正文\n')
  assert.equal(await listDescription(), '含"引号"的描述'); passed++
  // 4. 单引号（YAML '' 转义）
  await writeSkill("---\nname: spec-writing\ndescription: '它''s fine'\n---\n正文\n")
  assert.equal(await listDescription(), "它's fine"); passed++
  // 5. 缺少 frontmatter
  await writeSkill('没有 YAML 头\n'); await expectRejected('缺 frontmatter 应返回空候选')
  // 6. 缺少 name
  await writeSkill('---\ndescription: 合法描述\n---\n正文\n'); await expectRejected('缺 name 应被拒绝')
  // 7. name 不匹配
  await writeSkill('---\nname: other-skill\ndescription: 合法描述\n---\n正文\n'); await expectRejected('name 不匹配应被拒绝')
  // 8. 缺少 description
  await writeSkill('---\nname: spec-writing\n---\n正文\n'); await expectRejected('缺 description 应被拒绝')
  // 9. 空描述（行内空白）
  await writeSkill('---\nname: spec-writing\ndescription:   \n---\n正文\n'); await expectRejected('空 description 应被拒绝')
  // 10. 双引号格式无效
  await writeSkill('---\nname: spec-writing\ndescription: "未闭合\n---\n正文\n'); await expectRejected('无效双引号应被拒绝')
  // 11. 单引号未闭合
  await writeSkill("---\nname: spec-writing\ndescription: '未闭合\n---\n正文\n"); await expectRejected('未闭合单引号应被拒绝')
  // 12. CRLF 行尾
  await writeSkill('---\r\nname: spec-writing\r\ndescription: CRLF 描述\r\n---\r\n正文\r\n')
  assert.equal(await listDescription(), 'CRLF 描述'); passed++
  // 13. UTF-8 BOM
  await writeSkill('\uFEFF---\nname: spec-writing\ndescription: BOM 描述\n---\n正文\n')
  assert.equal(await listDescription(), 'BOM 描述'); passed++
  // 14. 块标量内空行不截断
  await writeSkill('---\nname: spec-writing\ndescription: |\n  首段\n\n  次段\n---\n正文\n')
  assert.equal(await listDescription(), '首段\n\n次段'); passed++
  // 15. 缩进异常：顶格行终止块标量（描述截断但仍非空则可用）
  await writeSkill('---\nname: spec-writing\ndescription: >-\n  缩进行\n顶格行不属于描述\n---\n正文\n')
  assert.equal(await listDescription(), '缩进行'); passed++
  // 16. 缩进异常导致描述为空 → 拒绝
  await writeSkill('---\nname: spec-writing\ndescription: >-\n顶格无缩进\n---\n正文\n'); await expectRejected('空块描述应被拒绝')
  // 17. 多余字段被忽略
  await writeSkill('---\nname: spec-writing\nversion: 9\ndescription: 带额外字段\nunknown_key: x\n---\n正文\n')
  assert.equal(await listDescription(), '带额外字段'); passed++
  // 18. 行内特殊字符（YAML 子集按原样保留）
  await writeSkill('---\nname: spec-writing\ndescription: 键: 值 # 注释\n---\n正文\n')
  assert.equal(await listDescription(), '键: 值 # 注释'); passed++
  // 19. name 值带多余空格
  await writeSkill('---\nname:   spec-writing  \ndescription: 宽松 name\n---\n正文\n')
  assert.equal(await listDescription(), '宽松 name'); passed++
  // 20. 损坏文件恢复：失败后写回合法内容，候选恢复且无需重建 provider
  await writeSkill('还是非法内容\n'); await expectRejected('非法内容应返回空候选')
  await writeSkill('---\nname: spec-writing\ndescription: 恢复后的描述\n---\n正文\n')
  assert.equal(await listDescription(), '恢复后的描述'); passed++

  console.log(`PASS: frontmatter 边界用例 ${passed} 项全部通过`)
} finally {
  await rm(root, { recursive: true, force: true })
}
