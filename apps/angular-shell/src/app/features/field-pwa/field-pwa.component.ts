import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import {FormsModule} from '@angular/forms';
import {ActivatedRoute} from '@angular/router';
import {
  formatProblemMessage,
  type Asset,
  type Inspection,
} from '@kkh25/shared-core';
import {ApiService} from '../../core/api.service';
import {AuthService} from '../../core/auth.service';
import {BootstrapService} from '../../core/bootstrap.service';
import type {EdgePhotoAnalysis} from '../../core/edge-media.service';
import {LanguageService} from '../../core/language.service';
import {OfflineDbService, type StorageQuotaStats} from '../../core/offline-db.service';
import {ToastService} from '../../core/toast.service';
import {OfflineSyncQueueDrawerComponent} from './components/offline-sync-queue-drawer.component';
import {PhotoQualityCaptureComponent} from './components/photo-quality-capture.component';
import {QrAssetPickerComponent} from './components/qr-asset-picker.component';
import {TamilVoiceRecorderComponent} from './components/tamil-voice-recorder.component';

@Component({
  selector: 'kkh-field-pwa',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    FormsModule,
    QrAssetPickerComponent,
    TamilVoiceRecorderComponent,
    PhotoQualityCaptureComponent,
    OfflineSyncQueueDrawerComponent,
  ],
  template: `
    <div class="mx-auto max-w-4xl space-y-4 px-4 pb-24 pt-5 lg:pb-12">
      <!-- Header & Persistent Online/Offline Sync Bar -->
      <header class="rounded-xl border border-slate-200 bg-white p-4 shadow-xs space-y-3">
        <div class="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 class="text-lg font-bold text-slate-900">{{ langSvc.dict().field.title }}</h1>
            <p class="text-xs text-slate-500">{{ langSvc.dict().field.subtitle }}</p>
          </div>

          <div class="flex flex-wrap items-center gap-2">
            <span
              class="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold"
              [class]="
                bootstrapSvc.isOnline()
                  ? 'bg-emerald-50 text-emerald-800 border border-emerald-200'
                  : 'bg-amber-50 text-amber-900 border border-amber-300'
              "
            >
              <span
                class="h-2 w-2 rounded-full"
                [class]="bootstrapSvc.isOnline() ? 'bg-emerald-600' : 'bg-amber-600'"
                aria-hidden="true"
              ></span>
              {{
                bootstrapSvc.isOnline()
                  ? langSvc.dict().field.onlineStatus
                  : langSvc.dict().field.offlineStatus
              }}
              · {{ pendingCount() }} {{ langSvc.dict().field.pendingCount }}
            </span>

            <button
              type="button"
              [disabled]="!bootstrapSvc.isOnline() || syncingQueue() || pendingCount() === 0"
              (click)="syncQueuedInspections()"
              class="h-9 rounded-lg bg-[#0F4C5C] px-3 text-xs font-semibold text-white hover:bg-[#0B3945] disabled:bg-slate-300"
            >
              {{ syncingQueue() ? langSvc.dict().field.syncing : langSvc.dict().field.syncNow }}
            </button>
          </div>
        </div>

        <!-- Block Snapshot Sync + Real IndexedDB Storage Quota Bar -->
        <div class="grid grid-cols-1 gap-3 border-t border-slate-200 pt-3 sm:grid-cols-2">
          <div class="flex items-center gap-2">
            <label for="field-block-select" class="sr-only">
              {{ langSvc.dict().gis.blockLabel }}
            </label>
            <select
              id="field-block-select"
              [(ngModel)]="selectedBlockCode"
              class="h-9 flex-1 rounded-lg border border-slate-300 bg-white px-2.5 text-xs text-slate-900"
            >
              @for (b of blocks(); track b.code) {
                <option [value]="b.code">
                  {{ langSvc.lang() === 'ta' ? b.nameTa : b.nameEn }}
                </option>
              } @empty {
                <option [value]="selectedBlockCode || 'ALL'">
                  {{ selectedBlockCode || langSvc.dict().gis.allBlocks }}
                </option>
              }
            </select>
            <button
              type="button"
              [disabled]="!bootstrapSvc.isOnline() || downloadingSnapshot()"
              (click)="downloadBlockSnapshot()"
              class="h-9 shrink-0 rounded-lg border border-[#0F4C5C] bg-[#EEF6F8] px-3 text-xs font-semibold text-[#0F4C5C] hover:bg-[#0F4C5C] hover:text-white disabled:opacity-50"
            >
              {{
                downloadingSnapshot()
                  ? langSvc.dict().field.downloadingSnapshot
                  : langSvc.dict().field.downloadSnapshot
              }}
            </button>
          </div>

          <div class="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-[11px]">
            <div class="flex items-center justify-between text-slate-600">
              <span>{{ langSvc.dict().field.storageQuotaLabel }}</span>
              <span class="font-mono-tabular font-semibold text-slate-800">
                {{ formatMb(storageStats().usageBytes) }} / {{ formatMb(storageStats().quotaBytes) }}
                ({{ storageStats().percentUsed }}%)
              </span>
            </div>
            <div class="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
              <div
                class="h-full rounded-full bg-[#0F4C5C] transition-all"
                [style.width.%]="storageStats().percentUsed"
              ></div>
            </div>
          </div>
        </div>
      </header>

      <kkh-qr-asset-picker
        [assets]="cachedAssets()"
        [selectedAsset]="selectedAsset()"
        [userCoords]="userCoords()"
        (assetSelected)="selectedAsset.set($event)"
      />

      <kkh-tamil-voice-recorder
        [note]="voiceNote()"
        (noteChanged)="voiceNote.set($event)"
      />

      <kkh-photo-quality-capture
        [photo]="photoAnalysis()"
        [observedAci]="observedAci()"
        (photoChanged)="photoAnalysis.set($event)"
        (observedAciChanged)="observedAci.set($event)"
      />

      <!-- Step 4: Save to Offline IndexedDB Outbox -->
      <section class="rounded-xl border border-slate-200 bg-white p-4 shadow-xs flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 class="text-sm font-bold text-slate-900">{{ langSvc.dict().field.step4Title }}</h2>
          @if (selectedAsset(); as sel) {
            <p class="text-xs text-slate-500 font-mono-tabular">
              {{ sel.uid }} · ACI {{ observedAci() }}
            </p>
          }
        </div>
        <button
          type="button"
          (click)="saveOfflineInspection()"
          class="h-11 rounded-lg bg-[#0F4C5C] px-5 text-sm font-semibold text-white hover:bg-[#0B3945] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-[#0F4C5C]"
        >
          {{ langSvc.dict().field.saveOfflineBtn }}
        </button>
      </section>

      <kkh-offline-sync-queue-drawer [inspections]="inspections()" />
    </div>
  `,
})
export class FieldPwaComponent implements OnInit {
  readonly langSvc = inject(LanguageService);
  readonly bootstrapSvc = inject(BootstrapService);
  private readonly authSvc = inject(AuthService);
  private readonly apiSvc = inject(ApiService);
  private readonly offlineDb = inject(OfflineDbService);
  private readonly toastSvc = inject(ToastService);
  private readonly route = inject(ActivatedRoute);

