import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Button, Card, Tag, Title } from './island';
import {
  AlertTriangleIcon,
  ClockIcon,
  ExternalLinkIcon,
  FilmIcon,
  PlayIcon,
  RefreshIcon,
  SpinnerIcon,
  VolumeXIcon,
} from 'naive-icons';
import type { ArticleBlock } from '../types/bookSchema';

// 直接复用 schema 里 film_embed 的字段定义，避免组件 props 与数据契约各写一份、日后漂移。
// type 由 ArticleRenderer 的 switch 消费，组件本身不需要。
type FilmEmbedProps = Omit<Extract<ArticleBlock, { type: 'film_embed' }>, 'type'>;

type Phase = 'idle' | 'loading' | 'ready' | 'playing' | 'paused' | 'degraded' | 'error';

interface ReadyBeat {
  id: string;
  title: string;
  pre?: number;
}

interface FilmReadyMessage {
  source: 'tutorial-film';
  evt: 'ready';
  beats?: ReadyBeat[];
  durations?: number[];
}

interface FilmStateMessage {
  source: 'tutorial-film';
  evt: 'state';
  i?: number;
  id?: string;
  t?: number;
  end?: number;
  playing?: boolean;
  started?: boolean;
  done?: boolean;
  afail?: boolean;
  ctx?: string;
}

const READY_TIMEOUT_MS = 12000;
const PRELOAD_MARGIN = '200px';

const PHASE_LABEL: Record<Phase, string> = {
  idle: '点击装载',
  loading: '装载中',
  ready: '已就绪',
  playing: '播放中',
  paused: '已暂停',
  degraded: '未接桥',
  error: '未装载',
};

const PHASE_DOT: Record<Phase, string> = {
  idle: 'bg-[var(--island-ink-disabled)]',
  loading: 'bg-[var(--island-warning)] animate-pulse',
  ready: 'bg-[var(--island-accent)]',
  playing: 'bg-[var(--island-accent)] animate-pulse',
  paused: 'bg-[var(--animal-warning-color-active)]',
  degraded: 'bg-[var(--island-warning)]',
  error: 'bg-[var(--island-danger)]',
};

const PHASE_TAG_COLOR: Record<
  Phase,
  'default' | 'app-teal' | 'app-yellow' | 'app-red'
> = {
  idle: 'default',
  loading: 'app-yellow',
  ready: 'app-teal',
  playing: 'app-teal',
  paused: 'app-yellow',
  degraded: 'app-yellow',
  error: 'app-red',
};

function resolveFromBase(path: string): string {
  // import.meta.env.BASE_URL 默认是 '/'，它不是绝对 URL，直接当 new URL 的 base 会抛
  // "Invalid URL"；先用 document.baseURI 把它绝对化，将来部署到子路径时也照样成立。
  const base = new URL(import.meta.env.BASE_URL || '/', document.baseURI);
  return new URL(path.replace(/^\/+/, ''), base).toString();
}

