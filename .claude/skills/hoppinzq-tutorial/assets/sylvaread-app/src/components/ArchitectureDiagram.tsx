import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Button, Card, Tag } from './island';
import {
  ArrowRightIcon,
  CpuIcon,
  DatabaseIcon,
  FileCodeIcon,
  FolderOpenIcon,
  GitBranchIcon,
  GripVerticalIcon,
  HardDriveIcon,
  LayersIcon,
  LockIcon,
  MonitorIcon,
  RefreshIcon,
  RouteIcon,
  ServerIcon,
  ShieldCheckIcon,
} from 'naive-icons';
import { DiagramConnection, DiagramLayer, DiagramNode, DiagramNodeIcon } from '../types/bookSchema';

interface ArchitectureDiagramProps {
  title: string;
  subtitle: string;
  caption: string;
  layers: DiagramLayer[];
  connections: DiagramConnection[];
  onNavigateArticle?: (articleId: string) => void;
  onInspectFile?: (filePath: string) => void;
}

interface ComputedEdge {
  key: string;
  from: string;
  to: string;
  label: string;
  style: 'solid' | 'dashed';
  path: string;
  labelX: number;
  labelY: number;
}

interface NodeOffset {
  x: number;
  y: number;
}

function renderNodeIcon(icon: DiagramNodeIcon) {
  switch (icon) {
    case 'client':
      return <MonitorIcon size={18} />;
    case 'gateway':
      return <GitBranchIcon size={18} />;
    case 'auth':
      return <ShieldCheckIcon size={18} />;
    case 'server':
      return <ServerIcon size={18} />;
    case 'queue':
      return <RouteIcon size={18} />;
    case 'lock':
      return <LockIcon size={18} />;
    case 'database':
      return <DatabaseIcon size={18} />;
    case 'cache':
      return <LayersIcon size={18} />;
    case 'ai':
      return <CpuIcon size={18} />;
    case 'module':
    default:
      return <HardDriveIcon size={18} />;
  }
}