  readonly blocks = computed(() => this.bootstrapSvc.config()?.blocks ?? []);
  readonly cachedAssets = signal<Asset[]>([]);
  readonly selectedAsset = signal<Asset | null>(null);
  readonly userCoords = signal<{lat: number; lng: number} | null>(null);
  readonly voiceNote = signal<string>('');
  readonly photoAnalysis = signal<EdgePhotoAnalysis | null>(null);
  readonly observedAci = signal<number>(60);
  readonly inspections = signal<Inspection[]>([]);
  readonly downloadingSnapshot = signal<boolean>(false);
  readonly syncingQueue = signal<boolean>(false);
  readonly storageStats = signal<StorageQuotaStats>({
    usageBytes: 0,
    quotaBytes: 0,
    percentUsed: 0,
    supported: false,
  });

  selectedBlockCode = '';

  readonly pendingCount = computed(
    () => this.inspections().filter((i) => i.status === 'QUEUED' || i.status === 'FAILED').length
  );

  ngOnInit(): void {
    this.selectedBlockCode =
      this.authSvc.assignedBlockCode() || this.blocks()[0]?.code || 'ALL';
    void this.loadLocalState();
    this.requestGps();
  }

  private async loadLocalState(): Promise<void> {
    const [assets, queue, storage] = await Promise.all([
      this.offlineDb.listCachedAssets(),
      this.offlineDb.listInspections(),
      this.offlineDb.getStorageEstimate(),
    ]);
    this.cachedAssets.set(assets);
    this.inspections.set(queue);
    this.storageStats.set(storage);

    const preselectedUid = this.route.snapshot.queryParamMap.get('asset');
    if (preselectedUid) {
      const found = assets.find((a) => a.uid === preselectedUid);
      if (found) {
        this.selectedAsset.set(found);
        this.observedAci.set(found.currentAci);
      }
    }
  }

