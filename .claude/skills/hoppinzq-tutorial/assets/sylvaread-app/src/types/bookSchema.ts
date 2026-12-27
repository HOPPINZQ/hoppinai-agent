export type DiagramNodeIcon =
  | 'client'
  | 'gateway'
  | 'server'
  | 'queue'
  | 'database'
  | 'cache'
  | 'lock'
  | 'auth'
  | 'module'
  | 'ai';

export interface DiagramNode {
  id: string;
  title: string;
  subtitle: string;
  techTag: string;
  icon: DiagramNodeIcon;
  filePath?: string;
  responsibility: string;
  keySymbols?: string[];
  targetArticleId?: string;
  offset?: { x: number; y: number };
}

export interface DiagramLayer {
  id: string;
  label: string;
  role: string;
  nodes: DiagramNode[];
}

export interface DiagramConnection {
  from: string;
  to: string;
  label: string;
  style?: 'solid' | 'dashed';
}

export interface CodeAnnotation {
  id: string;
  marker: string;
  lineStart: number;
  lineEnd: number;
  title: string;
  explanation: string;
  symbolName?: string;
}

export interface CallFlowStep {
  stepNumber: number;
  title: string;
  filePath: string;
  functionName: string;
  inputSummary: string;
  outputSummary: string;
  description: string;
}

export type ArticleBlock =
  | {
      type: 'prose';
      paragraphs: string[];
    }
  | {
      type: 'callout';
      variant: 'insight' | 'warning' | 'architecture';
      title: string;
      body: string;
    }
  | {
      type: 'architecture_diagram';
      id: string;
      title: string;
      subtitle: string;
      caption: string;
      layers: DiagramLayer[];
      connections: DiagramConnection[];
    }
  | {
      type: 'code_walkthrough';
      title: string;
      filePath: string;
      language: string;
      startLine: number;
      summary: string;
      code: string;
      annotations: CodeAnnotation[];
    }
  | {
      type: 'call_flow';
      title: string;
      trigger: string;
      steps: CallFlowStep[];
    }
  | {
      type: 'comparison_table';
      title: string;
      headers: string[];
      rows: string[][];
    }
  | {
      type: 'file_responsibility_list';
      title: string;
      items: {
        path: string;
        symbol: string;
        role: string;
        keyDetail: string;
      }[];
    }
  | {
      type: 'film_embed';
      title: string; // 片子标题
      src: string; // app 根相对、不带前导斜杠：films/<slug>/ch01/index.html
      caption?: string; // 一句话说明这支片子讲什么
      poster?: string; // 静帧：films/<slug>/img/cover.webp，同样根相对不带前导斜杠
      durationSeconds?: number; // 估计片长（校验侧给 ±15% 容差）
      height?: number; // iframe 高度 px；缺省按容器 16:9 自适应
      beats?: { id: string; title: string; at?: number }[]; // id=片子幕 id；at=幕内秒（含 pre）
      credit?: string; // 素材/音乐/来源致谢（片子离开原页面也要带）
    };

export interface BookSource {
  path: string;
  startLine: number;
  endLine: number;
  note?: string;
}

export interface ArticleSection {
  id: string;
  title: string;
  level: 2 | 3;
  /** 本节来源：真实文件 + 行号区间（zread 粒度要求每节至少一条） */
  sources?: BookSource[];
  blocks: ArticleBlock[];
}

export interface BookArticle {
  id: string;
  slug: string;
  chapterTitle: string;
  title: string;
  subtitle?: string;
  readingMinutes: number;
  viewsLabel: string;
  scopeLabel: string;
  updatedAt: string;
  hasBotanicalBanner?: boolean;
  leadSummary: string;
  /** 页面类型：overview/quick-start/pipeline/architecture/database/domain/reference/decisions/buzz */
  pageType?: string;
  difficulty?: 'Beginner' | 'Intermediate' | 'Advanced';
  sections: ArticleSection[];
  relatedFiles: {
    path: string;
    role: string;
  }[];
  prevArticleId?: string;
  nextArticleId?: string;
}

export interface BookSubGroup {
  id: string;
  title: string;
  defaultOpen?: boolean;
  articles: BookArticle[];
}

export interface BookChapterGroup {
  id: string;
  title: string;
  description: string;
  order: number;
  articles: BookArticle[];
  subGroups?: BookSubGroup[];
}

export interface FileTreeNode {
  id: string;
  name: string;
  path: string;
  kind: 'directory' | 'file';
  role?: string;
  language?: string;
  linesOfCode?: number;
  exportedSymbols?: string[];
  dependencies?: string[];
  summary?: string;
  snippet?: string;
  linkedArticleId?: string;
  children?: FileTreeNode[];
}

export interface GlossaryEntry {
  term: string;
  category: string;
  definition: string;
  sourceFile?: string;
}

export interface ProjectBook {
  schemaVersion: string;
  id: string;
  slug: string;
  title: string;
  subtitle: string;
  repoName: string;
  languageStack: string[];
  license: string;
  updatedAt: string;
  summary: string;
  quickMetrics: {
    filesAnalyzed: number;
    coreModules: number;
    readingTimeMinutes: number;
    entryPoints: string[];
  };
  chapters: BookChapterGroup[];
  fileTree: FileTreeNode[];
  glossary: GlossaryEntry[];
  entryGuide: {
    prerequisites: string[];
    setupSteps: {
      title: string;
      command: string;
      note: string;
    }[];
  };
}
