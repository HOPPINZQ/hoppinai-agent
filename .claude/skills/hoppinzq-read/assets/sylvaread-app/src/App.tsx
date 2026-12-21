import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Button,
  Card,
  Input,
  IslandThemeProvider,
  NoData,
  Select,
  Tag,
  Title,
} from './components/island';
import {
  BookOpenIcon,
  BookshelfIcon,
  ChevronDownIcon,
  ChevronRightIcon,
  ChevronUpIcon,
  CloseIcon,
  FileCodeIcon,
  FilmIcon,
  MoonIcon,
  SearchIcon,
  SunIcon,
  TreeIcon,
} from 'naive-icons';
import { ArticleRenderer } from './components/ArticleRenderer';
import { DeskBooksQuillVignette } from './components/BotanicalIllustrations';
import { CommandSearchModal } from './components/CommandSearchModal';
import { FileTreeExplorer } from './components/FileTreeExplorer';
import { FilmHome } from './components/FilmHome';
import { GlossaryAndGuideView } from './components/GlossaryAndGuideView';
import { BUILT_IN_BOOKS } from './data/booksRegistry';
import { BookArticle } from './types/bookSchema';

type WorkspaceMode = 'reader' | 'file-tree' | 'glossary' | 'films';
type ThemeMode = 'light' | 'dark';

// 主题选择只记用户显式点过的那一次；没有记录时默认夜间主题（dark）。
// index.html 里的同步脚本用同一个 key、同一个默认值，首屏就不会先闪一下日间主题。
// v2：旧版首屏会自动把 light 写进旧 key，升 key 让升级后的默认 dark 生效一次。
const THEME_STORAGE_KEY = 'hoppinzq-read-theme-v2';

function readStoredTheme(): ThemeMode {
  try {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === 'light' || saved === 'dark') return saved;
  } catch {
    // 隐私模式禁用 localStorage 时静默回落到默认的夜间主题。
  }
  return 'dark';
}

const WORKSPACE_TABS: { id: WorkspaceMode; label: string }[] = [
  { id: 'reader', label: '精读正文' },
  { id: 'file-tree', label: '文件树图谱' },
  { id: 'glossary', label: '术语与启动' },
  { id: 'films', label: '演示片' },
];

