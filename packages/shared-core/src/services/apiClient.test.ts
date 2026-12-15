import assert from 'node:assert/strict';
import test, {mock} from 'node:test';
import {getDict} from '../i18n/index';
import {
  ApiProblemError,
  createApiClient,
  formatProblemMessage,
  haversineMeters,
  resolveConditionBand,
  sanitizeMediaUrl,
} from './apiClient';
import type {AciBandConfig, TenantBootstrapConfig} from '../types/domain';

function makeJsonResponse(
  body: unknown,
  status = 200,
  contentType = 'application/json',
  extraHeaders: Record<string, string> = {}
): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'content-type': contentType,
      ...extraHeaders,
    },
  });
}

test('Tamil and English i18n dictionaries maintain 100% key parity with no empty strings', () => {
  const ta = getDict('ta');
  const en = getDict('en');
  assert.deepEqual(Object.keys(ta).sort(), Object.keys(en).sort());

  for (const section of Object.keys(ta) as Array<keyof typeof ta>) {
    const taKeys = Object.keys(ta[section]).sort();
    const enKeys = Object.keys(en[section]).sort();
    assert.deepEqual(taKeys, enKeys, `Key mismatch in i18n section "${section}"`);
    for (const k of taKeys) {
      const taVal = (ta[section] as Record<string, string>)[k];
      const enVal = (en[section] as Record<string, string>)[k];
      assert.ok(taVal.trim().length > 0, `Empty ta.${section}.${k}`);
      assert.ok(enVal.trim().length > 0, `Empty en.${section}.${k}`);
    }
  }
});

test('LiveApiClient attaches Bearer token, X-Request-ID, credentials: include, and parses bootstrap', async () => {
  const bootstrapStub: TenantBootstrapConfig = {
    tenantId: 'tn-01',
    districtNameTa: 'மாவட்டம்',
    districtNameEn: 'District',
    govtBannerTa: 'தமிழ்நாடு அரசு',
    govtBannerEn: 'Government of Tamil Nadu',
    mapBbox: [77.1, 8.0, 77.6, 8.4],
    defaultCenter: [77.35, 8.2],
    defaultZoom: 11,
    vectorTileUrlTemplate: 'https://api.example.gov/api/v1/tiles/{z}/{x}/{y}.pbf',
    blocks: [],
    schemes: [{code: 'SCH-1', nameTa: 'திட்டம் 1', nameEn: 'Scheme 1'}],
    aciBands: [
      {band: 'GOOD', minAci: 80, maxAci: 100, hexColor: '#15803D', labelTa: 'நன்று', labelEn: 'Good'},
      {band: 'CRITICAL', minAci: 0, maxAci: 39, hexColor: '#B91C1C', labelTa: 'மிக மோசம்', labelEn: 'Critical'},
    ],
    snapshotYears: [2024, 2025, 2026],
    capabilities: {
      monsoonBudgetAgent: true,
      securitySentinel: true,
      vectorTiles: true,
      kkh18Import: true,
      kkh36Webhook: true,
    },
  };

  const fetchMock = mock.fn(async (input: string | URL | Request, init?: RequestInit) => {
    assert.equal(String(input), 'https://api.example.gov/api/v1/bootstrap');
    assert.equal(init?.credentials, 'include');
    const headers = init?.headers as Record<string, string>;
    assert.equal(headers['Authorization'], 'Bearer rs256-test-token');
    assert.ok(headers['X-Request-ID'] && headers['X-Request-ID'].length > 8);
    return makeJsonResponse(bootstrapStub);
  });

  const client = createApiClient({
    apiBaseUrl: 'https://api.example.gov/',
    getAccessToken: () => 'rs256-test-token',
    fetchImpl: fetchMock as unknown as typeof fetch,
  });

  const data = await client.getBootstrap();
  assert.equal(data.tenantId, 'tn-01');
  assert.equal(fetchMock.mock.callCount(), 1);
});

