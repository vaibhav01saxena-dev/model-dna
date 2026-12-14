import type { PageId } from '../features/navigation';

interface IconProps {
  pageId: PageId;
}

/**
 * Minimal 14x14 monochrome SVG glyphs for navigation (no emoji icons).
 */
export function NavIcon({ pageId }: IconProps) {
  const common = {
    width: 14,
    height: 14,
    viewBox: '0 0 16 16',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.5,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    'aria-hidden': true,
  };

  switch (pageId) {
    case 'overview':
      return (
        <svg {...common}>
          <rect x="2" y="2" width="5" height="5" />
          <rect x="9" y="2" width="5" height="5" />
          <rect x="2" y="9" width="5" height="5" />
          <rect x="9" y="9" width="5" height="5" />
        </svg>
      );
    case 'experiments':
      return (
        <svg {...common}>
          <path d="M6 2v4l-3.5 6.5A1 1 0 0 0 3.4 14h9.2a1 1 0 0 0 .9-1.5L10 6V2" />
          <path d="M5 2h6" />
        </svg>
      );
    case 'mind-compiler':
      return (
        <svg {...common}>
          <path d="M5 4 2 8l3 4" />
          <path d="M11 4l3 4-3 4" />
          <path d="M9 3 7 13" />
        </svg>
      );
    case 'test-library':
      return (
        <svg {...common}>
          <path d="M3 3h10v10H3z" />
          <path d="M6 6h4" />
          <path d="M6 9h4" />
        </svg>
      );
    case 'model-registry':
      return (
        <svg {...common}>
          <ellipse cx="8" cy="4" rx="5" ry="2" />
          <path d="M3 4v8c0 1.1 2.2 2 5 2s5-.9 5-2V4" />
          <path d="M3 8c0 1.1 2.2 2 5 2s5-.9 5-2" />
        </svg>
      );
    case 'behavioral-dna':
      return (
        <svg {...common}>
          <path d="M4 2c0 4 8 4 8 8s-8 4-8 4" />
          <path d="M12 2c0 4-8 4-8 8s8 4 8 4" />
        </svg>
      );
    case 'failure-inspector':
      return (
        <svg {...common}>
          <circle cx="7" cy="7" r="4.5" />
          <path d="m10.5 10.5 3 3" />
          <path d="M7 5v2.5" />
        </svg>
      );
    case 'reports':
      return (
        <svg {...common}>
          <path d="M3 13V7" />
          <path d="M8 13V3" />
          <path d="M13 13V9" />
        </svg>
      );
    case 'settings':
      return (
        <svg {...common}>
          <circle cx="8" cy="8" r="2.5" />
          <path d="M8 1.5v2M8 12.5v2M1.5 8h2M12.5 8h2" />
        </svg>
      );
  }
}
