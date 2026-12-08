import React from 'react';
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

  const {
    options,
    value,
    onChange,
    defaultValue,
    placeholder,
    disabled,
    className,
    style,
    'aria-label': ariaLabel,
  } = props;

  // 暗色下拉：原生 select + 令牌底色；color-scheme: dark 会让弹层跟随深色。
  const classes = ['island-select', className ?? ''].filter(Boolean).join(' ');

  return (
    <select
      className={classes}
      style={style}
      value={value ?? defaultValue ?? ''}
      disabled={disabled}
      aria-label={ariaLabel}
      onChange={(e) => onChange?.(e.target.value)}
    >
      {placeholder && !value ? (
        <option value="" disabled hidden>
          {placeholder}
        </option>
      ) : null}
      {options.map((option) => (
        <option key={option.key} value={option.key}>
          {option.label}
        </option>
      ))}
    </select>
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