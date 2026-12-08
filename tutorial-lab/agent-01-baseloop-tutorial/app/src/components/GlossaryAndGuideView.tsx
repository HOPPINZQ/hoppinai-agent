import React, { useState } from 'react';
import { Button, Card, NoData, Tag } from './island';
import {
  BookmarkIcon,
  CheckIcon,
  CopyIcon,
  TerminalIcon,
} from 'naive-icons';
import { ProjectBook } from '../types/bookSchema';
import { BotanicalLeafMark } from './BotanicalIllustrations';

interface GlossaryAndGuideViewProps {
  book: ProjectBook;
  onInspectFile: (filePath: string) => void;
}

export const GlossaryAndGuideView: React.FC<GlossaryAndGuideViewProps> = ({
  book,
  onInspectFile,
}) => {
  const [copiedCmd, setCopiedCmd] = useState<string | null>(null);

  const handleCopy = (cmd: string) => {
    navigator.clipboard.writeText(cmd);
    setCopiedCmd(cmd);
    setTimeout(() => setCopiedCmd(null), 1600);
  };

  return (
    <div className="space-y-10">
      <header className="pb-4 border-b-2 border-[var(--island-line-light)]">
        <div className="text-xs font-bold text-[var(--island-ink-soft)] mb-2">
          核心术语与本地运行指引
        </div>
        <h1 className="font-editorial text-2xl sm:text-3xl font-extrabold text-[var(--island-ink)] flex items-center gap-2.5">
          <BotanicalLeafMark className="w-6 h-6 text-[var(--island-accent)]" />
          <span>术语词典与环境搭建</span>
        </h1>
        <p className="text-xs font-medium text-[var(--island-ink-soft)] mt-1.5">
          快速对齐 {book.repoName} 中的领域黑话、架构约定与本地启动步骤
        </p>
      </header>

      {/* Prerequisites & Setup Steps */}
      <section className="space-y-4">
        <h2 className="font-editorial text-xl font-extrabold text-[var(--island-ink)] flex items-center gap-2">
          <TerminalIcon size={18} />
          本地环境启动步骤
        </h2>

        {book.entryGuide.prerequisites.length > 0 && (
          <div className="text-xs font-medium text-[var(--island-ink)] flex flex-wrap items-center gap-1.5">
            <span>前置依赖：</span>
            {book.entryGuide.prerequisites.map((prereq) => (
              <Tag key={prereq} size="small" variant="soft" color="app-teal">
                <span className="font-code">{prereq}</span>
              </Tag>
            ))}
          </div>
        )}

        <div className="space-y-3">
          {book.entryGuide.setupSteps.map((step, idx) => (
            <Card key={idx} style={{ padding: 16 }} className="space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <Tag size="small" variant="solid" color="app-teal">
                    <span className="tabular-nums">0{idx + 1}</span>
                  </Tag>
                  <span className="text-sm font-bold text-[var(--island-ink)]">
                    {step.title}
                  </span>
                </div>
                <Button
                  type={copiedCmd === step.command ? 'primary' : 'default'}
                  size="small"
                  onClick={() => handleCopy(step.command)}
                  icon={
                    copiedCmd === step.command ? (
                      <CheckIcon size={14} />
                    ) : (
                      <CopyIcon size={14} />
                    )
                  }
                >
                  {copiedCmd === step.command ? '已复制' : '复制命令'}
                </Button>
              </div>
              <pre className="p-3 rounded-[var(--island-radius-sm)] bg-[var(--island-surface-soft)] border-2 border-[var(--island-line-light)] font-code text-xs font-medium text-[var(--island-ink)] overflow-x-auto">
                {step.command}
              </pre>
              <p className="text-xs font-medium text-[var(--island-ink-soft)]">{step.note}</p>
            </Card>
          ))}
        </div>
      </section>

      {/* Domain Glossary */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-editorial text-xl font-extrabold text-[var(--island-ink)] flex items-center gap-2">
            <BookmarkIcon size={18} />
            领域术语与架构概念索引
          </h2>
          <Tag size="small" variant="soft" color="app-yellow">
            共 {book.glossary.length} 条
          </Tag>
        </div>

        {book.glossary.length > 0 ? (
          <Card style={{ padding: 0, overflow: 'hidden' }}>
            <div className="divide-y divide-[var(--island-line-light)]">
              {book.glossary.map((item, idx) => (
                <div key={idx} className="p-4 space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-editorial text-base font-bold text-[var(--island-ink)]">
                        {item.term}
                      </span>
                      <Tag size="small" variant="soft" color="app-orange">
                        {item.category}
                      </Tag>
                    </div>
                    {item.sourceFile && (
                      <Button
                        type="text"
                        size="small"
                        className="underline decoration-[var(--island-line)] underline-offset-2"
                        onClick={() => onInspectFile(item.sourceFile!)}
                        style={{ padding: 0, height: 'auto', justifyContent: 'flex-start' }}
                      >
                        <span className="font-code text-[11px]">{item.sourceFile}</span>
                      </Button>
                    )}
                  </div>
                  <p className="text-xs leading-relaxed font-medium text-[var(--island-ink)]">
                    {item.definition}
                  </p>
                </div>
              ))}
            </div>
          </Card>
        ) : (
          <NoData
            title="这本书还没有术语条目"
            description="生成书卷时会补充领域术语与架构概念。"
            bordered
          />
        )}
      </section>
    </div>
  );
};