import React from 'react';
import { ChevronDownIcon } from 'naive-icons';
import {
  Button as AnimalButton,
  Card as AnimalCard,
  Input as AnimalInput,
  Select as AnimalSelect,
  Tag as AnimalTag,
  Title as AnimalTitle,
} from 'animal-island-ui';
import type {
  ButtonProps,
  CardProps,
  InputProps,
  SelectProps,
  TagProps,
  TitleProps,
} from 'animal-island-ui';

// 亮色继续用 animal-island-ui 原组件，保持现有书卷外观逐像素不变；
// 暗色下这些组件把浅色写死在内部（Card 奶油底、Title 飘带薄荷底白字、
// Tag soft 浅底、Input/Select 白底），令牌覆盖不到，于是换成项目自己的
// 中性容器/胶囊——样式只引用 var(--animal-*) 令牌，不覆写包内类名。
type ThemeMode = 'light' | 'dark';

const ThemeModeContext = React.createContext<ThemeMode>('light');

export const IslandThemeProvider: React.FC<{
  mode: ThemeMode;
  children: React.ReactNode;
}> = ({ mode, children }) => (
  <ThemeModeContext.Provider value={mode}>{children}</ThemeModeContext.Provider>
);

function useIsDark(): boolean {
  return React.useContext(ThemeModeContext) === 'dark';
}

export const Card: React.FC<CardProps> = ({
  type,
  color,
  pattern,
  hoverable,
  className,
  style,
  children,
  ...rest
}) => {
  const dark = useIsDark();
  if (!dark) {
    return (
      <AnimalCard
        type={type}
        color={color}
        pattern={pattern}
        hoverable={hoverable}
        className={className}
        style={style}
        {...rest}
      >
        {children}
      </AnimalCard>
    );
  }

  const classes = [
    'island-card',
    type === 'dashed' ? 'island-card-dashed' : '',
    color === 'app-teal' ? 'island-card-tint-accent' : '',
    color === 'app-yellow' ? 'island-card-tint-warning' : '',
    hoverable ? 'island-card-hoverable' : '',
    className ?? '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <div className={classes} style={style} {...rest}>
      {children}
    </div>
  );
};

export const Title: React.FC<TitleProps> = ({
  size = 'middle',
  color,
  variant = 'ribbon',
  className,
  style,
  children,
}) => {
  const dark = useIsDark();
  if (!dark) {
    return (
      <AnimalTitle
        size={size}
        color={color}
        variant={variant}
        className={className}
        style={style}
      >
        {children}
      </AnimalTitle>
    );
  }

  // 暗色下飘带/折角都收成令牌胶囊：墨绿底 + 暖沙字，不再用白字压薄荷。
  const classes = [
    'island-title',
    `island-title-${size}`,
    variant === 'tab' ? 'island-title-tab' : '',
    className ?? '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <span className={classes} style={style}>
      {children}
    </span>
  );
};

export const Tag: React.FC<TagProps> = ({
  size = 'small',
  variant = 'solid',
  color,
  className,
  style,
  children,
  onClick,
}) => {
  const dark = useIsDark();
  if (!dark) {
    return (
      <AnimalTag
        size={size}
        variant={variant}
        color={color}
        className={className}
        style={style}
        onClick={onClick}
      >
        {children}
      </AnimalTag>
    );
  }

  const classes = [
    'island-chip',
    size !== 'small' ? `island-chip-${size}` : '',
    variant === 'solid' ? 'island-chip-solid' : '',
    className ?? '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <span className={classes} style={style} onClick={onClick}>
      {children}
    </span>
  );
};

export const Button: React.FC<ButtonProps> = (props) => {
  const dark = useIsDark();
  if (!dark || props.type !== 'primary') return <AnimalButton {...props} />;

  const {
    type,
    size = 'middle',
    danger,
    ghost,
    block,
    loading,
    disabled,
    icon,
    htmlType,
    className,
    style,
    children,
    ...rest
  } = props;

  // 暗色 primary：包里的奶油底棕字换成本项目的墨绿底暖沙字胶囊。
  const classes = [
    'island-btn-primary',
    size !== 'middle' ? `island-btn-primary-${size}` : '',
    block ? 'island-btn-primary-block' : '',
    className ?? '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <button
      type={htmlType ?? 'button'}
      className={classes}
      style={style}
      disabled={disabled || loading}
      {...rest}
    >
      {icon}
      {children}
    </button>
  );
};

