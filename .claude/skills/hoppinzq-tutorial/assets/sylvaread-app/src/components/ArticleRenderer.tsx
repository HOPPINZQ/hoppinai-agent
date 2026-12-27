import React, { useEffect, useRef, useState } from 'react';
import { Button, Card, Tag } from './island';
import {
  ArrowLeftIcon,
  ArrowRightIcon,
  ArrowUpIcon,
  BookOpenIcon,
  ClockIcon,
  EyeIcon,
  FolderOpenIcon,
  TagIcon,
} from 'naive-icons';
import { ArticleBlock, BookArticle } from '../types/bookSchema';
import { ArchitectureDiagram } from './ArchitectureDiagram';
import { BotanicalCanopyBanner, BotanicalLeafMark } from './BotanicalIllustrations';
import { CallFlowStepper, CodeWalkthroughBlock } from './CodeWalkthrough';
import { FilmEmbed } from './FilmEmbed';

interface ArticleRendererProps {
  article: BookArticle;
  allArticles: BookArticle[];
  onSelectArticle: (articleId: string) => void;
  onInspectFile: (filePath: string) => void;
  onScrollTop: () => void;
}

function renderInlineRichText(text: string): React.ReactNode[] {
  // Split by **bold** or `code`
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return tokens.map((token, i) => {
    if (token.startsWith('**') && token.endsWith('**')) {
      return (
        <strong key={i} className="font-bold text-[var(--island-ink)]">
          {token.slice(2, -2)}
        </strong>
      );
    }
    if (token.startsWith('`') && token.endsWith('`')) {
      return (
        <code
          key={i}
          className="font-code text-[0.875em] px-1.5 py-0.5 mx-0.5 rounded-[12px] bg-[var(--island-surface-soft)] text-[var(--island-ink)] border border-[var(--island-line-light)]"
        >
          {token.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={i}>{token}</React.Fragment>;
  });
}

export const ArticleRenderer: React.FC<ArticleRendererProps> = ({
  article,
  allArticles,
  onSelectArticle,
  onInspectFile,
  onScrollTop,
}) => {
  // 「返回顶部」以前放在文章头部，只在该页顶部可见；长文滚到底后它早在视口上方几千像素，
  // 想回顶根本够不着。改为跟随真实滚动容器（App 里的 overflow-y-auto 阅读区）的浮动按钮：
  // 监听滚动父级而非 window，滚过 320px 才出现，sticky 定位在阅读区右下角。
  const articleRef = useRef<HTMLElement>(null);
  const [showBackTop, setShowBackTop] = useState(false);

  useEffect(() => {
    const node = articleRef.current;
    if (!node) return;
    let scroller: HTMLElement | null = node.parentElement;
    while (scroller && !/(auto|scroll)/.test(getComputedStyle(scroller).overflowY)) {
      scroller = scroller.parentElement;
    }
    if (!scroller) return;
    const onScroll = () => setShowBackTop(scroller!.scrollTop > 320);
    onScroll();
    scroller.addEventListener('scroll', onScroll, { passive: true });
    return () => scroller!.removeEventListener('scroll', onScroll);
  }, [article.id]);

  const prevArticle = article.prevArticleId
    ? allArticles.find((a) => a.id === article.prevArticleId)
    : undefined;
  const nextArticle = article.nextArticleId
    ? allArticles.find((a) => a.id === article.nextArticleId)
    : undefined;

  const renderBlock = (block: ArticleBlock, index: number) => {
    switch (block.type) {
      case 'prose':
        return (
          <div key={index} className="space-y-4">
            {block.paragraphs.map((p, pIdx) => (
              <p
                key={pIdx}
                className="text-[15.5px] leading-[1.82] font-medium text-[var(--island-ink)]"
              >
                {renderInlineRichText(p)}
              </p>
            ))}
          </div>
        );

      case 'callout':
        return (
          <Card
            key={index}
            type="dashed"
            style={{ margin: '24px 0', padding: 20 }}
          >
            <div className="flex items-center gap-2 text-xs font-bold text-[var(--island-ink)] mb-1.5">
              <BotanicalLeafMark className="w-4 h-4 text-[var(--island-accent)]" />
              <span>{block.title}</span>
            </div>
            <p className="text-[14px] leading-relaxed font-medium text-[var(--island-ink)]">
              {renderInlineRichText(block.body)}
            </p>
          </Card>
        );

      case 'architecture_diagram':
        return (
          <ArchitectureDiagram
            key={block.id || index}
            title={block.title}
            subtitle={block.subtitle}
            caption={block.caption}
            layers={block.layers}
            connections={block.connections}
            onNavigateArticle={onSelectArticle}
            onInspectFile={onInspectFile}
          />
        );

      case 'code_walkthrough':
        return (
          <CodeWalkthroughBlock
            key={index}
            title={block.title}
            filePath={block.filePath}
            language={block.language}
            startLine={block.startLine}
            summary={block.summary}
            code={block.code}
            annotations={block.annotations}
            onInspectFile={onInspectFile}
          />
        );

      case 'call_flow':
        return (
          <CallFlowStepper
            key={index}
            title={block.title}
            trigger={block.trigger}
            steps={block.steps}
            onInspectFile={onInspectFile}
          />
        );

      case 'comparison_table':
        return (
          <Card
            key={index}
            style={{ margin: '24px 0', padding: 0, overflow: 'hidden' }}
          >
            <div className="px-4 py-2.5 bg-[var(--island-surface-soft)] border-b-2 border-[var(--island-line-light)] text-xs font-bold text-[var(--island-ink)]">
              {block.title}
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-[var(--island-line-light)] text-[var(--island-ink-soft)]">
                    {block.headers.map((h, hIdx) => (
                      <th
                        key={hIdx}
                        className="px-4 py-2.5 font-bold whitespace-nowrap"
                      >
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--island-line-light)]">
                  {block.rows.map((row, rIdx) => (
                    <tr
                      key={rIdx}
                      className="hover:bg-[var(--island-surface-soft)] transition-colors"
                    >
                      {row.map((cell, cIdx) => (
                        <td
                          key={cIdx}
                          className={`px-4 py-2.5 leading-relaxed font-medium ${
                            cIdx === 0
                              ? 'font-bold text-[var(--island-ink)] whitespace-nowrap'
                              : 'text-[var(--island-ink)]'
                          }`}
                        >
                          {cell}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        );

      case 'file_responsibility_list':
        return (
          <Card
            key={index}
            style={{ margin: '24px 0', padding: 0, overflow: 'hidden' }}
          >
            <div className="px-4 py-2.5 border-b-2 border-[var(--island-line-light)] bg-[var(--island-surface-soft)] text-xs font-bold text-[var(--island-ink)]">
              {block.title}
            </div>
            <div className="divide-y divide-[var(--island-line-light)]">
              {block.items.map((item, idx) => (
                <div
                  key={idx}
                  className="px-4 py-3.5 flex flex-col sm:flex-row sm:items-start justify-between gap-3 hover:bg-[var(--island-surface-soft)] transition-colors"
                >
                  <div className="space-y-1 min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        type="text"
                        size="small"
                        className="underline decoration-[var(--island-line)] underline-offset-2"
                        onClick={() => onInspectFile(item.path)}
                        style={{
                          padding: 0,
                          height: 'auto',
                          justifyContent: 'flex-start',
                        }}
                      >
                        <span className="font-code text-xs font-semibold">
                          {item.path}
                        </span>
                      </Button>
                      <span className="text-[11px] text-[var(--island-ink-soft)]">·</span>
                      <span className="font-code text-[11px] font-semibold text-[var(--animal-warning-color-active)]">
                        {item.symbol}
                      </span>
                    </div>
                    <p className="text-xs leading-relaxed font-medium text-[var(--island-ink)]">
                      {item.keyDetail}
                    </p>
                  </div>
                  <Tag size="small" variant="soft" color="app-orange">
                    {item.role}
                  </Tag>
                </div>
              ))}
            </div>
          </Card>
        );

      case 'film_embed':
        return <FilmEmbed key={index} {...block} />;

      default:
        return null;
    }
  };

  return (
    <article ref={articleRef} className="relative pb-12">
      {/* Optional Botanical Canopy Hero Header */}
      <header className="relative overflow-hidden rounded-[var(--island-radius-lg)] mb-7">
        {article.hasBotanicalBanner && (
          <div className="absolute inset-0 opacity-80 pointer-events-none">
            <BotanicalCanopyBanner />
          </div>
        )}

        <div
          className={`relative z-10 ${
            article.hasBotanicalBanner
              ? 'px-5 py-6 sm:px-7 sm:py-7'
              : 'pb-5 border-b-2 border-[var(--island-line-light)]'
          }`}
        >
          <div className="flex items-center justify-between gap-4 mb-3">
            <Tag size="small" variant="soft" color="app-teal">
              {article.chapterTitle}
            </Tag>
          </div>

          <h1 className="font-editorial text-3xl sm:text-4xl font-extrabold text-[var(--island-ink)] tracking-tight text-balance">
            {article.title}
          </h1>

          {article.subtitle && (
            <p className="mt-2 text-sm font-medium text-[var(--island-ink-soft)] max-w-2xl">
              {article.subtitle}
            </p>
          )}

          <div className="mt-4 flex flex-wrap items-center gap-2 text-xs text-[var(--island-ink-soft)] tabular-nums">
            <Tag size="small" variant="soft" color="app-yellow">
              <span className="inline-flex items-center gap-1">
                <ClockIcon size={13} />
                {article.readingMinutes} 分钟
              </span>
            </Tag>
            <Tag size="small" variant="soft" color="app-teal">
              <span className="inline-flex items-center gap-1">
                <EyeIcon size={13} />
                {article.viewsLabel}
              </span>
            </Tag>
            <Tag size="small" variant="soft" color="app-orange">
              <span className="inline-flex items-center gap-1">
                <TagIcon size={13} />
                {article.scopeLabel}
              </span>
            </Tag>
            {article.difficulty && (
              <Tag size="small" variant="soft" color="app-teal">
                <span className="inline-flex items-center gap-1">
                  <BookOpenIcon size={13} />
                  {article.difficulty}
                </span>
              </Tag>
            )}
            <span className="font-medium">更新于 {article.updatedAt}</span>
          </div>
        </div>
      </header>

      {/* Lead Summary */}
      <p className="text-[16px] leading-[1.82] font-medium text-[var(--island-ink)] mb-8">
        {article.leadSummary}
      </p>

      {/* Main Article Sections */}
      <div className="space-y-10">
        {article.sections.map((section) => (
          <section key={section.id} id={section.id} className="scroll-mt-8">
            {section.level === 2 ? (
              <h2 className="font-editorial text-2xl font-extrabold text-[var(--island-ink)] flex items-center gap-2.5 mb-4 pb-2 border-b-2 border-[var(--island-line-light)] text-balance">
                <BotanicalLeafMark className="w-5 h-5 text-[var(--island-accent)] shrink-0" />
                <span>{section.title}</span>
              </h2>
            ) : (
              <h3 className="font-editorial text-xl font-bold text-[var(--island-ink)] mb-3 text-balance">
                {section.title}
              </h3>
            )}

            <div className="space-y-4">
              {section.blocks.map((block, bIdx) => renderBlock(block, bIdx))}
            </div>

            {section.sources && section.sources.length > 0 && (
              <div className="mt-4 flex flex-wrap items-baseline gap-x-3 gap-y-1.5 text-[12px] leading-relaxed text-[var(--island-ink-soft)]">
                <span className="font-bold uppercase tracking-wider shrink-0">Sources</span>
                {section.sources.map((src, sIdx) => (
                  <button
                    key={`${src.path}-${src.startLine}-${sIdx}`}
                    type="button"
                    onClick={() => onInspectFile(src.path)}
                    title={src.note ? `${src.note}（点击定位源码）` : `点击定位 ${src.path}`}
                    className="font-code text-[11.5px] px-1.5 py-0.5 rounded-[10px] bg-[var(--island-surface-soft)] border border-[var(--island-line-light)] hover:border-[var(--island-accent)] transition-colors text-left max-w-full truncate"
                  >
                    {src.path}#L{src.startLine}-L{src.endLine}
                  </button>
                ))}
              </div>
            )}
          </section>
        ))}
      </div>

      {/* Related Local Source Files */}
      {article.relatedFiles.length > 0 && (
        <section className="mt-12 pt-6 border-t-2 border-[var(--island-line-light)]">
          <h3 className="font-editorial text-base font-bold text-[var(--island-ink)] flex items-center gap-2 mb-3">
            <BookOpenIcon size={18} />
            本页涉及的核心本地文件
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {article.relatedFiles.map((file) => (
              <Card
                key={file.path}
                hoverable
                role="button"
                tabIndex={0}
                onClick={() => onInspectFile(file.path)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    onInspectFile(file.path);
                  }
                }}
                style={{ padding: 14 }}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-code text-xs font-semibold text-[var(--island-ink)] truncate">
                    {file.path}
                  </span>
                  <FolderOpenIcon size={15} />
                </div>
                <div className="text-xs font-medium text-[var(--island-ink-soft)] mt-1">
                  {file.role}
                </div>
              </Card>
            ))}
          </div>
        </section>
      )}

      {/* Book Page Footer Prev / Next Turn */}
      {(prevArticle || nextArticle) && (
        <nav
          aria-label="章节翻页"
          className="mt-10 pt-6 border-t-2 border-[var(--island-line-light)] grid grid-cols-1 sm:grid-cols-2 gap-4"
        >
          {prevArticle ? (
            <Card
              hoverable
              role="button"
              tabIndex={0}
              onClick={() => onSelectArticle(prevArticle.id)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  onSelectArticle(prevArticle.id);
                }
              }}
              style={{ padding: 16 }}
            >
              <div className="text-[11px] font-semibold text-[var(--island-ink-soft)] flex items-center gap-1">
                <ArrowLeftIcon size={13} />
                上一节
              </div>
              <div className="font-editorial text-base font-bold text-[var(--island-ink)] mt-1">
                {prevArticle.title}
              </div>
            </Card>
          ) : (
            <div />
          )}

          {nextArticle && (
            <Card
              hoverable
              role="button"
              tabIndex={0}
              onClick={() => onSelectArticle(nextArticle.id)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  onSelectArticle(nextArticle.id);
                }
              }}
              style={{ padding: 16, textAlign: 'right' }}
            >
              <div className="text-[11px] font-semibold text-[var(--island-ink-soft)] inline-flex items-center gap-1">
                下一节
                <ArrowRightIcon size={13} />
              </div>
              <div className="font-editorial text-base font-bold text-[var(--island-ink)] mt-1">
                {nextArticle.title}
              </div>
            </Card>
          )}
        </nav>
      )}

      {/* 浮动回顶：sticky 相对阅读区滚动视口定位，不跨到右侧目录栏，也不受移动端顶栏挤压 */}
      {showBackTop && (
        <div className="sticky bottom-4 z-20 flex justify-end pointer-events-none">
          <Button
            type="default"
            size="small"
            onClick={onScrollTop}
            icon={<ArrowUpIcon size={14} />}
            aria-label="返回顶部"
            className="pointer-events-auto"
          >
            返回顶部
          </Button>
        </div>
      )}
    </article>
  );
};