export const ArchitectureDiagram: React.FC<ArchitectureDiagramProps> = ({
  title,
  subtitle,
  caption,
  layers,
  connections,
  onNavigateArticle,
  onInspectFile,
}) => {
  const allNodes = layers.flatMap((layer) => layer.nodes);
  const [selectedNodeId, setSelectedNodeId] = useState<string>(allNodes[0]?.id ?? '');
  const [nodeOffsets, setNodeOffsets] = useState<Record<string, NodeOffset>>(() => {
    const initial: Record<string, NodeOffset> = {};
    allNodes.forEach((n) => {
      if (n.offset) initial[n.id] = n.offset;
    });
    return initial;
  });
  const [draggingId, setDraggingId] = useState<string | null>(null);

  const containerRef = useRef<HTMLDivElement>(null);
  const nodeRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const dragSessionRef = useRef<{
    nodeId: string;
    startClientX: number;
    startClientY: number;
    originOffsetX: number;
    originOffsetY: number;
    moved: boolean;
  } | null>(null);

  const [edges, setEdges] = useState<ComputedEdge[]>([]);
  const [svgSize, setSvgSize] = useState<{ w: number; h: number }>({ w: 0, h: 0 });

  const selectedNode: DiagramNode | undefined =
    allNodes.find((n) => n.id === selectedNodeId) ?? allNodes[0];

  const hasCustomOffsets = Object.values(nodeOffsets).some(
    (off: NodeOffset) => Math.abs(off.x) > 1 || Math.abs(off.y) > 1
  );

  const connectedNodeIds = new Set<string>();
  if (selectedNode) {
    connectedNodeIds.add(selectedNode.id);
    connections.forEach((conn) => {
      if (conn.from === selectedNode.id) connectedNodeIds.add(conn.to);
      if (conn.to === selectedNode.id) connectedNodeIds.add(conn.from);
    });
  }

  const computePaths = useCallback(() => {
    const container = containerRef.current;
    if (!container) return;
    const cRect = container.getBoundingClientRect();
    setSvgSize({ w: cRect.width, h: cRect.height });

    const nextEdges: ComputedEdge[] = [];
    connections.forEach((conn, idx) => {
      const fromEl = nodeRefs.current[conn.from];
      const toEl = nodeRefs.current[conn.to];
      if (!fromEl || !toEl) return;

      const fRect = fromEl.getBoundingClientRect();
      const tRect = toEl.getBoundingClientRect();

      const fCx = fRect.left - cRect.left + fRect.width / 2;
      const fCy = fRect.top - cRect.top + fRect.height / 2;
      const tCx = tRect.left - cRect.left + tRect.width / 2;
      const tCy = tRect.top - cRect.top + tRect.height / 2;

      const dx = tCx - fCx;
      const dy = tCy - fCy;
      const horizontalDominant = Math.abs(dy) < 36 || Math.abs(dx) > Math.abs(dy) * 1.9;

      if (horizontalDominant) {
        const leftToRight = fCx <= tCx;
        const x1 = leftToRight ? fRect.right - cRect.left : fRect.left - cRect.left;
        const x2 = leftToRight ? tRect.left - cRect.left : tRect.right - cRect.left;
        const y1 = fCy;
        const y2 = tCy;
        const midX = (x1 + x2) / 2;
        const path = `M ${x1} ${y1} C ${midX} ${y1}, ${midX} ${y2}, ${x2} ${y2}`;
        nextEdges.push({
          key: `${conn.from}-${conn.to}-${idx}`,
          from: conn.from,
          to: conn.to,
          label: conn.label,
          style: conn.style ?? 'solid',
          path,
          labelX: midX,
          labelY: (y1 + y2) / 2 - 10,
        });
      } else {
        const topToBottom = fCy <= tCy;
        const x1 = fCx;
        const x2 = tCx;
        const y1 = topToBottom ? fRect.bottom - cRect.top : fRect.top - cRect.top;
        const y2 = topToBottom ? tRect.top - cRect.top : tRect.bottom - cRect.top;
        const midY = (y1 + y2) / 2;
        const path = `M ${x1} ${y1} C ${x1} ${midY}, ${x2} ${midY}, ${x2} ${y2}`;
        nextEdges.push({
          key: `${conn.from}-${conn.to}-${idx}`,
          from: conn.from,
          to: conn.to,
          label: conn.label,
          style: conn.style ?? 'solid',
          path,
          labelX: (x1 + x2) / 2,
          labelY: midY,
        });
      }
    });

    setEdges(nextEdges);
  }, [connections]);

  useLayoutEffect(() => {
    computePaths();
  }, [layers, connections, nodeOffsets, computePaths]);

  useEffect(() => {
    const observer = new ResizeObserver(() => computePaths());
    if (containerRef.current) observer.observe(containerRef.current);
    window.addEventListener('resize', computePaths);
    return () => {
      observer.disconnect();
      window.removeEventListener('resize', computePaths);
    };
  }, [computePaths]);

  // Pointer drag lifecycle on window
  useEffect(() => {
    const onPointerMove = (e: PointerEvent) => {
      const session = dragSessionRef.current;
      if (!session) return;
      const dx = e.clientX - session.startClientX;
      const dy = e.clientY - session.startClientY;
      if (!session.moved && Math.hypot(dx, dy) > 4) {
        session.moved = true;
        setDraggingId(session.nodeId);
        setSelectedNodeId(session.nodeId);
      }
      if (session.moved) {
        setNodeOffsets((prev) => ({
          ...prev,
          [session.nodeId]: {
            x: Math.round(session.originOffsetX + dx),
            y: Math.round(session.originOffsetY + dy),
          },
        }));
      }
    };

    const onPointerUp = () => {
      const session = dragSessionRef.current;
      if (!session) return;
      if (!session.moved) {
        setSelectedNodeId(session.nodeId);
      }
      dragSessionRef.current = null;
      setDraggingId(null);
    };

    window.addEventListener('pointermove', onPointerMove);
    window.addEventListener('pointerup', onPointerUp);
    window.addEventListener('pointercancel', onPointerUp);
    return () => {
      window.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('pointerup', onPointerUp);
      window.removeEventListener('pointercancel', onPointerUp);
    };
  }, []);

  const handleNodePointerDown = (e: React.PointerEvent<HTMLButtonElement>, nodeId: string) => {
    if (e.button !== 0) return;
    e.preventDefault();
    const current = nodeOffsets[nodeId] ?? { x: 0, y: 0 };
    dragSessionRef.current = {
      nodeId,
      startClientX: e.clientX,
      startClientY: e.clientY,
      originOffsetX: current.x,
      originOffsetY: current.y,
      moved: false,
    };
  };

  const handleResetLayout = () => {
    setNodeOffsets({});
  };

  return (
    <figure className="my-7">
      <Card style={{ padding: 0, overflow: 'hidden' }}>
        <div className="island-grid">
          {/* Blueprint Diagram Header */}
          <div className="px-5 py-3.5 border-b-2 border-[var(--island-line-light)] bg-[var(--island-surface-soft)] flex flex-wrap items-center justify-between gap-3">
            <div>
              <h4 className="text-sm font-bold text-[var(--island-ink)] tracking-tight">
                {title}
              </h4>
              <p className="text-xs font-medium text-[var(--island-ink-soft)] mt-0.5">
                {subtitle}（支持鼠标直接拖拉拽任意节点调整拓扑位置）
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3 text-[11px] font-semibold text-[var(--island-ink)]">
              <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
                <span className="w-5 h-0.5 bg-[var(--island-accent)] inline-block" />
                同步调用
              </span>
              <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
                <span className="w-5 border-t-2 border-dashed border-[var(--animal-warning-color-active)] inline-block" />
                异步 / 旁路
              </span>
              {hasCustomOffsets && (
                <Button
                  type="default"
                  size="small"
                  onClick={handleResetLayout}
                  icon={<RefreshIcon size={14} />}
                >
                  重置布局
                </Button>
              )}
            </div>
          </div>

          {/* Layered Blueprint Canvas */}
          <div
            ref={containerRef}
            className="relative p-5 sm:p-6 space-y-8 overflow-visible select-none"
          >
            {/* SVG Directional Connector Overlay */}
            {svgSize.w > 0 && (
              <svg
                width={svgSize.w}
                height={svgSize.h}
                className="absolute inset-0 pointer-events-none z-0"
                aria-hidden="true"
              >
                <defs>
                  <marker
                    id="bp-arrow-active"
                    markerWidth="7"
                    markerHeight="7"
                    refX="6"
                    refY="3.5"
                    orient="auto"
                  >
                    <polygon points="0 0, 7 3.5, 0 7" fill="var(--animal-primary-color)" />
                  </marker>
                  <marker
                    id="bp-arrow-muted"
                    markerWidth="7"
                    markerHeight="7"
                    refX="6"
                    refY="3.5"
                    orient="auto"
                  >
                    <polygon
                      points="0 0, 7 3.5, 0 7"
                      fill="var(--animal-border-color-hover)"
                    />
                  </marker>
                </defs>
                {edges.map((edge) => {
                  const isHighlighted =
                    selectedNode &&
                    (edge.from === selectedNode.id || edge.to === selectedNode.id);
                  return (
                    <g key={edge.key}>
                      <path
                        d={edge.path}
                        fill="none"
                        stroke={
                          isHighlighted
                            ? edge.style === 'dashed'
                              ? 'var(--animal-warning-color-active)'
                              : 'var(--animal-primary-color)'
                            : 'var(--animal-border-color-hover)'
                        }
                        strokeWidth={isHighlighted ? 2 : 1.35}
                        strokeDasharray={edge.style === 'dashed' ? '5 4' : undefined}
                        strokeOpacity={isHighlighted ? 0.95 : 0.7}
                        markerEnd={isHighlighted ? 'url(#bp-arrow-active)' : 'url(#bp-arrow-muted)'}
                      />
                      {isHighlighted && edge.label && (
                        <g transform={`translate(${edge.labelX}, ${edge.labelY})`}>
                          <rect
                            x={-48}
                            y={-10}
                            width={96}
                            height={18}
                            rx={9}
                            fill="var(--animal-bg-color)"
                            fillOpacity={0.96}
                            stroke="var(--animal-border-color-hover)"
                            strokeWidth={1}
                          />
                          <text
                            textAnchor="middle"
                            dominantBaseline="central"
                            y={-1}
                            fontSize="10"
                            fontWeight="600"
                            fill="var(--animal-text-color)"
                          >
                            {edge.label}
                          </text>
                        </g>
                      )}
                    </g>
                  );
                })}
              </svg>
            )}

            {/* Layer Rows */}
            {layers.map((layer, layerIdx) => (
              <div key={layer.id} className="relative z-10">
                <div className="flex items-baseline justify-between gap-2 mb-3">
                  <span className="text-xs font-bold text-[var(--island-ink)] tracking-wide">
                    0{layerIdx + 1}. {layer.label}
                  </span>
                  <span className="text-[11px] font-medium text-[var(--island-ink-soft)] hidden sm:inline">
                    {layer.role}
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                  {layer.nodes.map((node) => {
                    const isSelected = selectedNode?.id === node.id;
                    const isRelated = connectedNodeIds.has(node.id);
                    const isDragging = draggingId === node.id;
                    const offset = nodeOffsets[node.id] ?? { x: 0, y: 0 };

                    return (
                      <div
                        key={node.id}
                        ref={(el) => {
                          nodeRefs.current[node.id] = el;
                        }}
                        style={{
                          transform: `translate3d(${offset.x}px, ${offset.y}px, 0)`,
                          touchAction: 'none',
                        }}
                        className={`min-w-0 ${
                          isDragging ? 'z-30 relative' : isSelected ? 'z-20 relative' : 'z-10 relative'
                        }`}
                      >
                        <Button
                          type={isSelected || isDragging ? 'primary' : 'default'}
                          block
                          onPointerDown={(e) => handleNodePointerDown(e, node.id)}
                          style={{
                            height: 'auto',
                            minHeight: 72,
                            padding: 14,
                            justifyContent: 'flex-start',
                            textAlign: 'left',
                            opacity: !isSelected && !isRelated ? 0.82 : 1,
                            cursor: isDragging ? 'grabbing' : 'grab',
                          }}
                        >
                          <div className="flex items-start gap-2.5 w-full min-w-0">
                            <div className="w-8 h-8 rounded-[12px] bg-[var(--island-surface-soft)] border-2 border-[var(--island-line-light)] flex items-center justify-center shrink-0">
                              {renderNodeIcon(node.icon)}
                            </div>
                            <div className="min-w-0 flex-1">
                              <div className="flex items-center justify-between gap-1">
                                <div className="text-[13px] font-bold text-[var(--island-ink)] truncate">
                                  {node.title}
                                </div>
                                <GripVerticalIcon size={14} className="shrink-0 opacity-60" />
                              </div>
                              <div className="text-[11px] font-medium text-[var(--island-ink-soft)] truncate mt-0.5">
                                {node.subtitle}
                              </div>
                              <div className="text-[10px] font-code font-semibold text-[var(--island-ink)] mt-1.5 truncate">
                                {node.techTag}
                              </div>
                            </div>
                          </div>
                        </Button>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>

          {/* Selected Node Blueprint Inspector */}
          {selectedNode && (
            <div className="px-5 py-4 border-t-2 border-[var(--island-line-light)] bg-[var(--island-surface)] relative z-20">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="space-y-1.5 max-w-2xl">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="font-bold text-[var(--island-ink)]">
                      节点解析 · {selectedNode.title}
                    </span>
                    {selectedNode.filePath && (
                      <span className="font-code text-[11px] font-semibold text-[var(--island-ink-soft)]">
                        {selectedNode.filePath}
                      </span>
                    )}
                  </div>
                  <p className="text-xs leading-relaxed font-medium text-[var(--island-ink)]">
                    {selectedNode.responsibility}
                  </p>
                  {selectedNode.keySymbols && selectedNode.keySymbols.length > 0 && (
                    <div className="text-[11px] font-medium text-[var(--island-ink-soft)] pt-0.5 flex flex-wrap items-center gap-1.5">
                      <span>关键符号：</span>
                      {selectedNode.keySymbols.map((sym) => (
                        <Tag key={sym} size="small" variant="soft" color="app-teal">
                          <span className="font-code">{sym}</span>
                        </Tag>
                      ))}
                    </div>
                  )}
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {selectedNode.filePath && onInspectFile && (
                    <Button
                      type="default"
                      size="small"
                      onClick={() => onInspectFile(selectedNode.filePath!)}
                      icon={<FolderOpenIcon size={15} />}
                    >
                      定位源码
                    </Button>
                  )}
                  {selectedNode.targetArticleId && onNavigateArticle && (
                    <Button
                      type="primary"
                      size="small"
                      onClick={() => onNavigateArticle(selectedNode.targetArticleId!)}
                      icon={<FileCodeIcon size={15} />}
                    >
                      <span className="inline-flex items-center gap-1">
                        精读章节
                        <ArrowRightIcon size={12} />
                      </span>
                    </Button>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      </Card>

      <figcaption className="mt-2.5 text-center font-editorial text-xs italic font-medium text-[var(--island-ink-soft)]">
        {caption}
      </figcaption>
    </figure>
  );
};