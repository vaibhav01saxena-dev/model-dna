/**
 * Atelier Theme Persistence & Root Attribute Controller.
 * Exclusively configurable via the Settings workspace.
 */

export type AtelierTheme = 'ivory' | 'midnight';

export const THEME_STORAGE_KEY = 'model_dna_atelier_theme';

export function getSavedAtelierTheme(): AtelierTheme {
  if (typeof window === 'undefined') return 'ivory';
  try {
    const raw = window.localStorage.getItem(THEME_STORAGE_KEY);
    return raw === 'midnight' ? 'midnight' : 'ivory';
  } catch {
    return 'ivory';
  }
}

export function applyAtelierTheme(theme: AtelierTheme): void {
  if (typeof document !== 'undefined') {
    document.documentElement.setAttribute('data-theme', theme);
  }
  if (typeof window !== 'undefined') {
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // Ignore storage restrictions
    }
  }
}

export function initializeAtelierTheme(): AtelierTheme {
  const theme = getSavedAtelierTheme();
  applyAtelierTheme(theme);
  return theme;
}
