export interface AppEnvironment {
  readonly apiBaseUrl: string;
  readonly defaultTenantId: string;
}

interface RuntimeConfigWindow extends Window {
  __KKH25_CONFIG__?: {
    API_BASE_URL?: string;
    DEFAULT_TENANT_ID?: string;
  };
}

function readRuntimeConfig(): {API_BASE_URL?: string; DEFAULT_TENANT_ID?: string} {
  if (typeof window === 'undefined') return {};
  return (window as RuntimeConfigWindow).__KKH25_CONFIG__ ?? {};
}

const runtime = readRuntimeConfig();

const defaultApiUrl =
  typeof window !== 'undefined' ? `http://${window.location.hostname}:8000` : 'http://localhost:8000';

export const environment: AppEnvironment = {
  apiBaseUrl: (runtime.API_BASE_URL || defaultApiUrl).replace(/\/+$/, ''),
  defaultTenantId: runtime.DEFAULT_TENANT_ID || 'tn-drda',
};
