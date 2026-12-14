/**
 * Centralized product and environment configuration.
 * Changing VITE_APP_NAME or `defaultProductName` updates branding globally.
 */

export type OperatingMode = 'public_demo' | 'local_research' | 'online_live';

export interface AppConfig {
  productName: string;
  productTagline: string;
  phaseLabel: string;
  version: string;
  operatingMode: OperatingMode;
  apiBaseUrl: string;
}

const rawMode = import.meta.env.VITE_OPERATING_MODE as string | undefined;
const resolvedMode: OperatingMode =
  rawMode === 'public_demo' || rawMode === 'online_live'
    ? rawMode
    : 'local_research';

const rawApiBase = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '';

export const appConfig: AppConfig = {
  productName:
    (import.meta.env.VITE_APP_NAME as string | undefined)?.trim() || 'Model DNA',
  productTagline: 'The Research Atelier · Behavioral Forensics & Model Qualification',
  phaseLabel: 'The Research Atelier',
  version: '0.1.0',
  operatingMode: resolvedMode,
  apiBaseUrl: rawApiBase.trim().replace(/\/+$/, '') || 'http://127.0.0.1:8000',
};

/**
 * Resolves effective operating mode. Build-time `public_demo` is locked read-only;
 * other modes allow a safe read-only downgrade via `?mode=public_demo`.
 */
export function getEffectiveOperatingMode(): OperatingMode {
  if (appConfig.operatingMode === 'public_demo') {
    return 'public_demo';
  }
  if (typeof window !== 'undefined') {
    try {
      const params = new URLSearchParams(window.location.search);
      if (params.get('mode') === 'public_demo') {
        return 'public_demo';
      }
    } catch {
      // Ignore malformed location search
    }
  }
  return appConfig.operatingMode;
}

export function isPublicDemoMode(): boolean {
  return getEffectiveOperatingMode() === 'public_demo';
}
