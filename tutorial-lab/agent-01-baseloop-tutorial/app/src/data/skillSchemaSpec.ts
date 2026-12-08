import { ProjectBook } from '../types/bookSchema';

export interface ValidationResult {
  valid: boolean;
  errors: string[];
  book?: ProjectBook;
}

export function validateProjectBookJson(rawText: string): ValidationResult {
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawText);
  } catch (err) {
    return {
      valid: false,
      errors: [`JSON 语法解析失败: ${err instanceof Error ? err.message : '未知错误'}`],
    };
  }

  if (!parsed || typeof parsed !== 'object') {
    return { valid: false, errors: ['根节点必须是一个 JSON 对象。'] };
  }

  const obj = parsed as Record<string, unknown>;
  const errors: string[] = [];

  const requiredStrings = ['id', 'title', 'repoName', 'summary'] as const;
  for (const key of requiredStrings) {
    if (typeof obj[key] !== 'string' || !(obj[key] as string).trim()) {
      errors.push(`缺少必填字符串字段: "${key}"`);
    }
  }

  if (!Array.isArray(obj.chapters) || obj.chapters.length === 0) {
    errors.push('必须包含至少一个章节分组 ("chapters" 非空数组)。');
  } else {
    obj.chapters.forEach((ch, idx) => {
      if (!ch || typeof ch !== 'object') {
        errors.push(`chapters[${idx}] 必须是对象。`);
        return;
      }
      const c = ch as Record<string, unknown>;
      if (typeof c.title !== 'string') errors.push(`chapters[${idx}].title 缺失。`);
      if (!Array.isArray(c.articles)) {
        errors.push(`chapters[${idx}].articles 必须是数组（可为空数组，但文章需放进 subGroups）。`);
      } else if (c.articles.length === 0) {
        // chapters 可以把文章全部放进 subGroups（App 侧 allArticles 会 flatMap 收集），
        // 但两者都为空就是真正的空章节，会导致首屏定位失败。
        const sgArticles = Array.isArray(c.subGroups)
          ? (c.subGroups as Record<string, unknown>[]).flatMap(
              (sg) => (Array.isArray(sg?.articles) ? (sg.articles as unknown[]) : [])
            )
          : [];
        if (sgArticles.length === 0) {
          errors.push(`chapters[${idx}] 没有任何文章（articles 与 subGroups 均为空）。`);
        }
      }
    });
  }

  if (!Array.isArray(obj.fileTree)) {
    errors.push('缺少 "fileTree" 目录树数组。');
  }

  if (errors.length > 0) {
    return { valid: false, errors };
  }

  const normalized: ProjectBook = {
    schemaVersion: typeof obj.schemaVersion === 'string' ? obj.schemaVersion : '1.0.0',
    id: String(obj.id),
    slug: typeof obj.slug === 'string' ? obj.slug : String(obj.id),
    title: String(obj.title),
    subtitle: typeof obj.subtitle === 'string' ? obj.subtitle : '',
    repoName: String(obj.repoName),
    languageStack: Array.isArray(obj.languageStack) ? obj.languageStack.map(String) : ['TypeScript'],
    license: typeof obj.license === 'string' ? obj.license : 'MIT',
    updatedAt: typeof obj.updatedAt === 'string' ? obj.updatedAt : new Date().toISOString().slice(0, 10),
    summary: String(obj.summary),
    quickMetrics:
      obj.quickMetrics && typeof obj.quickMetrics === 'object'
        ? {
            filesAnalyzed: Number((obj.quickMetrics as Record<string, unknown>).filesAnalyzed) || 12,
            coreModules: Number((obj.quickMetrics as Record<string, unknown>).coreModules) || 4,
            readingTimeMinutes: Number((obj.quickMetrics as Record<string, unknown>).readingTimeMinutes) || 20,
            entryPoints: Array.isArray((obj.quickMetrics as Record<string, unknown>).entryPoints)
              ? ((obj.quickMetrics as Record<string, unknown>).entryPoints as unknown[]).map(String)
              : ['src/index.ts'],
          }
        : {
            filesAnalyzed: 12,
            coreModules: 4,
            readingTimeMinutes: 20,
            entryPoints: ['src/index.ts'],
          },
    chapters: obj.chapters as ProjectBook['chapters'],
    fileTree: obj.fileTree as ProjectBook['fileTree'],
    glossary: Array.isArray(obj.glossary) ? (obj.glossary as ProjectBook['glossary']) : [],
    entryGuide:
      obj.entryGuide && typeof obj.entryGuide === 'object'
        ? (obj.entryGuide as ProjectBook['entryGuide'])
        : { prerequisites: [], setupSteps: [] },
  };

  return { valid: true, errors: [], book: normalized };
}
