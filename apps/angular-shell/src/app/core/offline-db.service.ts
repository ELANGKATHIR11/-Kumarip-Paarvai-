import {Injectable} from '@angular/core';
import Dexie, {type Table} from 'dexie';
import type {
  Asset,
  CitizenReport,
  Inspection,
  TenantBootstrapConfig,
} from '@kkh25/shared-core';

export interface StorageQuotaStats {
  usageBytes: number;
  quotaBytes: number;
  percentUsed: number;
  supported: boolean;
}

class Kkh25OfflineDatabase extends Dexie {
  bootstrap!: Table<TenantBootstrapConfig, string>;
  assets!: Table<Asset, string>;
  inspections!: Table<Inspection, string>;
  citizenReports!: Table<CitizenReport, string>;

  constructor() {
    super('kkh25_digital_twin_db');
    this.version(2).stores({
      bootstrap: 'tenantId',
      assets: 'uid, qrToken, blockCode, assetClass',
      inspections: 'id, assetUid, status, timestamp, idempotencyKey',
      citizenReports: 'id, trackingId, assetUid, qrToken, createdAt',
    });
  }
}

@Injectable({providedIn: 'root'})
export class OfflineDbService {
  private readonly db = new Kkh25OfflineDatabase();
  private memBootstrap: TenantBootstrapConfig | null = null;
  private memAssets: Asset[] = [];
  private memInspections: Inspection[] = [];
  private memReports: CitizenReport[] = [];

  async saveBootstrap(config: TenantBootstrapConfig): Promise<void> {
    this.memBootstrap = config;
    try {
      await this.db.bootstrap.put({...config, syncedAt: new Date().toISOString()});
    } catch {
      // Fallback to in-memory cache when IndexedDB is restricted
    }
  }

  async getBootstrap(tenantId?: string): Promise<TenantBootstrapConfig | null> {
    try {
      if (tenantId) {
        const match = await this.db.bootstrap.get(tenantId);
        if (match) {
          this.memBootstrap = match;
          return match;
        }
        return null;
      }
      const first = await this.db.bootstrap.toCollection().first();
      if (first) {
        this.memBootstrap = first;
        return first;
      }
      return this.memBootstrap;
    } catch {
      return this.memBootstrap;
    }
  }

  async replaceCachedAssets(assets: Asset[], blockCode?: string): Promise<void> {
    try {
      if (blockCode) {
        await this.db.assets.where('blockCode').equals(blockCode).delete();
        await this.db.assets.bulkPut(assets);
        this.memAssets = [
          ...this.memAssets.filter((a) => a.blockCode !== blockCode),
          ...assets,
        ];
      } else {
        await this.db.assets.clear();
        await this.db.assets.bulkPut(assets);
        this.memAssets = [...assets];
      }
    } catch {
      this.memAssets = [...assets];
    }
  }

  async listCachedAssets(blockCode?: string): Promise<Asset[]> {
    try {
      const items = blockCode
        ? await this.db.assets.where('blockCode').equals(blockCode).toArray()
        : await this.db.assets.toArray();
      if (!blockCode) this.memAssets = items;
      return items;
    } catch {
      return blockCode
        ? this.memAssets.filter((a) => a.blockCode === blockCode)
        : [...this.memAssets];
    }
  }

  async listInspections(): Promise<Inspection[]> {
    try {
      const items = await this.db.inspections.orderBy('timestamp').reverse().toArray();
      this.memInspections = items;
      return items;
    } catch {
      return [...this.memInspections].sort((a, b) => b.timestamp.localeCompare(a.timestamp));
    }
  }

  async addInspection(inspection: Inspection): Promise<void> {
    try {
      await this.db.inspections.put(inspection);
    } catch {
      this.memInspections = [
        inspection,
        ...this.memInspections.filter((i) => i.id !== inspection.id),
      ];
    }
  }

  async updateInspectionStatus(
    id: string,
    status: Inspection['status'],
    errorDetail?: string
  ): Promise<void> {
    try {
      await this.db.inspections.update(id, {status, errorDetail});
    } catch {
      this.memInspections = this.memInspections.map((item) =>
        item.id === id ? {...item, status, errorDetail} : item
      );
    }
  }

  async listCitizenReports(assetUid: string): Promise<CitizenReport[]> {
    try {
      return await this.db.citizenReports
        .where('assetUid')
        .equals(assetUid)
        .reverse()
        .sortBy('createdAt');
    } catch {
      return this.memReports
        .filter((r) => r.assetUid === assetUid)
        .sort((a, b) => b.createdAt.localeCompare(a.createdAt));
    }
  }

  async addCitizenReport(report: CitizenReport): Promise<void> {
    try {
      await this.db.citizenReports.put(report);
    } catch {
      this.memReports = [report, ...this.memReports];
    }
  }

  async getStorageEstimate(): Promise<StorageQuotaStats> {
    if (
      typeof navigator !== 'undefined' &&
      navigator.storage &&
      typeof navigator.storage.estimate === 'function'
    ) {
      try {
        const est = await navigator.storage.estimate();
        const usageBytes = est.usage ?? 0;
        const quotaBytes = est.quota ?? 0;
        const percentUsed =
          quotaBytes > 0 ? Math.min(100, Number(((usageBytes / quotaBytes) * 100).toFixed(2))) : 0;
        return {usageBytes, quotaBytes, percentUsed, supported: true};
      } catch {
        // Fall through
      }
    }
    return {usageBytes: 0, quotaBytes: 0, percentUsed: 0, supported: false};
  }
}