  private requestGps(): void {
    if (typeof navigator === 'undefined' || !navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        this.userCoords.set({lat: pos.coords.latitude, lng: pos.coords.longitude});
      },
      () => {
        this.userCoords.set(null);
      },
      {enableHighAccuracy: true, timeout: 6000}
    );
  }

  async downloadBlockSnapshot(): Promise<void> {
    if (!this.bootstrapSvc.isOnline()) return;
    const code = this.selectedBlockCode || this.blocks()[0]?.code || 'ALL';
    this.downloadingSnapshot.set(true);
    try {
      const snap = await this.apiSvc.client.getBlockSnapshot(code);
      await this.offlineDb.replaceCachedAssets(snap.assets, code === 'ALL' ? undefined : code);
      this.cachedAssets.set(await this.offlineDb.listCachedAssets());
      this.storageStats.set(await this.offlineDb.getStorageEstimate());
      this.toastSvc.push(this.langSvc.dict().field.snapshotSyncedToast, 'success');
    } catch (err) {
      this.toastSvc.push(formatProblemMessage(err, this.langSvc.lang()), 'error');
    } finally {
      this.downloadingSnapshot.set(false);
    }
  }

  async saveOfflineInspection(): Promise<void> {
    const asset = this.selectedAsset();
    if (!asset) {
      this.toastSvc.push(this.langSvc.dict().field.selectAssetError, 'warning');
      return;
    }
    const note = this.voiceNote().trim();
    if (!note) {
      this.toastSvc.push(this.langSvc.dict().field.addNoteError, 'warning');
      return;
    }

    const photo = this.photoAnalysis();
    const coords = this.userCoords();
    const id =
      typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID()
        : `insp-${Date.now()}`;

    const record: Inspection = {
      id,
      assetUid: asset.uid,
      inspectorRole: this.authSvc.role() ?? 'FIELD_STAFF',
      timestamp: new Date().toISOString(),
      observedAci: this.observedAci(),
      voiceNoteTa: note,
      photoDataUrl: photo?.dataUrl,
      originalSizeKb: photo?.originalSizeKb,
      compressedSizeKb: photo?.compressedSizeKb,
      blurScore: photo?.blurScore,
      brightnessScore: photo?.brightnessScore,
      lat: coords?.lat ?? null,
      lng: coords?.lng ?? null,
      status: 'QUEUED',
      idempotencyKey: `kkh25-${id}`,
    };

    await this.offlineDb.addInspection(record);
    this.inspections.set(await this.offlineDb.listInspections());
    this.storageStats.set(await this.offlineDb.getStorageEstimate());
    this.voiceNote.set('');
    this.photoAnalysis.set(null);
    this.toastSvc.push(this.langSvc.dict().field.savedQueuedToast, 'success');
  }

  async syncQueuedInspections(): Promise<void> {
    if (!this.bootstrapSvc.isOnline()) return;
    const pending = this.inspections().filter((i) => i.status === 'QUEUED' || i.status === 'FAILED');
    if (pending.length === 0) return;

    this.syncingQueue.set(true);
    let syncedCount = 0;

    for (const item of pending) {
      await this.offlineDb.updateInspectionStatus(item.id, 'UPLOADING');
      this.inspections.set(await this.offlineDb.listInspections());
      try {
        await this.apiSvc.client.syncInspection(item);
        await this.offlineDb.updateInspectionStatus(item.id, 'SYNCED');
        syncedCount++;
      } catch (err) {
        const msg = formatProblemMessage(err, this.langSvc.lang());
        await this.offlineDb.updateInspectionStatus(item.id, 'FAILED', msg);
        this.toastSvc.push(msg, 'error');
      }
      this.inspections.set(await this.offlineDb.listInspections());
    }

    this.syncingQueue.set(false);
    this.storageStats.set(await this.offlineDb.getStorageEstimate());
    if (syncedCount > 0) {
      this.toastSvc.push(this.langSvc.dict().field.syncedToast, 'success');
    }
  }

  formatMb(bytes: number): string {
    if (!bytes) return '0 MB';
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }
}
