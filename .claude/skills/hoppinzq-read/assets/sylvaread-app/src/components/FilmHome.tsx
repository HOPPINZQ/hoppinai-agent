import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Button, Card, NoData, Tag, Title } from './island';
import {
  AlertTriangleIcon,
  ClockIcon,
  ExternalLinkIcon,
  FilmIcon,
  PlayIcon,
} from 'naive-icons';
import { ArticleBlock, ProjectBook } from '../types/bookSchema';

interface FilmHomeProps {
  book: ProjectBook;
}

type FilmEmbedBlock = Extract<ArticleBlock, { type: 'film_embed' }>;
type Beat = { id: string; title: string; at?: number };
type FilmInfo = FilmEmbedBlock & { slug: string };
type BridgeState = 'waiting' | 'ready' | 'none';

interface FilmReadyMessage {
  source: 'tutorial-film';
  evt: 'ready' | 'state';
  id?: string;
  beats?: Beat[];
}

// 只认书里声明的约定路径 films/<slug>/chNN/index.html：<slug> 是同一套纪录片的
// 系列目录，chNN 是其中一集。路径不规范就当作没有，绝不猜一个会 404 的地址。
function extractFilmSlug(src: string): string | null {
  const clean = src.split(/[?#]/)[0].replace(/^\/+/, '');
  const match = clean.match(/^films\/([^/]+)\/ch[^/]+\//);
  return match ? match[1] : null;
}

function collectFilms(book: ProjectBook): FilmInfo[] {
  const films: FilmInfo[] = [];
  const articles = book.chapters.flatMap((ch) => [
    ...ch.articles,
    ...(ch.subGroups?.flatMap((sg) => sg.articles) ?? []),
  ]);

  for (const article of articles) {
    for (const section of article.sections) {
      for (const block of section.blocks) {
        if (block.type !== 'film_embed') continue;
        const slug = extractFilmSlug(block.src);
        if (slug) films.push({ ...block, slug });
      }
    }
  }

  return films;
}

function collectFilmSlugs(films: FilmInfo[]): string[] {
  const slugs: string[] = [];
  const seen = new Set<string>();
  for (const film of films) {
    if (!seen.has(film.slug)) {
      seen.add(film.slug);
      slugs.push(film.slug);
    }
  }
  return slugs;
}

function resolveFromBase(path: string): string {
  return new URL(path.replace(/^\/+/, ''), document.baseURI).toString();
}

function formatDuration(seconds?: number): string | null {
  if (!seconds || !Number.isFinite(seconds) || seconds <= 0) return null;
  const total = Math.round(seconds);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`;
}

function formatBeatAt(at?: number): string {
  if (typeof at !== 'number' || !Number.isFinite(at) || at < 0) return '—';
  return `${Number.isInteger(at) ? at : at.toFixed(1)} 秒`;
}

export const FilmHome: React.FC<FilmHomeProps> = ({ book }) => {
  const films = useMemo(() => collectFilms(book), [book]);
  const slugs = useMemo(() => collectFilmSlugs(films), [films]);
  const [activeSlug, setActiveSlug] = useState<string | null>(slugs[0] ?? null);

  // 切书时回到这本书的第一套片子。iframe 的 key 同时绑定 book.id 与 slug，
  // 确保上一本书/上一套片子的画面不会残留。
  useEffect(() => {
    setActiveSlug(slugs[0] ?? null);
  }, [book.id, slugs]);

  const currentSlug =
    activeSlug && slugs.includes(activeSlug) ? activeSlug : slugs[0] ?? null;
  const film = useMemo(
    () => films.find((item) => item.slug === currentSlug) ?? null,
    [films, currentSlug]
  );

  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [bridgeState, setBridgeState] = useState<BridgeState>('waiting');
  const [readyBeats, setReadyBeats] = useState<Beat[] | null>(null);
  const [activeBeatId, setActiveBeatId] = useState<string | null>(null);
  const [jumpNote, setJumpNote] = useState<string | null>(null);
  const [posterFailed, setPosterFailed] = useState(false);

  // 换片/换书时把桥接状态归零；8 秒还没收到片子的 ready 就当作未接桥，
  // 分幕按钮据此给出人话提示，而不是静默无效。
  useEffect(() => {
    setBridgeState('waiting');
    setReadyBeats(null);
    setActiveBeatId(null);
    setJumpNote(null);
    setPosterFailed(false);
    const timer = window.setTimeout(() => {
      setBridgeState((prev) => (prev === 'ready' ? prev : 'none'));
    }, 8000);
    return () => window.clearTimeout(timer);
  }, [book.id, currentSlug, film?.src]);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      const frame = iframeRef.current;
      if (!frame || event.source !== frame.contentWindow) return;
      const data = event.data as FilmReadyMessage | null;
      if (!data || data.source !== 'tutorial-film') return;

      if (data.evt === 'ready' || data.evt === 'state') {
        setBridgeState('ready');
        setJumpNote(null);
      }
      if (data.evt === 'ready' && Array.isArray(data.beats)) {
        setReadyBeats(data.beats);
      }
      if (data.evt === 'state' && typeof data.id === 'string') {
        setActiveBeatId(data.id);
      }
    };

    window.addEventListener('message', onMessage);
    return () => window.removeEventListener('message', onMessage);
  }, []);

  if (!film || !currentSlug) {
    return (
      <div className="space-y-6">
        <header className="pb-4 border-b-2 border-[var(--island-line-light)]">
          <div className="flex items-center gap-2 mb-2">
            <Tag size="small" variant="soft" color="app-teal">
              随书分发的演示片
            </Tag>
          </div>
          <h1 className="font-editorial text-2xl sm:text-3xl font-extrabold text-[var(--island-ink)] flex items-center gap-2.5">
            <FilmIcon size={22} />
            <span>演示片 · {book.repoName}</span>
          </h1>
          <p className="text-xs font-medium text-[var(--island-ink-soft)] mt-1.5">
            这里汇集 {book.repoName} 各章的纪录片；下方直接播放书里声明的这一集，分幕表在播放器下方。
          </p>
        </header>
        <NoData
          size="large"
          bordered
          icon={<FilmIcon size={36} />}
          title="这本书还没有演示片"
          description="书卷里出现 film_embed 块后，这里会自动出现对应的系列页。"
        />
      </div>
    );
  }

  const resolvedSrc = resolveFromBase(film.src);
  const seriesUrl = resolveFromBase(`films/${currentSlug}/index.html`);
  const beats = film.beats && film.beats.length > 0 ? film.beats : readyBeats ?? [];
  const durationLabel = formatDuration(film.durationSeconds);
  const posterUrl = film.poster ? resolveFromBase(film.poster) : null;

  const postToFilm = (message: Record<string, unknown>) => {
    const win = iframeRef.current?.contentWindow;
    if (!win) return;
    const targetOrigin = new URL(resolvedSrc).origin;
    try {
      win.postMessage(message, targetOrigin);
    } catch {
      // file:// 下 origin 序列化成 "null"，个别浏览器不接受它作为 targetOrigin。
      // 片子是随书分发的可信静态资源，退回通配，避免整条指令被丢弃。
      win.postMessage(message, '*');
    }
  };

  const jumpToBeat = (beat: Beat) => {
    setActiveBeatId(beat.id);
    const seek: Record<string, unknown> = {
      source: 'tutorial-host',
      cmd: 'seek',
      beat: beat.id,
    };
    // at 是幕内秒（引擎 P.t 坐标，含 pre），不是全片绝对秒。
    if (typeof beat.at === 'number' && Number.isFinite(beat.at)) seek.t = beat.at;
    postToFilm(seek);
    postToFilm({ source: 'tutorial-host', cmd: 'play' });

    if (bridgeState === 'ready') {
      setJumpNote(null);
    } else if (bridgeState === 'none') {
      setJumpNote('此片未接桥：无法从外面跳到这一幕，请在画面里拖动进度条。');
    } else {
      setJumpNote('还在等片子就绪。若画面能播、这里一直点不动，就是此片未接桥。');
    }
  };

  return (
    <div className="space-y-6">
      <header className="pb-4 border-b-2 border-[var(--island-line-light)]">
        <div className="flex items-center gap-2 mb-2">
          <Tag size="small" variant="soft" color="app-teal">
            随书分发的演示片
          </Tag>
        </div>
        <h1 className="font-editorial text-2xl sm:text-3xl font-extrabold text-[var(--island-ink)] flex items-center gap-2.5">
          <FilmIcon size={22} />
          <span>演示片 · {book.repoName}</span>
        </h1>
        <p className="text-xs font-medium text-[var(--island-ink-soft)] mt-1.5">
          这里汇集 {book.repoName} 各章的纪录片；下方直接播放书里声明的这一集，分幕表在播放器下方。
        </p>
      </header>

      <div className="space-y-3">
        {slugs.length > 1 && (
          <div className="inline-flex flex-wrap items-center gap-1.5 p-1 rounded-[var(--island-radius-md)] bg-[var(--island-surface-soft)] border-2 border-[var(--island-line-light)]">
            {slugs.map((slug) => (
              <Button
                key={slug}
                type={slug === currentSlug ? 'primary' : 'text'}
                size="small"
                onClick={() => setActiveSlug(slug)}
              >
                <span className="whitespace-nowrap">{slug}</span>
              </Button>
            ))}
          </div>
        )}

        <Card style={{ padding: 0, overflow: 'hidden' }}>
          {/* 播放器帧是 1600×960 + 60 高的控制条，按 1600:1020 给 iframe 定高，
              画面正好铺满，不再在上下留出大块 letterbox 空白。 */}
          <iframe
            key={`${book.id}:${currentSlug}:${film.src}`}
            ref={iframeRef}
            src={resolvedSrc}
            title={`${film.title} 演示片`}
            allow="autoplay; fullscreen"
            className="block w-full aspect-[1600/1020] min-h-[340px] border-0 bg-[var(--island-ink)]"
          />
        </Card>

        {/* 信息区：全部字段来自当前书的 film_embed，不另设配置，避免两处真相 */}
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
          <Card style={{ padding: 0, overflow: 'hidden' }}>
            <div className="px-4 py-3 border-b-2 border-[var(--island-line-light)] bg-[var(--island-surface-soft)] flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <FilmIcon size={16} />
                <Title size="small" color="app-teal" variant="tab">
                  分幕
                </Title>
                <Tag size="small" variant="soft" color="app-yellow">
                  {beats.length} 幕
                </Tag>
              </div>
              {durationLabel && (
                <Tag size="small" variant="soft" color="app-teal">
                  <span className="inline-flex items-center gap-1 tabular-nums whitespace-nowrap">
                    <ClockIcon size={12} /> 全片 {durationLabel}
                  </span>
                </Tag>
              )}
            </div>

            {beats.length > 0 ? (
              <ol className="p-3 space-y-1.5">
                {beats.map((beat, idx) => {
                  const isActive = activeBeatId === beat.id;
                  return (
                    <li
                      key={`${beat.id}:${idx}`}
                      className="flex items-center gap-3 rounded-[14px] border-2 border-[var(--island-line-light)] bg-[var(--island-surface-soft)] px-3 py-2 transition-colors"
                    >
                      <span
                        className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full border-2 font-code text-[11px] font-bold tabular-nums ${
                          isActive
                            ? 'border-[var(--island-accent)] bg-[var(--island-accent-soft)] text-[var(--island-ink)]'
                            : 'border-[var(--island-line)] text-[var(--island-ink-soft)]'
                        }`}
                        aria-hidden="true"
                      >
                        {String(idx + 1).padStart(2, '0')}
                      </span>
                      <span className="min-w-0 flex-1 truncate text-sm font-bold text-[var(--island-ink)]">
                        {beat.title}
                      </span>
                      <span className="shrink-0 font-code text-[11px] font-medium tabular-nums text-[var(--island-ink-soft)]">
                        {formatBeatAt(beat.at)}
                      </span>
                      <Button
                        type={isActive ? 'primary' : 'default'}
                        size="small"
                        onClick={() => jumpToBeat(beat)}
                        icon={<PlayIcon size={13} />}
                        title={`跳到「${beat.title}」`}
                      >
                        跳转
                      </Button>
                    </li>
                  );
                })}
              </ol>
            ) : (
              <p className="px-4 py-6 text-xs font-medium text-[var(--island-ink-soft)]">
                这支片子的 film_embed 没有声明 beats，分幕表暂缺；仍可在画面里的进度条上拖动。
              </p>
            )}

            {jumpNote && (
              <div className="mx-3 mb-3 flex items-start gap-2 rounded-[14px] border-2 border-[var(--island-line-light)] bg-[var(--island-accent-soft)] px-3 py-2 text-[11px] font-semibold leading-relaxed text-[var(--island-ink)]">
                <AlertTriangleIcon size={14} className="mt-0.5 shrink-0" />
                <span>{jumpNote}</span>
              </div>
            )}
          </Card>

          <Card style={{ padding: 0, overflow: 'hidden' }}>
            {posterUrl && !posterFailed && (
              <img
                src={posterUrl}
                alt={`${film.title} 封面`}
                loading="lazy"
                onError={() => setPosterFailed(true)}
                className="block w-full aspect-video object-cover border-b-2 border-[var(--island-line-light)]"
              />
            )}
            <div className="p-4 space-y-3">
              <div>
                <Title size="small" color="app-teal" variant="tab">
                  {film.title}
                </Title>
                {film.caption && (
                  <p className="mt-2 text-xs font-medium leading-relaxed text-[var(--island-ink-soft)]">
                    {film.caption}
                  </p>
                )}
              </div>

              <div className="flex flex-wrap gap-1.5">
                {durationLabel && (
                  <Tag size="small" variant="soft" color="app-teal">
                    <span className="inline-flex items-center gap-1 tabular-nums">
                      <ClockIcon size={12} /> {durationLabel}
                    </span>
                  </Tag>
                )}
                <Tag size="small" variant="soft" color="app-yellow">
                  <span className="inline-flex items-center gap-1">
                    <FilmIcon size={12} /> {beats.length} 幕
                  </span>
                </Tag>
              </div>

              {film.credit && (
                <p className="border-t-2 border-[var(--island-line-light)] pt-2.5 text-[10px] font-medium leading-relaxed text-[var(--island-ink-soft)]">
                  素材与致谢：{film.credit}
                </p>
              )}

              <Button
                type="default"
                block
                size="small"
                icon={<ExternalLinkIcon size={14} />}
                onClick={() => window.open(seriesUrl, '_blank', 'noopener,noreferrer')}
              >
                在新窗口打开系列页
              </Button>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
};