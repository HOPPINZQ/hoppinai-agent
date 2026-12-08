import React, { useState } from 'react';
import { Button, Card, Tag } from './island';
import {
  CheckIcon,
  ChevronRightIcon,
  CopyIcon,
  FileCodeIcon,
  FolderOpenIcon,
  PlayIcon,
} from 'naive-icons';
import { CallFlowStep, CodeAnnotation } from '../types/bookSchema';

interface CodeWalkthroughProps {
  title: string;
  filePath: string;
  language: string;
  startLine: number;
  summary: string;
  code: string;
  annotations: CodeAnnotation[];
  onInspectFile?: (filePath: string) => void;
}

export const CodeWalkthroughBlock: React.FC<CodeWalkthroughProps> = ({
  title,
  filePath,
  language,
  startLine,
  summary,
  code,
  annotations,
  onInspectFile,
}) => {
  const [activeAnnId, setActiveAnnId] = useState<string | null>(annotations[0]?.id ?? null);
  const [copied, setCopied] = useState(false);

  const lines = code.split('\n');
  const activeAnnotation = annotations.find((a) => a.id === activeAnnId) ?? null;

  const handleCopy = () => {
    navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <Card style={{ margin: '24px 0', padding: 0, overflow: 'hidden' }}>
      {/* Header Bar */}
      <div className="px-4 py-3 border-b-2 border-[var(--island-line-light)] bg-[var(--island-surface-soft)] flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <FileCodeIcon size={16} />
            <span className="text-sm font-bold text-[var(--island-ink)] truncate">
              {title}
            </span>
          </div>
          <div className="text-[11px] font-code font-medium text-[var(--island-ink-soft)] truncate mt-0.5">
            {filePath} · {language}
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {onInspectFile && (
            <Button
              type="text"
              size="small"
              onClick={() => onInspectFile(filePath)}
              icon={<FolderOpenIcon size={15} />}
            >
              文件树
            </Button>
          )}
          <Button
            type={copied ? 'primary' : 'default'}
            size="small"
            onClick={handleCopy}
            icon={copied ? <CheckIcon size={14} /> : <CopyIcon size={14} />}
          >
            {copied ? '已复制' : '复制代码'}
          </Button>
        </div>
      </div>

      {/* Summary line */}
      <div className="px-4 py-2.5 text-xs leading-relaxed font-medium text-[var(--island-ink)] border-b-2 border-[var(--island-line-light)] bg-[var(--island-surface)]">
        {summary}
      </div>

      {/* Split Code + Annotation Rail */}
      <div className="grid grid-cols-1 lg:grid-cols-12">
        {/* Code Column */}
        <div className="lg:col-span-7 overflow-x-auto bg-[var(--island-surface)] p-3 font-code text-[12.5px] leading-6">
          {lines.map((lineText, idx) => {
            const lineNum = startLine + idx;
            const matchingAnn = annotations.find(
              (a) => lineNum >= a.lineStart && lineNum <= a.lineEnd
            );
            const isActiveLine =
              activeAnnotation &&
              lineNum >= activeAnnotation.lineStart &&
              lineNum <= activeAnnotation.lineEnd;

            return (
              <div
                key={lineNum}
                onClick={() => matchingAnn && setActiveAnnId(matchingAnn.id)}
                className={`flex items-start px-2 rounded-[12px] transition-colors ${
                  matchingAnn ? 'cursor-pointer' : ''
                } ${
                  isActiveLine
                    ? 'bg-[var(--island-accent-soft)]'
                    : matchingAnn
                      ? 'hover:bg-[var(--island-surface-soft)]'
                      : ''
                }`}
              >
                <span className="w-9 shrink-0 select-none text-right pr-3 text-[11px] tabular-nums text-[var(--island-ink-soft)]">
                  {lineNum}
                </span>
                <span className="w-5 shrink-0 select-none text-center text-[11px] font-bold text-[var(--island-ink)]">
                  {matchingAnn && lineNum === matchingAnn.lineStart ? matchingAnn.marker : ''}
                </span>
                <pre className="flex-1 whitespace-pre font-medium text-[var(--island-ink)]">
                  {lineText || ' '}
                </pre>
              </div>
            );
          })}
        </div>

        {/* Annotation Cards Rail */}
        <div className="lg:col-span-5 border-t-2 lg:border-t-0 lg:border-l-2 border-[var(--island-line-light)] p-3.5 space-y-2.5 bg-[var(--island-surface-soft)]">
          <div className="text-[11px] font-bold text-[var(--island-ink-soft)] px-1">
            源码关键批注（点击切换高亮行）
          </div>
          {annotations.map((ann) => {
            const isActive = ann.id === activeAnnId;
            return (
              <Card
                key={ann.id}
                type={isActive ? 'default' : 'dashed'}
                color={isActive ? 'app-teal' : 'default'}
                hoverable
                role="button"
                tabIndex={0}
                onClick={() => setActiveAnnId(ann.id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    setActiveAnnId(ann.id);
                  }
                }}
                style={{ padding: 12, textAlign: 'left' }}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <Tag size="small" variant="solid" color="app-teal">
                      <span className="font-code text-[10px]">{ann.marker}</span>
                    </Tag>
                    <span className="text-xs font-bold text-[var(--island-ink)] truncate">
                      {ann.title}
                    </span>
                  </div>
                  <span className="text-[10px] font-code tabular-nums font-medium text-[var(--island-ink-soft)] shrink-0">
                    L{ann.lineStart}
                    {ann.lineEnd > ann.lineStart ? `-${ann.lineEnd}` : ''}
                  </span>
                </div>
                {ann.symbolName && (
                  <div className="text-[11px] font-code font-semibold text-[var(--island-ink)] mt-1">
                    {ann.symbolName}
                  </div>
                )}
                <p className="text-xs leading-relaxed font-medium text-[var(--island-ink)] mt-1.5">
                  {ann.explanation}
                </p>
              </Card>
            );
          })}
        </div>
      </div>
    </Card>
  );
};