export default function App() {
  const books = BUILT_IN_BOOKS;
  const [activeBookId, setActiveBookId] = useState<string>(BUILT_IN_BOOKS[0].id);
  const activeBook = useMemo(
    () => books.find((b) => b.id === activeBookId) ?? books[0],
    [books, activeBookId]
  );

  const allArticles = useMemo<BookArticle[]>(
    () =>
      activeBook.chapters.flatMap((c) => [
        ...c.articles,
        ...(c.subGroups?.flatMap((sg) => sg.articles) ?? []),
      ]),
    [activeBook]
  );

  const [activeArticleId, setActiveArticleId] = useState<string>(
    activeBook.chapters[0]?.articles[0]?.id ?? ''
  );
  const [workspaceMode, setWorkspaceMode] = useState<WorkspaceMode>('reader');
  const [inspectedFilePath, setInspectedFilePath] = useState<string | null>(null);
  const [expandedSubGroups, setExpandedSubGroups] = useState<Record<string, boolean>>({});
  const [sidebarFilter, setSidebarFilter] = useState('');
  const [activeSectionId, setActiveSectionId] = useState<string>('');
  const [isSearchOpen, setIsSearchOpen] = useState(false);
  const [isMobileDrawerOpen, setIsMobileDrawerOpen] = useState(false);
  const [theme, setTheme] = useState<ThemeMode>(readStoredTheme);

  const pageScrollRef = useRef<HTMLDivElement>(null);

  // data-theme 挂在 <html> 上，只切换 --animal-* 令牌；组件内部样式不碰。
  // 只在用户显式点击切换时写 localStorage，首屏默认值不落盘，方便以后调整默认主题。
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  const toggleTheme = () => {
    const next: ThemeMode = theme === 'dark' ? 'light' : 'dark';
    setTheme(next);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch {
      // 存不进去也不影响本次会话的主题。
    }
  };

  const activeArticle = useMemo(
    () => allArticles.find((a) => a.id === activeArticleId) ?? allArticles[0],
    [allArticles, activeArticleId]
  );

  // Initialize subGroup expansion & default article when switching books
  useEffect(() => {
    const nextExpanded: Record<string, boolean> = {};
    activeBook.chapters.forEach((ch) => {
      ch.subGroups?.forEach((sg) => {
        nextExpanded[sg.id] = sg.defaultOpen ?? true;
      });
    });
    setExpandedSubGroups(nextExpanded);
    const firstArt =
      activeBook.chapters[0]?.articles[0]?.id ??
      activeBook.chapters[0]?.subGroups?.[0]?.articles[0]?.id ??
      '';
    setActiveArticleId(firstArt);
    setInspectedFilePath(null);
    setSidebarFilter('');
  }, [activeBook]);

  // Keyboard shortcut Ctrl+K / Cmd+K
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setIsSearchOpen((prev) => !prev);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  // Scrollspy for right-hand "本文目录"
  useEffect(() => {
    if (workspaceMode !== 'reader' || !activeArticle) return;
    setActiveSectionId(activeArticle.sections[0]?.id ?? '');

    const container = pageScrollRef.current;
    if (!container) return;

    const handleScroll = () => {
      const containerTop = container.getBoundingClientRect().top;
      let currentId = activeArticle.sections[0]?.id ?? '';
      for (const sec of activeArticle.sections) {
        const el = document.getElementById(sec.id);
        if (el) {
          const offset = el.getBoundingClientRect().top - containerTop;
          if (offset <= 120) {
            currentId = sec.id;
          }
        }
      }
      setActiveSectionId(currentId);
    };

    container.addEventListener('scroll', handleScroll, { passive: true });
    return () => container.removeEventListener('scroll', handleScroll);
  }, [activeArticle, workspaceMode]);

  const handleSelectArticle = (articleId: string, sectionId?: string) => {
    setActiveArticleId(articleId);
    setWorkspaceMode('reader');
    setIsMobileDrawerOpen(false);
    setTimeout(() => {
      if (sectionId) {
        const el = document.getElementById(sectionId);
        if (el) {
          el.scrollIntoView({ behavior: 'smooth', block: 'start' });
          return;
        }
      }
      pageScrollRef.current?.scrollTo({ top: 0, behavior: 'smooth' });
    }, 50);
  };

  const handleInspectFile = (filePath: string) => {
    setInspectedFilePath(filePath);
    setWorkspaceMode('file-tree');
    setIsMobileDrawerOpen(false);
    setTimeout(() => {
      pageScrollRef.current?.scrollTo({ top: 0, behavior: 'smooth' });
    }, 30);
  };

  const scrollToTop = () => {
    pageScrollRef.current?.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const scrollToSection = (sectionId: string) => {
    const el = document.getElementById(sectionId);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
      setActiveSectionId(sectionId);
    }
  };

  const filteredChapters = useMemo(() => {
    const q = sidebarFilter.trim().toLowerCase();
    if (!q) return activeBook.chapters;

    const matchesArticle = (art: BookArticle, groupTitle: string) =>
      art.title.toLowerCase().includes(q) ||
      groupTitle.toLowerCase().includes(q) ||
      art.sections.some((s) => s.title.toLowerCase().includes(q));

    return activeBook.chapters
      .map((ch) => {
        const directMatches = ch.articles.filter((art) => matchesArticle(art, ch.title));
        const subGroupMatches = (ch.subGroups ?? [])
          .map((sg) => ({
            ...sg,
            articles: sg.articles.filter(
              (art) => matchesArticle(art, ch.title) || sg.title.toLowerCase().includes(q)
            ),
          }))
          .filter((sg) => sg.articles.length > 0);
        return {
          ...ch,
          articles: directMatches,
          subGroups: subGroupMatches,
        };
      })
      .filter((ch) => ch.articles.length > 0 || (ch.subGroups && ch.subGroups.length > 0));
  }, [activeBook.chapters, sidebarFilter]);

  const renderArticleButton = (art: BookArticle, indented = false) => {
    const isSelected = workspaceMode === 'reader' && activeArticle?.id === art.id;
    return (
      <li key={art.id}>
        <Button
          type={isSelected ? 'primary' : 'text'}
          block
          onClick={() => handleSelectArticle(art.id)}
          style={{
            justifyContent: 'flex-start',
            height: 'auto',
            minHeight: 32,
            padding: indented ? '6px 10px 6px 14px' : '6px 10px',
            textAlign: 'left',
          }}
        >
          <span className="flex w-full items-center justify-between gap-2">
            <span className="truncate leading-snug">{art.title}</span>
            {isSelected && <ChevronRightIcon size={14} />}
          </span>
        </Button>
      </li>
    );
  };

  const renderBookmarkSidebarContent = () => (
    <div className="flex flex-col h-full">
      {/* Top Book Cover / Project Switcher */}
      <div className="px-4 pt-4 pb-3 border-b border-[var(--island-line-light)] space-y-3">
        <div className="flex items-center gap-1.5 text-[11px] font-semibold text-[var(--island-ink-soft)] tabular-nums">
          <span className="inline-block h-1.5 w-1.5 rounded-full bg-[var(--island-accent)]" />
          上次更新: {activeBook.updatedAt}
        </div>

        {/* Project Switcher */}
        <div>
          {/* 无障碍命名交给 Select 自身的 aria-label：原先的 <label htmlFor> 指向的
              id 并不存在（桌面侧栏与移动抽屉双挂载时 id 还会撞车），是死关联。 */}
          <Select
            options={books.map((b) => ({ key: b.id, label: b.repoName }))}
            value={activeBook.id}
            onChange={(key) => {
              setActiveBookId(key);
              setWorkspaceMode('reader');
            }}
            aria-label="切换本地项目书卷"
            style={{ width: '100%' }}
          />
        </div>

        {/* In-book Chapter Filter */}
        <Input
          value={sidebarFilter}
          onChange={(e) => setSidebarFilter(e.target.value)}
          placeholder="过滤书签章节..."
          aria-label="过滤书签章节"
          prefix={<SearchIcon size={16} />}
          allowClear
          onClear={() => setSidebarFilter('')}
        />
      </div>

      {/* Clear 3-Level zread-style Directory */}
      <nav
        aria-label="书签目录"
        className="flex-1 overflow-y-auto px-3 py-4 space-y-5 island-scroll"
      >
        {filteredChapters.map((chapter) => (
          <div key={chapter.id} className="space-y-1">
            {/* Level 1: Bold Category Heading */}
            <div className="px-2 pb-1 flex items-center gap-1.5 text-[13.5px] font-bold text-[var(--island-ink)] tracking-tight">
              <span className="h-1.5 w-1.5 rounded-full bg-[var(--island-accent)] shrink-0" />
              {chapter.title}
            </div>

            {/* Level 2: Direct Articles */}
            {chapter.articles.length > 0 && (
              <ul className="space-y-1">
                {chapter.articles.map((art) => renderArticleButton(art, false))}
              </ul>
            )}

            {/* Level 2 & 3: Collapsible Sub-groups + Nested Articles */}
            {chapter.subGroups && chapter.subGroups.length > 0 && (
              <div className="space-y-1 pt-0.5">
                {chapter.subGroups.map((sg) => {
                  const isSearching = sidebarFilter.trim().length > 0;
                  const isOpen = isSearching ? true : (expandedSubGroups[sg.id] ?? true);
                  const containsActive =
                    workspaceMode === 'reader' &&
                    sg.articles.some((a) => a.id === activeArticle?.id);

                  return (
                    <div key={sg.id} className="pt-0.5">
                      <Button
                        type="text"
                        block
                        onClick={() =>
                          setExpandedSubGroups((prev) => ({
                            ...prev,
                            [sg.id]: !isOpen,
                          }))
                        }
                        style={{
                          justifyContent: 'flex-start',
                          height: 'auto',
                          minHeight: 32,
                          padding: '6px 10px',
                          fontWeight: 700,
                          color: containsActive
                            ? 'var(--island-ink)'
                            : 'var(--island-ink-soft)',
                        }}
                      >
                        <span className="flex w-full items-center justify-between gap-2">
                          <span className="truncate">{sg.title}</span>
                          {isOpen ? (
                            <ChevronUpIcon size={14} />
                          ) : (
                            <ChevronDownIcon size={14} />
                          )}
                        </span>
                      </Button>

                      {isOpen && (
                        <ul className="mt-1 pl-3 space-y-1">
                          {sg.articles.map((art) => renderArticleButton(art, true))}
                        </ul>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        ))}

        {filteredChapters.length === 0 && (
          <NoData
            size="small"
            variant="search"
            title="没有匹配的书签章节"
            description="换一个关键词再试试"
          />
        )}
      </nav>

      {/* Bottom Book Ledger Metrics */}
      <div className="px-4 py-3 border-t border-[var(--island-line-light)] text-[11px] text-[var(--island-ink-soft)] space-y-1.5 tabular-nums">
        <div className="flex flex-wrap gap-1.5">
          {activeBook.languageStack.slice(0, 3).map((stack) => (
            <Tag key={stack} size="small" variant="soft" color="app-teal">
              {stack}
            </Tag>
          ))}
        </div>
        <div className="font-medium text-[var(--island-ink)]">
          {activeBook.quickMetrics.filesAnalyzed} 个文件 · {activeBook.quickMetrics.coreModules} 个模块 · 约{' '}
          {activeBook.quickMetrics.readingTimeMinutes} 分钟
        </div>
      </div>
    </div>
  );

  return (
    <IslandThemeProvider mode={theme}>
      <div className="min-h-screen island-desk-bg flex flex-col relative overflow-x-hidden">
      {/* Top Navigation Bar */}
      <header className="w-full max-w-[1680px] mx-auto px-3 sm:px-6 lg:px-8 pt-4 pb-3 shrink-0 z-30">
        <Card
          style={{
            padding: '10px 16px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            // 8 是 390 宽度下三个区刚好不挤进圆角的安全间距；桌面有富余空间，
            // space-between 会把多出来的空隙继续分给导航，不受影响。
            gap: 8,
          }}
        >
          {/* Zone 1: Brand Title */}
          <div className="flex items-center gap-2 shrink-0">
            {/* 包一层 span 控制显隐：animal Button 的 .btn 自带 display，直接挂 lg:hidden
                会被样式表顺序盖掉，在桌面顶栏留一个打不开抽屉的汉堡按钮。 */}
            <span className="lg:hidden">
              <Button
                type="default"
                size="small"
                onClick={() => setIsMobileDrawerOpen(true)}
                aria-label="打开书架目录"
                icon={<BookshelfIcon size={16} />}
              >
                {/* 390 宽度顶栏要先放书名字标：窄屏只留书架图标（aria-label 仍在），
                    sm 以上再把「书架」文字放回来。 */}
                <span className="hidden sm:inline">书架</span>
              </Button>
            </span>
            {/* 字标即入口：原来「精读」胶囊与飘带绑的是同一个回到精读正文的行为，
                这里合并成一条可点的书名字标，窄屏换成令牌胶囊避免把顶栏挤破。 */}
            <a
              href="#top"
              onClick={(e) => {
                e.preventDefault();
                setWorkspaceMode('reader');
              }}
              className="inline-flex items-center whitespace-nowrap shrink-0 rounded-[50px] p-1 transition-colors duration-200 hover:bg-[var(--island-surface-soft)]"
              aria-label="hoppinzq-read，回到精读正文首页"
              title="回到精读正文首页"
            >
              {/* 窄屏不用飘带（中号飘带在 390 会挤掉检索），改成走令牌的字标胶囊：
                亮色是奶油底棕字，暗色是墨绿底暖沙字，两种主题都读得清。 */}
              <span className="sm:hidden inline-flex items-center rounded-[50px] bg-[var(--animal-primary-color-bg)] px-1.5 py-1 font-editorial text-[15px] font-extrabold tracking-tight text-[var(--animal-text-color)]">
                hoppinzq-read
              </span>
              <span className="hidden sm:inline-flex">
                <Title size="middle" color="app-teal" variant="ribbon">
                  hoppinzq-read
                </Title>
              </span>
            </a>
          </div>

          {/* Zone 2: 4 Single-line Navigation Links */}
          <nav
            aria-label="主工作区导航"
            className="hidden md:flex items-center gap-2 text-sm font-semibold"
          >
            {WORKSPACE_TABS.map((tab) => (
              <Button
                key={tab.id}
                type={workspaceMode === tab.id ? 'primary' : 'text'}
                onClick={() => setWorkspaceMode(tab.id)}
                icon={tab.id === 'films' ? <FilmIcon size={16} /> : undefined}
              >
                {tab.label}
              </Button>
            ))}
          </nav>

          {/* Zone 3: Theme Toggle + Primary Search Action */}
          <div className="flex items-center gap-2.5 shrink-0">
            <Button
              type="default"
              size="small"
              onClick={toggleTheme}
              icon={theme === 'dark' ? <SunIcon size={16} /> : <MoonIcon size={16} />}
              aria-label={theme === 'dark' ? '切换到亮色模式' : '切换到暗色模式'}
              title={theme === 'dark' ? '切换到亮色模式' : '切换到暗色模式'}
            />
            <Button
              type="primary"
              onClick={() => setIsSearchOpen(true)}
              icon={<SearchIcon size={16} />}
              aria-label="检索书卷"
            >
              <span className="hidden sm:inline">检索书卷 ⌘K</span>
            </Button>
          </div>
        </Card>
      </header>

      {/* Mobile Compact Mode Switcher */}
      <div className="md:hidden px-4 pb-2 flex items-center gap-2 overflow-x-auto">
        {WORKSPACE_TABS.map((tab) => (
          <Button
            key={tab.id}
            type={workspaceMode === tab.id ? 'primary' : 'default'}
            size="small"
            onClick={() => setWorkspaceMode(tab.id)}
          >
            {tab.label}
          </Button>
        ))}
      </div>

      {/* Main Island Workspace */}
      <main className="flex-1 w-full max-w-[1680px] mx-auto px-3 sm:px-6 lg:px-8 pb-6 pt-1 flex items-stretch gap-4 relative z-20 min-h-0">
        <div className="flex-1 flex items-stretch min-w-0 h-[calc(100vh-8rem)] min-h-[620px] gap-4">
          {/* Left Bookmark Page (Desktop) */}
          <aside className="hidden lg:flex flex-col w-[272px] shrink-0 min-h-0">
            <Card
              style={{
                padding: 0,
                width: '100%',
                height: '100%',
                overflow: 'hidden',
                display: 'flex',
                flexDirection: 'column',
              }}
            >
              {renderBookmarkSidebarContent()}
            </Card>
          </aside>

          {/* Central Reading Page */}
          <div
            ref={pageScrollRef}
            className="flex-1 min-w-0 rounded-[var(--island-radius-lg)] border-2 border-[var(--island-line)] island-surface overflow-y-auto island-scroll px-5 py-6 sm:px-9 sm:py-8 relative"
          >
            <div className="max-w-[980px] mx-auto">
              {workspaceMode === 'reader' && activeArticle && (
                <ArticleRenderer
                  article={activeArticle}
                  allArticles={allArticles}
                  onSelectArticle={handleSelectArticle}
                  onInspectFile={handleInspectFile}
                  onScrollTop={scrollToTop}
                />
              )}

              {workspaceMode === 'file-tree' && (
                <FileTreeExplorer
                  book={activeBook}
                  initialSelectedPath={inspectedFilePath}
                  onJumpToArticle={(articleId) => handleSelectArticle(articleId)}
                />
              )}

              {workspaceMode === 'glossary' && (
                <GlossaryAndGuideView
                  book={activeBook}
                  onInspectFile={handleInspectFile}
                />
              )}

              {workspaceMode === 'films' && (
                <FilmHome key={activeBook.id} book={activeBook} />
              )}
            </div>
          </div>
        </div>

        {/* Right Floating Margin Panel ("本文目录") + Desk Vignette */}
        <aside className="hidden xl:flex flex-col justify-between w-[252px] shrink-0 h-[calc(100vh-8rem)] min-h-[620px] gap-4">
          <Card
            style={{
              padding: 16,
              display: 'flex',
              flexDirection: 'column',
              gap: 12,
              maxHeight: '58%',
              overflowY: 'auto',
            }}
            className="island-scroll"
          >
            <div className="flex items-center gap-2 pb-2.5 border-b border-[var(--island-line-light)]">
              <BookOpenIcon size={16} className="text-[var(--island-accent)] shrink-0" />
              <Title size="small" color="app-teal" variant="tab">
                本文目录
              </Title>
            </div>

            {workspaceMode === 'reader' && activeArticle ? (
              <>
                <ul className="space-y-1">
                  {activeArticle.sections.map((sec) => {
                    const isActive = activeSectionId === sec.id;
                    return (
                      <li key={sec.id}>
                        <Button
                          type={isActive ? 'primary' : 'text'}
                          block
                          onClick={() => scrollToSection(sec.id)}
                          style={{
                            justifyContent: 'flex-start',
                            height: 'auto',
                            minHeight: 30,
                            padding: sec.level === 3 ? '5px 10px 5px 20px' : '5px 10px',
                            textAlign: 'left',
                            fontSize: 12,
                          }}
                        >
                          <span className="truncate">{sec.title}</span>
                        </Button>
                      </li>
                    );
                  })}
                </ul>

                {activeArticle.relatedFiles.length > 0 && (
                  <div className="pt-2.5 border-t border-[var(--island-line-light)] space-y-1.5">
                    <div className="text-[11px] font-semibold text-[var(--island-ink-soft)] flex items-center gap-1.5">
                      <TreeIcon size={14} />
                      本节关键源码
                    </div>
                    {activeArticle.relatedFiles.map((rf) => (
                      <Button
                        key={rf.path}
                        type="text"
                        size="small"
                        block
                        onClick={() => handleInspectFile(rf.path)}
                        title={rf.path}
                        style={{
                          justifyContent: 'flex-start',
                          height: 'auto',
                          padding: '5px 8px',
                          fontWeight: 500,
                        }}
                      >
                        <span className="flex w-full items-center gap-1.5 min-w-0 text-[11px]">
                          <FileCodeIcon size={13} />
                          <span className="font-code truncate">{rf.path.split('/').pop()}</span>
                        </span>
                      </Button>
                    ))}
                  </div>
                )}
              </>
            ) : (
              <div className="text-xs leading-relaxed text-[var(--island-ink-soft)] space-y-2">
                <p>
                  {workspaceMode === 'file-tree'
                    ? '正在浏览仓库文件树与导出符号关系。'
                    : workspaceMode === 'glossary'
                      ? '正在查阅项目术语词典与本地启动步骤。'
                      : '正在浏览本书配套的演示片目录。'}
                </p>
                <Button
                  type="text"
                  size="small"
                  className="underline decoration-[var(--island-line)] underline-offset-2"
                  onClick={() => setWorkspaceMode('reader')}
                  icon={<BookOpenIcon size={15} />}
                >
                  回到章节精读
                </Button>
              </div>
            )}
          </Card>

          {/* 动物岛风书堆插画（纯内联 SVG，配色全部走 --animal-* 令牌） */}
          <div className="flex justify-end items-end pt-2">
            <DeskBooksQuillVignette className="w-[235px] h-auto" />
          </div>
        </aside>
      </main>

      {/* Mobile Bookmark Drawer */}
      {isMobileDrawerOpen && (
        <div
          className="fixed inset-0 z-50 lg:hidden flex bg-[var(--animal-mask-bg)] backdrop-blur-[2px]"
          onClick={() => setIsMobileDrawerOpen(false)}
        >
          <Card
            style={{
              width: 296,
              maxWidth: '86vw',
              height: '100%',
              padding: 0,
              display: 'flex',
              flexDirection: 'column',
              overflow: 'hidden',
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-4 py-3 border-b border-[var(--island-line-light)] flex items-center justify-between">
              <Title size="small" color="app-teal" variant="tab">
                书签目录
              </Title>
              <Button
                type="text"
                size="small"
                onClick={() => setIsMobileDrawerOpen(false)}
                aria-label="关闭书签目录"
                icon={<CloseIcon size={16} />}
              />
            </div>
            <div className="flex-1 overflow-hidden">{renderBookmarkSidebarContent()}</div>
          </Card>
        </div>
      )}

      {/* Command Search Modal (Ctrl+K) */}
      <CommandSearchModal
        isOpen={isSearchOpen}
        onClose={() => setIsSearchOpen(false)}
        book={activeBook}
        onSelectArticle={handleSelectArticle}
        onSelectFile={handleInspectFile}
        onOpenGlossary={() => setWorkspaceMode('glossary')}
      />
      </div>
    </IslandThemeProvider>
  );
}