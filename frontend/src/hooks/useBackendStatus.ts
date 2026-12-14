import { useCallback, useEffect, useState } from 'react';
import {
  ApiClientError,
  fetchHealth,
  fetchMetadata,
  type HealthResponse,
  type MetadataResponse,
} from '../services/apiClient';

export type ConnectionState = 'checking' | 'connected' | 'degraded' | 'offline';

export interface BackendStatusState {
  connectionState: ConnectionState;
  health: HealthResponse | null;
  metadata: MetadataResponse | null;
  errorMessage: string | null;
  errorCode: string | null;
  lastCheckedAt: string | null;
  isRefreshing: boolean;
  refresh: () => Promise<void>;
}

export function useBackendStatus(): BackendStatusState {
  const [connectionState, setConnectionState] =
    useState<ConnectionState>('checking');
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [metadata, setMetadata] = useState<MetadataResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [errorCode, setErrorCode] = useState<string | null>(null);
  const [lastCheckedAt, setLastCheckedAt] = useState<string | null>(null);
  const [isRefreshing, setIsRefreshing] = useState(false);

  const refresh = useCallback(async () => {
    setIsRefreshing(true);
    try {
      const [healthData, metaData] = await Promise.all([
        fetchHealth(),
        fetchMetadata(),
      ]);
      setHealth(healthData);
      setMetadata(metaData);
      setErrorMessage(null);
      setErrorCode(null);
      setConnectionState(healthData.status === 'ok' ? 'connected' : 'degraded');
    } catch (err) {
      setHealth(null);
      setMetadata(null);
      setConnectionState('offline');
      if (err instanceof ApiClientError) {
        setErrorMessage(err.message);
        setErrorCode(err.code);
      } else {
        setErrorMessage('Unexpected error while checking backend.');
        setErrorCode('UNKNOWN_ERROR');
      }
    } finally {
      setLastCheckedAt(new Date().toISOString());
      setIsRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return {
    connectionState,
    health,
    metadata,
    errorMessage,
    errorCode,
    lastCheckedAt,
    isRefreshing,
    refresh,
  };
}
