import React from 'react';

/*
 * 动物岛风装饰插画。
 *
 * 配色硬规则：除 currentColor 小图标外，所有色值一律取自 animal-island-ui
 * 在 :root 声明的 --animal-* 令牌，不写死色号；形状只保留圆丘、叶片、云朵、
 * 圆点等扁平几何，和书页的薄荷/暖沙基调保持一致。
 */

export const BotanicalLeafMark: React.FC<{ className?: string }> = ({ className = 'w-5 h-5' }) => (
  <svg
    viewBox="0 0 24 24"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    className={className}
    aria-hidden="true"
  >
    <circle cx="12" cy="12" r="9.2" fill="currentColor" fillOpacity="0.12" />
    <path d="M12 19V10.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    <path
      d="M12 12.4C11.6 8.6 14 5.8 18.4 5.6C18.6 10 16.2 12.2 12 12.4Z"
      fill="currentColor"
      fillOpacity="0.85"
    />
    <path
      d="M11.7 14.6C9.2 13.9 6.8 11.9 6.4 8.2C10.2 8.3 12.1 10.9 11.7 14.6Z"
      fill="currentColor"
      fillOpacity="0.55"
    />
    <circle cx="18.7" cy="17.6" r="1.5" fill="currentColor" fillOpacity="0.6" />
    <circle cx="6" cy="17.2" r="1.1" fill="currentColor" fillOpacity="0.4" />
  </svg>
);

export const OpenBookEmblem: React.FC<{ className?: string }> = ({ className = 'w-5 h-5' }) => (
  <svg
    viewBox="0 0 24 24"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    className={className}
    aria-hidden="true"
  >
    <path
      d="M3 7.6C3 6.7 3.8 6 4.7 6.1C7.3 6.3 9.9 7.1 12 8.7C14.1 7.1 16.7 6.3 19.3 6.1C20.2 6 21 6.7 21 7.6V16.9C21 17.8 20.2 18.5 19.3 18.4C16.8 18.2 14.4 18.9 12 20.4C9.6 18.9 7.2 18.2 4.7 18.4C3.8 18.5 3 17.8 3 16.9V7.6Z"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinejoin="round"
    />
    <path d="M12 8.7V20.4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
    <path d="M6.2 10.2H9.2M6.2 13H9.2" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeOpacity="0.65" />
    <path d="M14.8 10.2H17.8M14.8 13H17.8" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeOpacity="0.65" />
    <circle cx="16.6" cy="15.8" r="1.2" fill="currentColor" fillOpacity="0.7" />
  </svg>
);

export const BotanicalCanopyBanner: React.FC<{ className?: string }> = ({ className = '' }) => (
  <svg
    viewBox="0 0 920 180"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    preserveAspectRatio="xMidYMid slice"
    className={`w-full h-full pointer-events-none select-none ${className}`}
    aria-hidden="true"
  >
    {/* 暖沙天空底色 */}
    <rect width="920" height="180" fill="var(--animal-bg-color)" />

    {/* 薄荷圆日与云朵 */}
    <circle cx="742" cy="52" r="40" fill="var(--animal-warning-color)" fillOpacity="0.32" />
    <circle cx="742" cy="52" r="25" fill="var(--animal-warning-color)" fillOpacity="0.34" />
    <g fill="var(--animal-bg-color-secondary)">
      <rect x="606" y="42" width="86" height="26" rx="13" />
      <circle cx="628" cy="42" r="16" />
      <circle cx="660" cy="36" r="20" />
      <rect x="786" y="76" width="70" height="22" rx="11" />
      <circle cx="806" cy="76" r="14" />
      <circle cx="832" cy="71" r="17" />
    </g>

    {/* 远处圆丘 */}
    <path
      d="M250 180C250 122 322 92 398 94C474 96 528 128 556 180Z"
      fill="var(--animal-primary-color)"
      fillOpacity="0.14"
    />
    <path
      d="M430 180C430 136 500 110 580 112C660 114 718 146 738 180Z"
      fill="var(--animal-success-color)"
      fillOpacity="0.15"
    />

    {/* 近处圆丘岛 */}
    <path
      d="M620 180C620 138 690 112 772 114C854 116 906 148 920 180Z"
      fill="var(--animal-primary-color)"
      fillOpacity="0.26"
    />

    {/* 圆叶灌木与小花点 */}
    <g>
      <circle cx="650" cy="150" r="18" fill="var(--animal-success-color)" fillOpacity="0.34" />
      <circle cx="678" cy="142" r="23" fill="var(--animal-primary-color)" fillOpacity="0.3" />
      <circle cx="706" cy="152" r="15" fill="var(--animal-success-color)" fillOpacity="0.4" />
      <circle cx="866" cy="146" r="16" fill="var(--animal-primary-color)" fillOpacity="0.34" />
      <circle cx="891" cy="154" r="11" fill="var(--animal-success-color)" fillOpacity="0.4" />
    </g>
    <g fill="var(--animal-warning-color)">
      <circle cx="452" cy="160" r="4" />
      <circle cx="536" cy="148" r="3" />
      <circle cx="590" cy="166" r="3.5" />
      <circle cx="786" cy="134" r="3" />
    </g>
    <g fill="var(--animal-primary-color)" fillOpacity="0.55">
      <circle cx="330" cy="150" r="3" />
      <circle cx="396" cy="166" r="2.5" />
      <circle cx="508" cy="170" r="2.5" />
    </g>

    {/* 左侧暖沙渐隐，保证标题对比度 */}
    <defs>
      <linearGradient id="islandBannerFade" x1="0" y1="0" x2="520" y2="0" gradientUnits="userSpaceOnUse">
        <stop offset="0%" style={{ stopColor: 'var(--animal-bg-color)', stopOpacity: 1 }} />
        <stop offset="62%" style={{ stopColor: 'var(--animal-bg-color)', stopOpacity: 0.82 }} />
        <stop offset="100%" style={{ stopColor: 'var(--animal-bg-color)', stopOpacity: 0 }} />
      </linearGradient>
    </defs>
    <rect width="520" height="180" fill="url(#islandBannerFade)" />
  </svg>
);

