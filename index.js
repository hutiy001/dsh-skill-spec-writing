// 专利说明书撰写技能插件（Host half）
// 把 SKILL.md 作为 ctx.skills 运行时技能注册，任何智能体/会话/预设都能在技能目录中发现并加载它。
// 设计要点（与 @local/dsh-skill-oa-response 一致）：
//  - 技能正文从 assets/<name>/SKILL.md 读取，每次加载都重读文件，改 SKILL.md 无需重启、无需改版本号；
//  - resourceBase 指向 assets/<name>/，技能里引用的相对资源可据此解析；
//  - 只依赖 Node 内置模块，无第三方依赖、无构建步骤、无网络访问。

import { readFile } from 'node:fs/promises'
import { isAbsolute, join, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'skill-spec-writing'
export const inject = ['skills']

const SKILL_NAME = 'spec-writing'
const DEFAULT_ASSET_ROOT = fileURLToPath(new URL('./assets/', import.meta.url))

/** 解析 SKILL.md 的 YAML frontmatter；支持单行、单/双引号及 > / | 块标量。 */
function parseFrontmatter(raw, path) {
  if (raw.charCodeAt(0) === 0xFEFF) raw = raw.slice(1)
  const m = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/u.exec(raw)
  if (m === null) throw new Error(`skill-spec-writing: ${path} 缺少 YAML frontmatter`)
  const lines = m[1].split(/\r?\n/u)
  const nameLine = lines.find((line) => /^name:\s*/u.test(line))
  const name = nameLine?.replace(/^name:\s*/u, '').trim()
  if (name !== SKILL_NAME) throw new Error(`skill-spec-writing: ${path} 的 name 必须为 ${SKILL_NAME}`)
  const start = lines.findIndex((line) => /^description:\s*/u.test(line))
  if (start < 0) throw new Error(`skill-spec-writing: ${path} 缺少 description`)
  const inline = lines[start].replace(/^description:\s*/u, '').trim()
  let description = inline
  if (/^[>|][+-]?$/u.test(inline)) {
    const body = []
    for (const line of lines.slice(start + 1)) {
      if (line.trim() === '') { body.push(''); continue }
      if (!/^\s+\S/u.test(line)) break
      body.push(line.replace(/^\s+/u, ''))
    }
    description = inline.startsWith('>')
      ? body.join(' ').replace(/\s*\n\s*/gu, ' ').trim()
      : body.join('\n').trim()
  } else if (inline.startsWith('"')) {
    try { description = JSON.parse(inline) } catch { throw new Error(`skill-spec-writing: ${path} 的 description 双引号格式无效`) }
  } else if (inline.startsWith("'")) {
    if (!inline.endsWith("'") || inline.length < 2) throw new Error(`skill-spec-writing: ${path} 的 description 单引号格式无效`)
    description = inline.slice(1, -1).replace(/''/gu, "'")
  }
  if (typeof description !== 'string' || description.trim().length === 0) throw new Error(`skill-spec-writing: ${path} 的 description 为空`)
  return { description: description.trim(), content: raw.slice(m[0].length).trim() }
}
function persistentReadFailure(error) {
  const code = error instanceof Error && 'code' in error ? error.code : undefined
  return code === 'ENOENT' || code === 'ENOTDIR'
}

export function apply(ctx, config = {}) {
  const root = typeof config.assetRoot === 'string' && config.assetRoot !== '' ? config.assetRoot : DEFAULT_ASSET_ROOT
  if (!isAbsolute(root)) throw new Error('skill-spec-writing: assetRoot 必须是绝对路径')
  const dir = join(root, SKILL_NAME)
  const file = join(dir, 'SKILL.md')
  let lastFailure = ''

  async function readSkill(signal) {
    let raw
    try {
      raw = await readFile(file, { encoding: 'utf8', signal })
    } catch (error) {
      if (signal?.aborted === true) throw error
      const failure = String(error)
      if (failure !== lastFailure) {
        lastFailure = failure
        ctx.logger.warn(`skill-spec-writing: 技能不可用：${failure}`)
      }
      return { kind: 'failed', error, persistent: persistentReadFailure(error) }
    }
    try {
      lastFailure = ''
      return { kind: 'loaded', ...parseFrontmatter(raw, file) }
    } catch (error) {
      lastFailure = String(error)
      ctx.logger.warn(`skill-spec-writing: ${String(error)}`)
      return { kind: 'failed', error, persistent: true }
    }
  }

  ctx.skills.registerProvider((control) => ({
    name: 'dsh-skill-spec-writing',
    async list(options) {
      const read = await readSkill(options.signal)
      if (read.kind === 'failed') return { candidates: [], complete: read.persistent }
      return {
        candidates: [
          {
            name: SKILL_NAME,
            description: read.description,
            invocation: { modelInvocable: true, userInvocable: true },
            provider: 'dsh-skill-spec-writing',
            source: 'bundled',
            rank: 600,
            resourceBase: { kind: 'directory', path: dir.split(sep).join('/') },
            locator: file,
          },
        ],
        complete: true,
      }
    },
    async get(candidate, options) {
      const { rank: _rank, locator: _locator, ...summary } = candidate
      const read = await readSkill(options.signal)
      if (read.kind === 'failed') {
        if (!read.persistent) throw read.error
        control.invalidate()
        return undefined
      }
      return { ...summary, content: read.content }
    },
  }))
}