export const Input: React.FC<InputProps> = (props) => {
  const dark = useIsDark();
  if (!dark) return <AnimalInput {...props} />;

  const {
    size = 'middle',
    prefix,
    suffix,
    allowClear,
    status,
    shadow,
    onClear,
    clearAriaLabel,
    className,
    style,
    value,
    ...rest
  } = props;

  // 暗色输入框：令牌底色 + 暖沙文字，清空按钮也走令牌。
  const classes = [
    'island-field',
    size !== 'middle' ? `island-field-${size}` : '',
    className ?? '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <span className={classes} style={style}>
      {prefix}
      <input className="island-field-input" value={value} {...rest} />
      {allowClear && value ? (
        <button
          type="button"
          className="island-field-clear"
          aria-label={clearAriaLabel ?? '清除'}
          onClick={() => onClear?.()}
        >
          ×
        </button>
      ) : null}
      {suffix}
    </span>
  );
};

export const Select: React.FC<SelectProps> = (props) => {
  const dark = useIsDark();
  if (!dark) return <AnimalSelect {...props} />;
  return <IslandSelect {...props} />;
};

// 暗色下拉：不再用原生 <select>。原生弹层归操作系统画，island 令牌进不去，
// 箭头与选中态也无法定制；改成 button + panel 的自定义 listbox，样式只引用
// var(--animal-*) 令牌（同文件开头的主题约定），键盘导航与 aria 语义齐全。
const IslandSelect: React.FC<SelectProps> = ({
  options,
  value,
  defaultValue,
  onChange,
  placeholder,
  disabled,
  className,
  style,
  'aria-label': ariaLabel,
}) => {
  const listId = React.useId();
  const rootRef = React.useRef<HTMLDivElement>(null);
  const panelRef = React.useRef<HTMLUListElement>(null);
  const [open, setOpen] = React.useState(false);
  const [inner, setInner] = React.useState(defaultValue ?? '');
  const [active, setActive] = React.useState(0);
  const current = value ?? inner;
  const selected = options.find((o) => o.key === current);

  // 点外面收起来。capture 阶段先于选项的 mousedown，命中面板内则忽略。
  React.useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener('pointerdown', onDown, true);
    return () => window.removeEventListener('pointerdown', onDown, true);
  }, [open]);

  // 键盘移动选中态时让面板跟着滚。
  React.useEffect(() => {
    if (!open) return;
    const node = panelRef.current?.children[active] as HTMLElement | undefined;
    node?.scrollIntoView({ block: 'nearest' });
  }, [open, active]);

  const openList = () => {
    if (disabled || options.length === 0) return;
    setActive(Math.max(options.findIndex((o) => o.key === current), 0));
    setOpen(true);
  };

  const pick = (key?: string) => {
    if (key === undefined) return;
    if (value === undefined) setInner(key); // 非受控兜底，语义与原生一致
    onChange?.(key);
    setOpen(false);
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (!open) {
      if (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        openList();
      }
      return;
    }
    const last = options.length - 1;
    if (e.key === 'Escape') setOpen(false);
    else if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActive((i) => Math.min(i + 1, last));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive((i) => Math.max(i - 1, 0));
    } else if (e.key === 'Home') {
      e.preventDefault();
      setActive(0);
    } else if (e.key === 'End') {
      e.preventDefault();
      setActive(last);
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      pick(options[active]?.key);
    }
  };

  return (
    <div
      className={['island-select-wrap', className ?? ''].filter(Boolean).join(' ')}
      ref={rootRef}
      style={style}
    >
      <button
        type="button"
        className="island-select"
        disabled={disabled}
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        aria-activedescendant={
          open && options[active] ? `${listId}-${active}` : undefined
        }
        onClick={() => (open ? setOpen(false) : openList())}
        onKeyDown={onKeyDown}
      >
        <span className={selected ? 'island-select-value' : 'island-select-ph'}>
          {selected ? selected.label : placeholder}
        </span>
        <ChevronDownIcon size={14} color="currentColor" className="island-select-arrow" />
      </button>
      {open && (
        <ul
          ref={panelRef}
          id={listId}
          role="listbox"
          aria-label={ariaLabel}
          className="island-select-list"
        >
          {options.map((o, i) => (
            <li
              key={o.key}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={o.key === current}
              className={[
                'island-select-option',
                i === active ? 'island-select-option-active' : '',
                o.key === current ? 'island-select-option-current' : '',
              ]
                .filter(Boolean)
                .join(' ')}
              onMouseEnter={() => setActive(i)}
              // 焦点留在触发按钮上，Escape/再次回车还能继续操作面板
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => pick(o.key)}
            >
              {o.label}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};

export { NoData } from 'animal-island-ui';
export type {
  ButtonProps,
  CardProps,
  CardColor,
  CardType,
  InputProps,
  SelectProps,
  SelectOption,
  TagProps,
  TitleProps,
} from 'animal-island-ui';