interface CallFlowStepperProps {
  title: string;
  trigger: string;
  steps: CallFlowStep[];
  onInspectFile?: (filePath: string) => void;
}

export const CallFlowStepper: React.FC<CallFlowStepperProps> = ({
  title,
  trigger,
  steps,
  onInspectFile,
}) => {
  const [activeStep, setActiveStep] = useState<number>(steps[0]?.stepNumber ?? 1);
  const current = steps.find((s) => s.stepNumber === activeStep) ?? steps[0];

  return (
    <Card style={{ margin: '24px 0', padding: 0, overflow: 'hidden' }}>
      <div className="px-4 py-3 border-b-2 border-[var(--island-line-light)] bg-[var(--island-surface-soft)] flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <PlayIcon size={16} />
            <h4 className="text-sm font-bold text-[var(--island-ink)]">{title}</h4>
          </div>
          <p className="text-xs font-medium text-[var(--island-ink-soft)] mt-0.5">
            触发场景：{trigger}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {steps.map((s) => (
            <Button
              key={s.stepNumber}
              type={s.stepNumber === activeStep ? 'primary' : 'default'}
              size="small"
              onClick={() => setActiveStep(s.stepNumber)}
            >
              <span className="tabular-nums whitespace-nowrap">第 {s.stepNumber} 步</span>
            </Button>
          ))}
        </div>
      </div>

      {/* Horizontal Step Rail */}
      <div className="px-4 pt-4 pb-2 flex flex-wrap items-center gap-2">
        {steps.map((s, idx) => {
          const isCurrent = s.stepNumber === activeStep;
          return (
            <React.Fragment key={s.stepNumber}>
              <Button
                type={isCurrent ? 'primary' : 'default'}
                size="small"
                onClick={() => setActiveStep(s.stepNumber)}
              >
                <span className="inline-flex items-center gap-1.5">
                  <span className="font-code tabular-nums font-semibold">0{s.stepNumber}</span>
                  <span className="truncate max-w-[180px]">{s.title}</span>
                </span>
              </Button>
              {idx < steps.length - 1 && <ChevronRightIcon size={14} />}
            </React.Fragment>
          );
        })}
      </div>

      {/* Active Step Detail */}
      {current && (
        <div className="p-4">
          <Card style={{ padding: 16 }}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-sm font-bold text-[var(--island-ink)]">
                0{current.stepNumber}. {current.title}
              </div>
              {onInspectFile && (
                <Button
                  type="text"
                  size="small"
                  className="underline decoration-[var(--island-line)] underline-offset-2"
                  onClick={() => onInspectFile(current.filePath)}
                  style={{ padding: 0, height: 'auto', justifyContent: 'flex-start' }}
                >
                  <span className="font-code text-xs">{current.filePath}</span>
                </Button>
              )}
            </div>

            <p className="text-xs leading-relaxed font-medium text-[var(--island-ink)] mt-2">
              {current.description}
            </p>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-3 text-xs">
              <div className="rounded-[var(--island-radius-sm)] bg-[var(--island-surface-soft)] p-2.5 border-2 border-[var(--island-line-light)]">
                <div className="text-[10px] font-bold text-[var(--island-ink-soft)]">执行函数</div>
                <div className="font-code text-[11px] font-medium text-[var(--island-ink)] mt-0.5 break-all">
                  {current.functionName}
                </div>
              </div>
              <div className="rounded-[var(--island-radius-sm)] bg-[var(--island-surface-soft)] p-2.5 border-2 border-[var(--island-line-light)]">
                <div className="text-[10px] font-bold text-[var(--island-ink-soft)]">输入状态</div>
                <div className="font-code text-[11px] font-medium text-[var(--animal-warning-color-active)] mt-0.5 break-all">
                  {current.inputSummary}
                </div>
              </div>
              <div className="rounded-[var(--island-radius-sm)] bg-[var(--island-surface-soft)] p-2.5 border-2 border-[var(--island-line-light)]">
                <div className="text-[10px] font-bold text-[var(--island-ink-soft)]">输出流转</div>
                <div className="font-code text-[11px] font-medium text-[var(--island-ink)] mt-0.5 break-all">
                  {current.outputSummary}
                </div>
              </div>
            </div>
          </Card>
        </div>
      )}
    </Card>
  );
};