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

function resolveDefaultApiUrl(): string {
  if (typeof window === 'undefined') return '';
  const host = window.location.hostname;
  const isLocal =
    host === 'localhost' ||
    host === '127.0.0.1' ||
    host.startsWith('192.168.') ||
    host.startsWith('10.');
  return isLocal
    ? `http://${host}:8000`
    : 'https://production-integrating-tribune-phillips.trycloudflare.com';
}

const defaultApiUrl = resolveDefaultApiUrl();

export const environment: AppEnvironment = {
  apiBaseUrl: (runtime.API_BASE_URL ?? defaultApiUrl).replace(/\/+$/, ''),
  defaultTenantId: runtime.DEFAULT_TENANT_ID || 'tn-drda',
};