function deriveCoverPath(src: string): string | undefined {
  // 约定布局 films/<slug>/chNN/index.html 对应 films/<slug>/img/cover.webp。
  // 路径层级不够就承认推不出来，交给纯色占位块，绝不猜一个必然 404 的地址。
  const clean = src.replace(/^\/+/, '').split(/[?#]/)[0];
  if ((clean.match(/\//g) ?? []).length < 3) return undefined;
  const chapterDir = clean.slice(0, clean.lastIndexOf('/'));
  const filmRoot = chapterDir.slice(0, chapterDir.lastIndexOf('/'));
  if (!filmRoot) return undefined;
  return `${filmRoot}/img/cover.webp`;
}

function formatDuration(seconds?: number): string | null {
  if (!seconds || !Number.isFinite(seconds) || seconds <= 0) return null;
  const total = Math.round(seconds);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`;
}

export const FilmEmbed: React.FC<FilmEmbedProps> = ({
  title,
  src,
  caption,
  poster,
  durationSeconds,
  height,
  beats,
  credit,
}) => {
  const resolvedSrc = resolveFromBase(src);
  const posterPath = poster?.trim() || deriveCoverPath(src);
  const frameHeight =
    typeof height === 'number' && Number.isFinite(height) && height > 0 ? height : undefined;

  const frameRef = useRef<HTMLDivElement>(null);
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const readyBeatsRef = useRef<ReadyBeat[] | null>(null);
  // onLoad 对 404 错误页也会触发，所以它只能证明“iframe 加载完成了”，不能证明片子存在。
  // 两个 ref 分开记：loaded 决定超时后是 degraded 还是 error，srcMissing 由 HEAD 探测给出。
  const iframeLoadedRef = useRef(false);
  const srcMissingRef = useRef(false);

  const [stateSrc, setStateSrc] = useState(src);
  const [phase, setPhase] = useState<Phase>('idle');
  const [inView, setInView] = useState(false);
  const [activated, setActivated] = useState(false);
  const [mountKey, setMountKey] = useState(0);
  const [readyBeats, setReadyBeats] = useState<ReadyBeat[] | null>(null);
  const [filmDurations, setFilmDurations] = useState<number[] | null>(null);
  const [activeBeatId, setActiveBeatId] = useState<string | null>(null);
  const [soundHint, setSoundHint] = useState(false);
  const [posterFailed, setPosterFailed] = useState(false);

  // App.tsx 的 ArticleRenderer 没有带 key：切换文章时可能复用同一个 FilmEmbed 实例。
  // 在 render 阶段发现 src 变了就整体归零（而不是等 useEffect），否则新 src 会先套着旧
  // 状态挂载一次 iframe，把下一支片子的音频提前拉下来。
  if (stateSrc !== src) {
    setStateSrc(src);
    setPhase('idle');
    setActivated(false);
    setReadyBeats(null);
    setFilmDurations(null);
    setActiveBeatId(null);
    setSoundHint(false);
    setPosterFailed(false);
    setMountKey((key) => key + 1);
  }

  useEffect(() => {
    readyBeatsRef.current = readyBeats;
  }, [readyBeats]);

  // 进视口才允许挂 iframe（rootMargin 提前 200px）；只触发一次，
  // 读到一半滚走不卸载，避免把正在播放的音频掐断。
  useEffect(() => {
    setInView(false);
    const el = frameRef.current;
    if (!el || typeof IntersectionObserver === 'undefined') {
      setInView(true);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setInView(true);
          observer.disconnect();
        }
      },
      { rootMargin: PRELOAD_MARGIN }
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [src]);

  const fail = useCallback(() => {
    setSoundHint(false);
    setPhase((prev) => (prev === 'error' ? prev : 'error'));
  }, []);

  // 12 秒没 ready 时分两种收场：
  // - iframe 已经 onLoad（且 HEAD 没判定 404）→ degraded：画面保留、可以继续播，只是没有幕桥；
  // - iframe 从未 load、onError、或 HEAD 明确 404 → error：换成失败占位。
  // papermorph 现存的片子大多没接桥，不能因为收不到 ready 就把能看的画面卸载掉。
  const handleHandshakeTimeout = useCallback(() => {
    setSoundHint(false);
    setPhase((prev) => {
      if (prev === 'error' || prev === 'degraded') return prev;
      if (srcMissingRef.current) return 'error';
      return iframeLoadedRef.current ? 'degraded' : 'error';
    });
  }, []);

  // 依赖里不放 phase，避免 state 消息反复重排而不断重置这 12 秒。
  useEffect(() => {
    if (!activated || readyBeats !== null) return;
    const timer = window.setTimeout(handleHandshakeTimeout, READY_TIMEOUT_MS);
    return () => window.clearTimeout(timer);
  }, [activated, readyBeats, handleHandshakeTimeout, mountKey]);

  // src 404 必须仍进 error，但 iframe 的 onLoad 分辨不出 404 错误页，所以激活时做一次
  // HEAD 探测：只有 404/410 才判“片子不存在”，CORS/网络探测失败不在此下结论。
  useEffect(() => {
    if (!activated) return;
    const controller = new AbortController();
    fetch(resolvedSrc, { method: 'HEAD', signal: controller.signal })
      .then((response) => {
        if (controller.signal.aborted) return;
        if (response.status === 404 || response.status === 410) {
          srcMissingRef.current = true;
          fail();
        }
      })
      .catch(() => {
        // 跨源/CORS/网络探测失败不作为 404 证据，交给 12 秒超时按 onLoad 分支。
      });
    return () => controller.abort();
  }, [activated, resolvedSrc, mountKey, fail]);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      const frame = iframeRef.current;
      // 只认自己这个 iframe 发来的消息；跨源托管时 origin 会变，
      // 用 source 窗口引用比只校验 origin 更可靠。
      if (!frame || event.source !== frame.contentWindow) return;
      const data = event.data as FilmReadyMessage | FilmStateMessage | null;
      if (!data || data.source !== 'tutorial-film') return;

      if (data.evt === 'ready') {
        const received = data.beats ?? [];
        readyBeatsRef.current = received;
        setReadyBeats(received);
        setFilmDurations(data.durations ?? null);
        // 如果 state 先到（片子已经在播），别把阶段倒回 ready。
        setPhase((prev) => (prev === 'playing' ? prev : 'ready'));
        return;
      }

      if (data.evt === 'state') {
        const beatId =
          typeof data.id === 'string'
            ? data.id
            : typeof data.i === 'number'
              ? readyBeatsRef.current?.[data.i]?.id
              : undefined;
        if (beatId) setActiveBeatId(beatId);

        const playing = data.playing === true;
        setPhase((prev) => {
          // degraded 是“没收到 ready”的诊断，不能因为片子自己在画面里播起来就丢掉；
          // 只有 ready 消息才能把它升级成 ready/playing。
          if (prev === 'degraded' && readyBeatsRef.current === null) return 'degraded';
          if (playing) return 'playing';
          if (prev === 'loading' || prev === 'idle' || prev === 'error') return prev;
          return 'paused';
        });

        // 只有“浏览器把音频挂起”才提示点画面：
        // running = 正常出声；suspended = 被自动播放策略挂起；none = 片子本来就没有音频。
        // none 不提示，否则一支无声片会被误报成“坏了”。
        setSoundHint(
          playing && (data.afail === true || data.ctx === 'suspended')
        );
      }
    };

    window.addEventListener('message', onMessage);
    return () => window.removeEventListener('message', onMessage);
  }, []);

  const postToFilm = useCallback(
    (message: Record<string, unknown>) => {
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
    },
    [resolvedSrc]
  );

  const handleActivate = () => {
    // 点击本身就是用户手势：立刻标记进视口并开始装载，不等 IntersectionObserver 回调。
    iframeLoadedRef.current = false;
    srcMissingRef.current = false;
    setInView(true);
    setActivated(true);
    setPhase('loading');
  };

  const handleRetry = () => {
    readyBeatsRef.current = null;
    iframeLoadedRef.current = false;
    srcMissingRef.current = false;
    setReadyBeats(null);
    setFilmDurations(null);
    setActiveBeatId(null);
    setSoundHint(false);
    setPosterFailed(false);
    setMountKey((key) => key + 1);
    setPhase('loading');
  };

  const jumpToBeat = (beat: { id: string; title: string; at?: number }) => {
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
  };

  const bookBeatById = new Map((beats ?? []).map((beat) => [beat.id, beat]));
  // 片子报上来的 beat 是权威的 id/title；at 仍从书里的 beats 按 id 合并回来。
  // ready 里 beats 为空时退回书里声明的 beats，避免一支没报幕的片子把 chips 全弄丢。
  const readyBeatList = readyBeats && readyBeats.length > 0 ? readyBeats : null;
  const chipBeats: { id: string; title: string; at?: number }[] = readyBeatList
    ? readyBeatList.map((beat) => ({
        id: beat.id,
        title: beat.title,
        at: bookBeatById.get(beat.id)?.at,
      }))
    : (beats ?? []);
  const ready = readyBeats !== null;
  const durationLabel = formatDuration(
    durationSeconds ??
      (filmDurations && filmDurations.length > 0
        ? filmDurations.reduce(
            (sum, value) => sum + (Number.isFinite(value) ? value : 0),
            0
          )
        : undefined)
  );
  const posterSrc = posterPath ? resolveFromBase(posterPath) : null;
  const showPosterImage = Boolean(posterSrc) && !posterFailed;
  const iframeMounted = activated && inView && phase !== 'error';

  return (
    <figure className="my-6">
      <Card style={{ margin: 0, padding: 0, overflow: 'hidden' }}>
        {/* Header: 标题 + 状态 + 片长 */}
        <div className="px-4 py-3 border-b-2 border-[var(--island-line-light)] bg-[var(--island-surface-soft)] flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <FilmIcon size={16} />
            <Title size="small" color="app-teal" variant="tab">
              <span className="truncate">{title}</span>
            </Title>
          </div>
          <div className="flex items-center gap-2 shrink-0 text-[11px] font-medium text-[var(--island-ink-soft)]">
            <Tag size="small" variant="soft" color={PHASE_TAG_COLOR[phase]}>
              <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
                <span className={`w-1.5 h-1.5 rounded-full ${PHASE_DOT[phase]}`} aria-hidden="true" />
                {PHASE_LABEL[phase]}
              </span>
            </Tag>
            {durationLabel && (
              <span className="inline-flex items-center gap-1 tabular-nums whitespace-nowrap">
                <ClockIcon size={13} /> 约 {durationLabel}
              </span>
            )}
          </div>
        </div>

        <div className="p-3 sm:p-4">
          {/* 16:9 容器；height 给了就固定高度 */}
          <div
            ref={frameRef}
            className={`relative w-full overflow-hidden rounded-[var(--island-radius-md)] border-2 border-[var(--island-line)] bg-[var(--island-ink)] ${
              frameHeight ? '' : 'aspect-video'
            }`}
            style={frameHeight ? { height: frameHeight } : undefined}
          >
            {/* 未点击时只显示海报，不创建 iframe，省掉片子的音频流量 */}
            {!activated && (
              <Card
                role="button"
                tabIndex={0}
                onClick={handleActivate}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    handleActivate();
                  }
                }}
                aria-label={`播放演示片：${title}`}
                style={{
                  position: 'absolute',
                  inset: 0,
                  padding: 0,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  overflow: 'hidden',
                  cursor: 'pointer',
                }}
              >
                {showPosterImage ? (
                  <img
                    src={posterSrc ?? undefined}
                    alt={`${title} 封面静帧`}
                    loading="lazy"
                    onError={() => setPosterFailed(true)}
                    className="absolute inset-0 w-full h-full object-cover opacity-95 transition-transform duration-300 hover:scale-[1.02] hover:opacity-100"
                  />
                ) : (
                  <div
                    className="absolute inset-0"
                    style={{
                      background:
                        'linear-gradient(135deg, var(--animal-text-color) 0%, var(--animal-text-color-secondary) 55%, var(--animal-text-color) 100%)',
                    }}
                  />
                )}
                <span className="relative z-10 inline-flex items-center gap-3 rounded-[50px] border-2 border-[var(--island-line)] bg-[var(--animal-bg-color)] px-5 py-3 text-[var(--island-ink)] shadow-[var(--animal-shadow-sm)]">
                  <span className="flex w-10 h-10 items-center justify-center rounded-full bg-[var(--island-accent-soft)] border-2 border-[var(--island-accent)]">
                    <PlayIcon size={20} />
                  </span>
                  <span className="flex flex-col items-start">
                    <span className="text-sm font-bold tracking-wide">点击播放演示片</span>
                    <span className="text-[10px] font-medium text-[var(--island-ink-soft)]">
                      点击后才装载，不浪费流量
                    </span>
                  </span>
                </span>
              </Card>
            )}

            {iframeMounted && (
              <iframe
                key={mountKey}
                ref={iframeRef}
                src={resolvedSrc}
                title={title}
                allow="autoplay; fullscreen"
                onLoad={() => {
                  iframeLoadedRef.current = true;
                }}
                onError={fail}
                className="absolute inset-0 w-full h-full border-0 bg-[var(--island-ink)]"
              />
            )}

            {/* 装载遮罩：pointer-events-none，让用户仍能点进 iframe 解锁音频 */}
            {activated && phase === 'loading' && (
              <div
                role="status"
                className="pointer-events-none absolute inset-0 z-10 flex flex-col items-center justify-center gap-2 film-loading-veil text-center text-[var(--animal-bg-color)]"
              >
                <SpinnerIcon size={20} className="animate-spin" />
                <span className="text-xs font-semibold">正在装载演示片…</span>
                <span className="text-[10px] font-medium film-fade-75">
                  片子的音频会在这时开始下载
                </span>
              </div>
            )}

            {/* 失败占位：超时或 iframe onError 都会走到这里，绝不留白屏 */}
            {phase === 'error' && (
              <div
                role="alert"
                className="absolute inset-0 flex flex-col items-center justify-center gap-2 p-4 text-center overflow-y-auto bg-[var(--island-surface-soft)] text-[var(--island-ink)]"
              >
                <AlertTriangleIcon size={24} />
                <p className="text-sm font-bold">演示片没能装载</p>
                <p className="max-w-md text-[11px] leading-relaxed font-medium text-[var(--island-ink-soft)]">
                  iframe 在 12 秒内没有加载成功，或加载出错；也可能是片子的 src 不存在（404）。
                  请检查 <code className="font-code">public/films/</code> 下的路径是否放对。
                </p>
                <code className="max-w-full truncate rounded-[12px] bg-[var(--island-surface)] px-2 py-1 text-[10px] font-code text-[var(--island-ink)] border border-[var(--island-line-light)]">
                  {src}
                </code>
                <div className="mt-1 flex flex-wrap items-center justify-center gap-2">
                  <a
                    href={resolvedSrc}
                    target="_blank"
                    rel="noreferrer noopener"
                    className="inline-flex items-center gap-1 rounded-[50px] border-2 border-[var(--island-line)] bg-[var(--island-surface)] px-3 py-1.5 text-xs font-semibold text-[var(--island-ink)] hover:border-[var(--island-accent)] transition-colors whitespace-nowrap"
                  >
                    新窗口打开
                    <ExternalLinkIcon size={13} />
                  </a>
                  <Button
                    type="default"
                    size="small"
                    onClick={handleRetry}
                    icon={<RefreshIcon size={14} />}
                  >
                    重试
                  </Button>
                </div>
              </div>
            )}
          </div>

          {/* degraded：iframe 已 load 但没收到 ready。保留画面，只撤掉幕桥能力 */}
          {phase === 'degraded' && (
            <Card
              color="app-yellow"
              style={{
                marginTop: 12,
                padding: '8px 12px',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 8,
                flexWrap: 'wrap',
              }}
            >
              <span className="flex items-start gap-2 min-w-0 text-xs leading-relaxed font-medium text-[var(--island-ink)]">
                <AlertTriangleIcon size={14} className="mt-0.5 shrink-0" />
                <span>此片未接桥：可在画面内点播放、用进度条拖；幕跳转（chips）暂不可用。</span>
              </span>
              <a
                href={resolvedSrc}
                target="_blank"
                rel="noreferrer noopener"
                className="inline-flex items-center gap-1 rounded-[50px] border-2 border-[var(--island-line)] bg-[var(--island-surface)] px-2.5 py-1 text-[11px] font-semibold text-[var(--island-ink)] hover:border-[var(--island-accent)] transition-colors whitespace-nowrap"
              >
                新窗口打开
                <ExternalLinkIcon size={12} />
              </a>
            </Card>
          )}

          {/* 幕 chips：收到 ready 前渲染但禁用；active 由片子的 state 消息同步 */}
          {chipBeats.length > 0 && phase !== 'error' && (
            <div className="mt-3">
              <div className="mb-1.5 flex flex-wrap items-center gap-1.5 text-[11px] font-semibold text-[var(--island-ink-soft)]">
                <FilmIcon size={13} />
                <span>跳到一幕</span>
                {!ready && (
                  <span className="text-[10px] opacity-80">
                    {phase === 'degraded'
                      ? '（此片未接桥，chips 暂不可用）'
                      : activated
                        ? '（等片子就绪后可点）'
                        : '（先点播放）'}
                  </span>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {chipBeats.map((beat, idx) => {
                  const isActive = activeBeatId === beat.id;
                  return (
                    <Button
                      key={beat.id}
                      type={isActive ? 'primary' : 'default'}
                      size="small"
                      disabled={!ready}
                      onClick={() => jumpToBeat(beat)}
                      title={ready ? `跳到「${beat.title}」` : '等待片子就绪'}
                    >
                      <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
                        <span className="font-code tabular-nums opacity-70">{idx + 1}</span>
                        {beat.title}
                      </span>
                    </Button>
                  );
                })}
              </div>
            </div>
          )}

          {/* 声音降级提示：引擎 afail / AudioContext 不是 running 时出现 */}
          {soundHint && phase !== 'error' && (
            <Card
              color="app-yellow"
              style={{
                marginTop: 12,
                padding: '8px 12px',
                display: 'flex',
                alignItems: 'flex-start',
                gap: 8,
              }}
            >
              <VolumeXIcon size={14} className="mt-0.5 shrink-0" />
              <span className="text-xs leading-relaxed font-medium text-[var(--island-ink)]">
                没声音？点一下画面。浏览器拦住了自动播放，在片子里真实点击一次后声音会自己接回。
              </span>
            </Card>
          )}
        </div>

        {/* 致谢放在卡片内部：片子被嵌到别处时，credit 也随之带走 */}
        {credit && (
          <div className="px-4 py-2 border-t-2 border-[var(--island-line-light)] bg-[var(--island-surface-soft)] text-[11px] leading-relaxed font-medium text-[var(--island-ink-soft)]">
            素材与致谢：{credit}
          </div>
        )}
      </Card>

      {caption && (
        <figcaption className="mt-2.5 text-center font-editorial text-xs italic font-medium text-[var(--island-ink-soft)]">
          {caption}
        </figcaption>
      )}
    </figure>
  );
};