test('LiveApiClient performs single-flight 401 silent refresh retry across concurrent requests', async () => {
  let token = 'expired-token';
  let refreshCount = 0;

  const onRefreshToken = mock.fn(async () => {
    refreshCount++;
    await new Promise((r) => setTimeout(r, 10));
    token = 'fresh-rs256-token';
    return token;
  });

  const fetchMock = mock.fn(async (_url: string | URL | Request, init?: RequestInit) => {
    const headers = init?.headers as Record<string, string>;
    if (headers['Authorization'] === 'Bearer expired-token') {
      return makeJsonResponse(
        {title: 'Token Expired', status: 401, detail: 'Access token expired'},
        401,
        'application/problem+json'
      );
    }
    return makeJsonResponse([]);
  });

  const client = createApiClient({
    apiBaseUrl: 'https://api.example.gov',
    getAccessToken: () => token,
    onRefreshToken,
    fetchImpl: fetchMock as unknown as typeof fetch,
  });

  const [runs, threats] = await Promise.all([
    client.listAgentRuns(),
    client.listSecurityThreats(),
  ]);

  assert.deepEqual(runs, []);
  assert.deepEqual(threats, []);
  assert.equal(refreshCount, 1, 'Concurrent 401 responses must trigger only ONE single-flight refresh');
  assert.equal(fetchMock.mock.callCount(), 4);
});

test('LiveApiClient parses RFC 7807 application/problem+json into localized ApiProblemError', async () => {
  const fetchMock = mock.fn(async () =>
    makeJsonResponse(
      {
        type: 'https://api.example.gov/problems/phash-replay',
        title: 'Duplicate Photo Hash Detected',
        status: 409,
        detail: 'Photo pHash matches earlier submission',
        code: 'PHASH_REPLAY',
      },
      409,
      'application/problem+json',
      {'x-request-id': 'req-409-xyz'}
    )
  );

  const client = createApiClient({
    apiBaseUrl: 'https://api.example.gov',
    getAccessToken: () => 'valid-token',
    fetchImpl: fetchMock as unknown as typeof fetch,
  });

  await assert.rejects(
    () =>
      client.checkSpatialClearance({
        assetUid: 'ASSET-1',
        proposedScheme: 'SCHEME-A',
      }),
    (err: unknown) => {
      assert.ok(err instanceof ApiProblemError);
      assert.equal(err.status, 409);
      assert.equal(err.requestId, 'req-409-xyz');
      const enMsg = formatProblemMessage(err, 'en');
      const taMsg = formatProblemMessage(err, 'ta');
      assert.ok(enMsg.includes('409 Spoof Alert'));
      assert.ok(taMsg.includes('409'));
      return true;
    }
  );
});

test('Dynamic condition bands, Haversine math, and media URL sanitizer work strictly without mocks', () => {
  const customBands: AciBandConfig[] = [
    {band: 'GOOD', minAci: 85, maxAci: 100, hexColor: '#15803D', labelTa: 'நன்று', labelEn: 'Good'},
    {band: 'FAIR', minAci: 65, maxAci: 84, hexColor: '#A16207', labelTa: 'சராசரி', labelEn: 'Fair'},
    {band: 'POOR', minAci: 45, maxAci: 64, hexColor: '#C2410C', labelTa: 'மோசம்', labelEn: 'Poor'},
    {band: 'CRITICAL', minAci: 0, maxAci: 44, hexColor: '#B91C1C', labelTa: 'மிக மோசம்', labelEn: 'Critical'},
  ];

  assert.equal(resolveConditionBand(84, customBands), 'FAIR');
  assert.equal(resolveConditionBand(85, customBands), 'GOOD');
  assert.equal(resolveConditionBand(40, customBands), 'CRITICAL');

  assert.equal(haversineMeters(10, 75, 10, 75), 0);
  assert.ok(haversineMeters(10.0, 75.0, 10.01, 75.0) > 1000);

  assert.equal(sanitizeMediaUrl('https://cdn.example.gov/photo.webp'), 'https://cdn.example.gov/photo.webp');
  assert.equal(sanitizeMediaUrl('javascript:alert(1)'), null);
  assert.equal(sanitizeMediaUrl(null), null);
});
