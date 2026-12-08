import React, { useMemo, useState } from 'react';
import { Button, Card, NoData, Tag } from './island';
import {
  ArrowRightIcon,
  BookOpenIcon,
  ChevronDownIcon,
  ChevronRightIcon,
  FileCodeIcon,
  FolderIcon,
  FolderOpenIcon,
  GitBranchIcon,
} from 'naive-icons';
import { FileTreeNode, ProjectBook } from '../types/bookSchema';
import { BotanicalLeafMark } from './BotanicalIllustrations';

interface FileTreeExplorerProps {
  book: ProjectBook;
  initialSelectedPath?: string | null;
  onJumpToArticle: (articleId: string) => void;
}

function flattenFiles(nodes: FileTreeNode[]): FileTreeNode[] {
  const result: FileTreeNode[] = [];
  for (const n of nodes) {
    if (n.kind === 'file') result.push(n);
    if (n.children) result.push(...flattenFiles(n.children));
  }
  return result;
}

export const FileTreeExplorer: React.FC<FileTreeExplorerProps> = ({
  book,
  initialSelectedPath,
  onJumpToArticle,
}) => {
  const allFiles = useMemo(() => flattenFiles(book.fileTree), [book.fileTree]);
  const [selectedPath, setSelectedPath] = useState<string>(
    initialSelectedPath && allFiles.some((f) => f.path === initialSelectedPath)
      ? initialSelectedPath
      : allFiles[0]?.path ?? ''
  );
  const [expandedDirs, setExpandedDirs] = useState<Record<string, boolean>>(() => {
    const map: Record<string, boolean> = {};
    book.fileTree.forEach((n) => {
      if (n.kind === 'directory') map[n.path] = true;
    });
    return map;
  });

  const selectedFile = allFiles.find((f) => f.path === selectedPath) ?? allFiles[0];

  const toggleDir = (path: string) => {
    setExpandedDirs((prev) => ({ ...prev, [path]: !prev[path] }));
  };

  const renderNode = (node: FileTreeNode, depth = 0) => {
    if (node.kind === 'directory') {
      const isOpen = expandedDirs[node.path] ?? true;
      return (
        <div key={node.id}>
          <Button
            type="text"
            block
            onClick={() => toggleDir(node.path)}
            style={{
              justifyContent: 'flex-start',
              height: 'auto',
              minHeight: 34,
              padding: `7px 10px 7px ${depth * 14 + 10}px`,
              textAlign: 'left',
              fontWeight: 700,
            }}
          >
            <span className="flex w-full items-center gap-2 min-w-0">
              {isOpen ? <ChevronDownIcon size={14} /> : <ChevronRightIcon size={14} />}
              {isOpen ? <FolderOpenIcon size={16} /> : <FolderIcon size={16} />}
              <span className="truncate">{node.name}</span>
            </span>
          </Button>
          {isOpen && node.children && (
            <div className="space-y-0.5">
              {node.children.map((child) => renderNode(child, depth + 1))}
            </div>
          )}
        </div>
      );
    }

    const isSelected = selectedFile?.path === node.path;
    return (
      <Button
        key={node.id}
        type={isSelected ? 'primary' : 'text'}
        block
        onClick={() => setSelectedPath(node.path)}
        style={{
          justifyContent: 'flex-start',
          height: 'auto',
          minHeight: 34,
          padding: `7px 10px 7px ${depth * 14 + 28}px`,
          textAlign: 'left',
          fontWeight: 500,
        }}
      >
        <span className="flex w-full items-center gap-2 min-w-0">
          <FileCodeIcon size={14} />
          <span className="font-code truncate">{node.name}</span>
        </span>
      </Button>
    );
  };

  return (
    <div className="space-y-6">
      <header className="pb-4 border-b-2 border-[var(--island-line-light)]">
        <div className="text-xs font-bold text-[var(--island-ink-soft)] mb-2">
          项目目录拓扑与符号索引
        </div>
        <h1 className="font-editorial text-2xl sm:text-3xl font-extrabold text-[var(--island-ink)] flex items-center gap-2.5">
          <BotanicalLeafMark className="w-6 h-6 text-[var(--island-accent)]" />
          <span>{book.repoName} 文件树图谱</span>
        </h1>
        <p className="text-xs font-medium text-[var(--island-ink-soft)] mt-1.5">
          已索引 {book.quickMetrics.filesAnalyzed} 个源码文件 · 重点拆解 {allFiles.length} 个核心枢纽文件
        </p>
      </header>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Directory Tree */}
        <div className="lg:col-span-5">
          <Card
            className="island-scroll"
            style={{
              padding: 12,
              maxHeight: 540,
              overflowY: 'auto',
              display: 'flex',
              flexDirection: 'column',
              gap: 4,
            }}
          >
            {book.fileTree.map((node) => renderNode(node, 0))}
          </Card>
        </div>

        {/* File Inspector */}
        <div className="lg:col-span-7">
          {selectedFile ? (
            <Card style={{ padding: 20 }}>
              <div className="flex flex-wrap items-start justify-between gap-3 pb-3 border-b-2 border-[var(--island-line-light)]">
                <div className="min-w-0 space-y-1.5">
                  <div className="font-code text-sm font-bold text-[var(--island-ink)] break-all">
                    {selectedFile.path}
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Tag size="small" variant="soft" color="app-teal">
                      {selectedFile.language ?? 'text'}
                    </Tag>
                    <Tag size="small" variant="soft" color="app-yellow">
                      {selectedFile.linesOfCode ?? '—'} 行代码
                    </Tag>
                  </div>
                </div>

                {selectedFile.linkedArticleId && (
                  <Button
                    type="primary"
                    size="small"
                    onClick={() => onJumpToArticle(selectedFile.linkedArticleId!)}
                    icon={<BookOpenIcon size={15} />}
                  >
                    <span className="inline-flex items-center gap-1">
                      阅读关联章节
                      <ArrowRightIcon size={12} />
                    </span>
                  </Button>
                )}
              </div>

              {selectedFile.role && (
                <div className="mt-4">
                  <div className="text-[11px] font-bold text-[var(--island-ink-soft)] mb-1">
                    核心职责定位
                  </div>
                  <div className="text-sm font-bold text-[var(--island-ink)]">
                    {selectedFile.role}
                  </div>
                </div>
              )}

              {selectedFile.summary && (
                <div className="mt-4">
                  <div className="text-[11px] font-bold text-[var(--island-ink-soft)] mb-1">
                    设计说明
                  </div>
                  <p className="text-xs leading-relaxed font-medium text-[var(--island-ink)]">
                    {selectedFile.summary}
                  </p>
                </div>
              )}

              {selectedFile.exportedSymbols && selectedFile.exportedSymbols.length > 0 && (
                <div className="mt-4">
                  <div className="text-[11px] font-bold text-[var(--island-ink-soft)] mb-1.5">
                    关键导出符号
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {selectedFile.exportedSymbols.map((sym) => (
                      <Tag key={sym} size="small" variant="soft" color="app-teal">
                        <span className="font-code">{sym}</span>
                      </Tag>
                    ))}
                  </div>
                </div>
              )}

              {selectedFile.dependencies && selectedFile.dependencies.length > 0 && (
                <div className="mt-4">
                  <div className="text-[11px] font-bold text-[var(--island-ink-soft)] mb-1.5 flex items-center gap-1">
                    <GitBranchIcon size={14} />
                    上下游依赖模块
                  </div>
                  <div className="text-xs font-code font-medium text-[var(--island-ink)]">
                    {selectedFile.dependencies.join('  /  ')}
                  </div>
                </div>
              )}

              {selectedFile.snippet && (
                <div className="mt-4">
                  <div className="text-[11px] font-bold text-[var(--island-ink-soft)] mb-1.5">
                    核心入口片段
                  </div>
                  <pre className="p-3.5 rounded-[var(--island-radius-sm)] bg-[var(--island-surface-soft)] border-2 border-[var(--island-line-light)] font-code text-xs leading-relaxed font-medium text-[var(--island-ink)] overflow-x-auto">
                    {selectedFile.snippet}
                  </pre>
                </div>
              )}
            </Card>
          ) : (
            <NoData
              title="请选择一个源码文件"
              description="左侧目录树里的文件会在这里展开职责、符号与入口片段。"
              bordered
            />
          )}
        </div>
      </div>
    </div>
  );
};