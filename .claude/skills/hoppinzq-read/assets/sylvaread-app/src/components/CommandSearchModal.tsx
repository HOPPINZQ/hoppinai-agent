import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Button, Card, Input, NoData, Tag } from './island';
import {
  BookOpenIcon,
  CloseIcon,
  FileCodeIcon,
  HashIcon,
  SearchIcon,
} from 'naive-icons';
import { FileTreeNode, ProjectBook } from '../types/bookSchema';

interface SearchResultItem {
  id: string;
  kind: 'article' | 'section' | 'file' | 'glossary';
  title: string;
  subtitle: string;
  articleId?: string;
  sectionId?: string;
  filePath?: string;
}

interface CommandSearchModalProps {
  isOpen: boolean;
  onClose: () => void;
  book: ProjectBook;
  onSelectArticle: (articleId: string, sectionId?: string) => void;
  onSelectFile: (filePath: string) => void;
  onOpenGlossary: () => void;
}

function collectFiles(nodes: FileTreeNode[]): FileTreeNode[] {
  const out: FileTreeNode[] = [];
  for (const n of nodes) {
    if (n.kind === 'file') out.push(n);
    if (n.children) out.push(...collectFiles(n.children));
  }
  return out;
}

export const CommandSearchModal: React.FC<CommandSearchModalProps> = ({
  isOpen,
  onClose,
  book,
  onSelectArticle,
  onSelectFile,
  onOpenGlossary,
}) => {
  const [query, setQuery] = useState('');
  const inputWrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (isOpen) {
      setQuery('');
      setTimeout(
        () => inputWrapRef.current?.querySelector('input')?.focus(),
        40
      );
    }
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isOpen, onClose]);

  const index = useMemo<SearchResultItem[]>(() => {
    const items: SearchResultItem[] = [];
    for (const ch of book.chapters) {
      const chapterArticles = [
        ...ch.articles,
        ...(ch.subGroups?.flatMap((sg) => sg.articles) ?? []),
      ];
      for (const art of chapterArticles) {
        items.push({
          id: `art-${art.id}`,
          kind: 'article',
          title: art.title,
          subtitle: `${art.chapterTitle} · ${art.leadSummary.slice(0, 60)}...`,
          articleId: art.id,
        });
        for (const sec of art.sections) {
          items.push({
            id: `sec-${art.id}-${sec.id}`,
            kind: 'section',
            title: sec.title,
            subtitle: `${art.title} · 章节锚点`,
            articleId: art.id,
            sectionId: sec.id,
          });
        }
      }
    }
    for (const file of collectFiles(book.fileTree)) {
      items.push({
        id: `file-${file.path}`,
        kind: 'file',
        title: file.name,
        subtitle: `${file.path}${file.role ? ` · ${file.role}` : ''}`,
        filePath: file.path,
      });
    }
    for (const term of book.glossary) {
      items.push({
        id: `term-${term.term}`,
        kind: 'glossary',
        title: term.term,
        subtitle: `术语 · ${term.definition.slice(0, 60)}...`,
      });
    }
    return items;
  }, [book]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return index.slice(0, 10);
    return index
      .filter(
        (item) =>
          item.title.toLowerCase().includes(q) ||
          item.subtitle.toLowerCase().includes(q)
      )
      .slice(0, 14);
  }, [index, query]);

  if (!isOpen) return null;

  const handleSelect = (item: SearchResultItem) => {
    if (item.kind === 'file' && item.filePath) {
      onSelectFile(item.filePath);
    } else if (item.kind === 'glossary') {
      onOpenGlossary();
    } else if (item.articleId) {
      onSelectArticle(item.articleId, item.sectionId);
    }
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center pt-[12vh] px-4 bg-[var(--animal-mask-bg)] backdrop-blur-[2px]"
      onClick={onClose}
    >
      <Card
        style={{
          width: '100%',
          maxWidth: 640,
          padding: 0,
          overflow: 'hidden',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-3 px-4 py-3.5 border-b-2 border-[var(--island-line-light)]">
          <SearchIcon size={18} className="shrink-0" />
          <div ref={inputWrapRef} className="flex-1 min-w-0">
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={`在《${book.repoName}》中检索章节、源码文件、符号或术语...`}
              aria-label="检索书卷"
            />
          </div>
          <Button
            type="text"
            size="small"
            onClick={onClose}
            aria-label="关闭检索框"
            icon={<CloseIcon size={16} />}
          />
        </div>

        <div className="max-h-[55vh] overflow-y-auto p-2 space-y-1 island-scroll">
          {filtered.length === 0 ? (
            <div className="py-4">
              <NoData
                size="small"
                variant="search"
                title={`未找到匹配 "${query}" 的章节或源码文件`}
                description="试试更短的关键词，或直接检索术语。"
              />
            </div>
          ) : (
            filtered.map((item) => (
              <Button
                key={item.id}
                type="text"
                block
                onClick={() => handleSelect(item)}
                style={{
                  justifyContent: 'flex-start',
                  height: 'auto',
                  padding: '10px 12px',
                  textAlign: 'left',
                }}
              >
                <span className="flex w-full items-start gap-3 min-w-0">
                  <span className="mt-0.5 shrink-0">
                    {item.kind === 'file' ? (
                      <FileCodeIcon size={16} />
                    ) : item.kind === 'section' ? (
                      <HashIcon size={16} />
                    ) : item.kind === 'glossary' ? (
                      <Tag size="small" variant="soft" color="app-yellow">
                        词
                      </Tag>
                    ) : (
                      <BookOpenIcon size={16} />
                    )}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-bold text-[var(--island-ink)] truncate">
                      {item.title}
                    </span>
                    <span className="block text-xs font-medium text-[var(--island-ink-soft)] truncate mt-0.5">
                      {item.subtitle}
                    </span>
                  </span>
                </span>
              </Button>
            ))
          )}
        </div>
      </Card>
    </div>
  );
};