export const DeskBooksQuillVignette: React.FC<{ className?: string }> = ({ className = '' }) => (
  <svg
    viewBox="0 0 320 260"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    className={`pointer-events-none select-none ${className}`}
    aria-hidden="true"
  >
    {/* 小岛圆丘与草地 */}
    <ellipse cx="160" cy="226" rx="128" ry="26" fill="var(--animal-primary-color)" fillOpacity="0.16" />
    <path
      d="M40 222C40 190 92 174 146 176C200 178 242 198 252 222Z"
      fill="var(--animal-success-color)"
      fillOpacity="0.22"
    />

    {/* 薄荷圆日、云朵与圆点 */}
    <circle cx="246" cy="58" r="30" fill="var(--animal-warning-color)" fillOpacity="0.3" />
    <circle cx="246" cy="58" r="18" fill="var(--animal-warning-color)" fillOpacity="0.36" />
    <g fill="var(--animal-bg-color-secondary)">
      <rect x="54" y="62" width="66" height="20" rx="10" />
      <circle cx="70" cy="62" r="12" />
      <circle cx="94" cy="57" r="15" />
    </g>
    <g fill="var(--animal-primary-color)" fillOpacity="0.5">
      <circle cx="44" cy="122" r="3.5" />
      <circle cx="72" cy="146" r="2.6" />
      <circle cx="272" cy="128" r="3" />
      <circle cx="292" cy="154" r="2.4" />
    </g>

    {/* 圆角书堆：三层暖沙/薄荷/草绿 */}
    <g>
      <rect
        x="54"
        y="176"
        width="196"
        height="38"
        rx="19"
        fill="var(--animal-primary-color)"
        fillOpacity="0.38"
      />
      <rect x="68" y="184" width="168" height="9" rx="4.5" fill="var(--animal-bg-color)" fillOpacity="0.9" />
      <circle cx="82" cy="195" r="3" fill="var(--animal-bg-color)" fillOpacity="0.9" />

      <rect
        x="64"
        y="140"
        width="190"
        height="38"
        rx="19"
        fill="var(--animal-warning-color)"
        fillOpacity="0.34"
      />
      <rect x="78" y="148" width="162" height="9" rx="4.5" fill="var(--animal-bg-color)" fillOpacity="0.88" />
      <circle cx="92" cy="159" r="3" fill="var(--animal-bg-color)" fillOpacity="0.88" />

      <rect
        x="78"
        y="104"
        width="178"
        height="38"
        rx="19"
        fill="var(--animal-success-color)"
        fillOpacity="0.32"
      />
      <rect x="92" y="112" width="150" height="9" rx="4.5" fill="var(--animal-bg-color)" fillOpacity="0.88" />
      <circle cx="106" cy="123" r="3" fill="var(--animal-bg-color)" fillOpacity="0.88" />
    </g>

    {/* 书堆上的圆叶芽与小圆点 */}
    <g>
      <path d="M168 102V78" stroke="var(--animal-text-color-secondary)" strokeWidth="2.4" strokeLinecap="round" />
      <path
        d="M168 84C167 70 176 62 190 62C191 76 182 84 168 84Z"
        fill="var(--animal-primary-color)"
        fillOpacity="0.62"
      />
      <path
        d="M167 92C159 90 152 83 151 72C163 73 168 81 167 92Z"
        fill="var(--animal-success-color)"
        fillOpacity="0.62"
      />
      <circle cx="196" cy="70" r="4" fill="var(--animal-warning-color)" />
      <circle cx="146" cy="82" r="3" fill="var(--animal-warning-color)" fillOpacity="0.8" />
    </g>

    {/* 岛角圆叶簇 */}
    <g>
      <circle cx="250" cy="196" r="16" fill="var(--animal-success-color)" fillOpacity="0.3" />
      <circle cx="274" cy="204" r="11" fill="var(--animal-primary-color)" fillOpacity="0.3" />
      <circle cx="236" cy="208" r="9" fill="var(--animal-success-color)" fillOpacity="0.36" />
    </g>
  </svg>
);