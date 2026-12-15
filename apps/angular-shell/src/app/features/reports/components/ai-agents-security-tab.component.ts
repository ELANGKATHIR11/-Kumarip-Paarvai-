import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  inject,
  signal,
} from '@angular/core';
import {FormsModule} from '@angular/forms';
import {
  formatProblemMessage,
  type AgentRun,
  type AuditChainVerification,
  type ModelRegistryEntry,
  type SecurityThreatEvent,
} from '@kkh25/shared-core';
import {ApiService} from '../../../core/api.service';
import {BootstrapService} from '../../../core/bootstrap.service';
import {LanguageService} from '../../../core/language.service';
import {ToastService} from '../../../core/toast.service';

@Component({
  selector: 'kkh-ai-agents-security-tab',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule],
  template: `
    <div class="space-y-5">
      <!-- 1. Live LangGraph AI Agent Runs & Monsoon Budget Brief Generator -->
      <section class="rounded-xl border border-slate-200 bg-white p-4 shadow-xs space-y-4">
        <div class="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 class="text-sm font-bold text-slate-900">
              {{ langSvc.dict().governance.agentsTitle }}
            </h2>
            <p class="mt-0.5 text-xs text-slate-500">
              {{ langSvc.dict().governance.agentsDesc }}
            </p>
          </div>

          <div class="flex flex-wrap items-center gap-2">
            <label for="agent-budget-cap" class="text-xs font-medium text-slate-600">
              {{ langSvc.dict().governance.budgetCapLabel }}:
            </label>
            <input
              id="agent-budget-cap"
              type="number"
              min="5"
              max="500"
              step="5"
              [(ngModel)]="budgetCapLakhs"
              class="h-9 w-20 rounded-lg border border-slate-300 px-2 text-xs font-mono-tabular text-slate-900"
            />
            <button
              type="button"
              [disabled]="!bootstrapSvc.isOnline() || runningAgent()"
              (click)="generateMonsoonBrief()"
              class="h-9 rounded-lg bg-[#0F4C5C] px-3.5 text-xs font-semibold text-white hover:bg-[#0B3945] disabled:bg-slate-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
            >
              {{
                runningAgent()
                  ? langSvc.dict().governance.generatingBriefBtn
                  : langSvc.dict().governance.generateBriefBtn
              }}
            </button>
          </div>
        </div>

        @if (loading()) {
          <div class="space-y-2" aria-busy="true">
            <div class="h-14 animate-pulse rounded-lg bg-slate-100"></div>
            <div class="h-14 animate-pulse rounded-lg bg-slate-100"></div>
          </div>
        } @else if (agentRuns().length === 0) {
          <p class="rounded-lg border border-dashed border-slate-200 p-5 text-center text-xs text-slate-500">
            {{ langSvc.dict().governance.noAgentRuns }}
          </p>
        } @else {
          <div class="space-y-2.5">
            @for (run of agentRuns(); track run.id) {
              <article class="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5 text-xs space-y-2">
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <div class="flex items-center gap-2">
                    <span class="font-bold text-slate-900">{{ run.agentName }}</span>
                    <span
                      class="rounded px-2 py-0.5 text-[10px] font-bold"
                      [class]="
                        run.status === 'COMPLETED'
                          ? 'bg-emerald-100 text-emerald-800'
                          : run.status === 'FAILED'
                            ? 'bg-red-100 text-red-800'
                            : 'bg-sky-100 text-sky-800'
                      "
                    >
                      {{ run.status }}
                    </span>
                  </div>
                  <div class="flex items-center gap-3 font-mono-tabular text-[11px] text-slate-500">
                    <span>{{ langSvc.dict().governance.latencyLabel }}: {{ run.latencyMs }} ms</span>
                    <span>{{ run.startedAt }}</span>
                  </div>
                </div>

                <p class="leading-relaxed text-slate-800">
                  {{ langSvc.lang() === 'ta' ? run.summaryTa : run.summaryEn }}
                </p>

                @if (run.toolTraces.length > 0) {
                  <div>
                    <button
                      type="button"
                      (click)="toggleTrace(run.id)"
                      class="text-[11px] font-semibold text-[#0F4C5C] hover:underline"
                    >
                      {{ langSvc.dict().governance.toolTracesLabel }} ({{ run.toolTraces.length }})
                      {{ expandedRunId() === run.id ? '▲' : '▼' }}
                    </button>

                    @if (expandedRunId() === run.id) {
                      <div class="mt-2 space-y-1.5 rounded-lg border border-slate-200 bg-white p-2.5">
                        @for (trace of run.toolTraces; track $index) {
                          <div class="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-1.5 last:border-b-0 last:pb-0">
                            <span class="font-mono-tabular font-semibold text-slate-800">
                              {{ trace.toolName }}
                            </span>
                            <span class="font-mono-tabular text-[11px] text-slate-500">
                              {{ trace.durationMs }} ms · {{ trace.status }}
                            </span>
                            <p class="w-full text-[11px] text-slate-600">
                              {{ trace.inputSummary }} → {{ trace.outputSummary }}
                            </p>
                          </div>
                        }
                      </div>
                    }
                  </div>
                }
              </article>
            }
          </div>
        }
      </section>

      <!-- 2. Security Sentinel & Audit Hash Chain Verification -->
      <section class="rounded-xl border border-slate-200 bg-white p-4 shadow-xs space-y-4">
        <div class="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 class="text-sm font-bold text-slate-900">
              {{ langSvc.dict().governance.securityTitle }}
            </h2>
            <p class="mt-0.5 text-xs text-slate-500">
              {{ langSvc.dict().governance.securityDesc }}
            </p>
          </div>
          <button
            type="button"
            [disabled]="!bootstrapSvc.isOnline() || verifyingChain()"
            (click)="verifyAuditHashChain()"
            class="h-9 rounded-lg border border-[#0F4C5C] bg-[#EEF6F8] px-3.5 text-xs font-semibold text-[#0F4C5C] hover:bg-[#0F4C5C] hover:text-white disabled:opacity-50"
          >
            {{
              verifyingChain()
                ? langSvc.dict().governance.verifyingChainBtn
                : langSvc.dict().governance.verifyChainBtn
            }}
          </button>
        </div>

        @if (chainResult(); as chain) {
          <div
            class="rounded-lg border p-3 text-xs"
            [class]="
              chain.valid
                ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                : 'border-red-200 bg-red-50 text-red-900'
            "
          >
            <p class="font-bold">
              {{
                chain.valid
                  ? langSvc.dict().governance.chainValidLabel
                  : langSvc.dict().governance.chainInvalidLabel
              }}
            </p>
            <p class="mt-1">
              {{ langSvc.lang() === 'ta' ? chain.messageTa : chain.messageEn }}
            </p>
            <p class="mt-1 font-mono-tabular text-[11px] opacity-85">
              {{ langSvc.dict().governance.verifiedEntriesLabel }}: {{ chain.verifiedEntries }} ·
              {{ langSvc.dict().governance.headHashLabel }}: {{ chain.headHash }}
            </p>
          </div>
        }

        @if (threats().length === 0) {
          <p class="rounded-lg border border-dashed border-slate-200 p-5 text-center text-xs text-slate-500">
            {{ langSvc.dict().governance.noSecurityEvents }}
          </p>
        } @else {
          <div class="space-y-2">
            @for (ev of threats(); track ev.id) {
              <div class="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <span class="font-mono-tabular font-bold text-slate-900">{{ ev.eventType }}</span>
                  <div class="flex items-center gap-2">
                    @if (ev.anomalyScore !== null && ev.anomalyScore !== undefined) {
                      <span class="font-mono-tabular text-[11px] text-slate-600">
                        Score: {{ ev.anomalyScore.toFixed(3) }}
                      </span>
                    }
                    <span
                      class="rounded px-2 py-0.5 text-[10px] font-bold"
                      [class]="
                        ev.severity === 'HIGH'
                          ? 'bg-red-100 text-red-800'
                          : ev.severity === 'MEDIUM'
                            ? 'bg-amber-100 text-amber-800'
                            : 'bg-slate-200 text-slate-700'
                      "
                    >
                      {{ ev.severity }}
                    </span>
                  </div>
                </div>
                <p class="mt-1 text-slate-700">
                  {{ langSvc.lang() === 'ta' ? ev.detailsTa : ev.detailsEn }}
                </p>
              </div>
            }
          </div>
        }
      </section>

      <!-- 3. Active ML Model Registry -->
      <section class="rounded-xl border border-slate-200 bg-white shadow-xs overflow-hidden">
        <div class="border-b border-slate-200 px-4 py-3">
          <h2 class="text-sm font-bold text-slate-900">
            {{ langSvc.dict().governance.modelRegistryTitle }}
          </h2>
        </div>

        @if (models().length === 0) {
          <p class="p-5 text-center text-xs text-slate-500">
            {{ langSvc.dict().governance.noModels }}
          </p>
        } @else {
          <div class="overflow-x-auto">
            <table class="min-w-full divide-y divide-slate-200 text-left text-xs">
              <thead class="bg-slate-50 text-[11px] font-semibold uppercase text-slate-600">
                <tr>
                  <th class="px-4 py-2.5">{{ langSvc.dict().governance.colModel }}</th>
                  <th class="px-4 py-2.5">{{ langSvc.dict().governance.colVersion }}</th>
                  <th class="px-4 py-2.5">{{ langSvc.dict().governance.colTask }}</th>
                  <th class="px-4 py-2.5">{{ langSvc.dict().governance.colRocAuc }}</th>
                  <th class="px-4 py-2.5">{{ langSvc.dict().governance.colStatus }}</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-200">
                @for (m of models(); track m.modelId) {
                  <tr>
                    <td class="px-4 py-2.5 font-semibold text-slate-900">{{ m.name }}</td>
                    <td class="px-4 py-2.5 font-mono-tabular">{{ m.version }}</td>
                    <td class="px-4 py-2.5 text-slate-600">{{ m.task }}</td>
                    <td class="px-4 py-2.5 font-mono-tabular font-bold text-[#0F4C5C]">
                      {{ m.rocAuc > 0 ? m.rocAuc.toFixed(3) : (m.f1Score != null ? 'F1 ' + m.f1Score.toFixed(3) : 'N/A') }}
                    </td>
                    <td class="px-4 py-2.5 font-semibold">{{ m.status }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>
      <!-- 4. Input Security, Tamper-Evident Audit Ledger, AgentOps & MLOps -->
      <section class="rounded-xl border border-slate-200 bg-white p-4 shadow-xs space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
          <h2 class="text-sm font-bold text-slate-900">
            {{ langSvc.lang() === 'ta' ? 'பாதுகாப்பு, தணிக்கைச் சங்கிலி, ஏஜென்ட் & MLOps நிலை' : 'Input Security, Tamper-Evident Audit Ledger, AgentOps & MLOps' }}
          </h2>
          <button
            type="button"
            (click)="onTriggerMlops()"
            [disabled]="runningMlops()"
            class="rounded-lg bg-[#0F4C5C] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#0B3A47] disabled:opacity-50"
          >
            {{
              runningMlops()
                ? (langSvc.lang() === 'ta' ? 'மீள்பயிற்சி நடைபெறுகிறது...' : 'Retraining...')
                : (langSvc.lang() === 'ta' ? 'MLOps சரிபார்ப்பு & மீள்பயிற்சி' : 'Run MLOps Verification & Retrain')
            }}
          </button>
        </div>

        <div class="grid gap-3 md:grid-cols-3 text-xs">
          <div class="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-1">
            <div class="font-semibold text-slate-700">
              {{ langSvc.lang() === 'ta' ? 'உள்ளீட்டுப் பாதுகாப்பு வடிகட்டி' : 'Input Security Filter' }}
            </div>
            @if (wafStatus(); as w) {
              <div class="text-emerald-700 font-bold">{{ w.status }} · {{ w.rulesLoaded }} {{ langSvc.lang() === 'ta' ? 'விதிகள்' : 'Rules' }}</div>
              <div class="text-slate-600">
                {{ langSvc.lang() === 'ta' ? 'ஆய்வு' : 'Inspected' }}: {{ w.inspectedRequests }} · {{ langSvc.lang() === 'ta' ? 'தடுக்கப்பட்டது' : 'Blocked' }}: {{ w.blockedRequests }}
              </div>
            } @else {
              <div class="text-slate-500">{{ langSvc.lang() === 'ta' ? 'ஏற்றுகிறது...' : 'Loading...' }}</div>
            }
          </div>

          <div class="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-1">
            <div class="font-semibold text-slate-700">
              {{ langSvc.lang() === 'ta' ? 'தணிக்கைச் சங்கிலி (SHA-256 + Merkle)' : 'Tamper-Evident Audit Ledger (SHA-256 + Merkle)' }}
            </div>
            @if (blockchainStatus(); as b) {
              <div class="text-emerald-700 font-bold">
                {{ b.chainValid ? (langSvc.lang() === 'ta' ? 'சரிபார்க்கப்பட்டது' : 'VALID') : 'INVALID' }} · {{ langSvc.lang() === 'ta' ? 'தொகுதிகள்' : 'Blocks' }}: {{ b.blockHeight }}
              </div>
              <div class="font-mono text-[11px] text-slate-600 truncate">
                Merkle: {{ b.merkleRoot }}
              </div>
            } @else {
              <div class="text-slate-500">{{ langSvc.lang() === 'ta' ? 'ஏற்றுகிறது...' : 'Loading...' }}</div>
            }
          </div>

          <div class="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-1">
            <div class="font-semibold text-slate-700">
              {{ langSvc.lang() === 'ta' ? 'ஏஜென்ட் செயல்பாட்டு அளவீடுகள்' : 'AgentOps Telemetry' }}
            </div>
            @if (agentOps(); as a) {
              <div class="text-[#0F4C5C] font-bold">
                {{ langSvc.lang() === 'ta' ? 'இயக்கங்கள்' : 'Runs' }}: {{ a.totalRuns }} · {{ langSvc.lang() === 'ta' ? 'வெற்றி' : 'Success' }}: {{ (a.overallSuccessRate * 100).toFixed(0) }}%
              </div>
              <div class="text-slate-600">p50: {{ a.p50LatencyMs }}ms · p95: {{ a.p95LatencyMs }}ms</div>
            } @else {
              <div class="text-slate-500">{{ langSvc.lang() === 'ta' ? 'ஏற்றுகிறது...' : 'Loading...' }}</div>
            }
          </div>
        </div>
      </section>
    </div>
  `,
})
export class AiAgentsSecurityTabComponent implements OnInit {
  readonly langSvc = inject(LanguageService);
  readonly bootstrapSvc = inject(BootstrapService);
  private readonly apiSvc = inject(ApiService);
  private readonly toastSvc = inject(ToastService);

  readonly loading = signal<boolean>(true);
  readonly runningAgent = signal<boolean>(false);
  readonly verifyingChain = signal<boolean>(false);
  readonly runningMlops = signal<boolean>(false);
  readonly wafStatus = signal<{status: string; rulesLoaded: number; inspectedRequests: number; blockedRequests: number} | null>(null);
  readonly blockchainStatus = signal<{blockHeight: number; chainValid: boolean; merkleRoot: string} | null>(null);
  readonly agentOps = signal<{totalRuns: number; overallSuccessRate: number; p50LatencyMs: number; p95LatencyMs: number} | null>(null);

  constructor() {
    void this.loadGovTechTelemetry();
  }

  async loadGovTechTelemetry(): Promise<void> {
    try {
      const [waf, chain, ops] = await Promise.all([
        this.apiSvc.client.getFirewallStatus(),
        this.apiSvc.client.getBlockchainStatus(),
        this.apiSvc.client.getAgentOpsMetrics(),
      ]);
      this.wafStatus.set(waf);
      this.blockchainStatus.set(chain);
      this.agentOps.set(ops);
    } catch {
      // Non-fatal if user role lacks admin WAF scope
    }
  }

  async onTriggerMlops(): Promise<void> {
    this.runningMlops.set(true);
    try {
      const res = await this.apiSvc.client.triggerMlopsRetrain();
      this.toastSvc.push(
        `MLOps ${res.pipelineStatus}: ${res.retrainedModel.modelId} (${res.retrainedModel.version})`,
        'success'
      );
      await this.loadGovTechTelemetry();
    } catch (err) {
      this.toastSvc.push(formatProblemMessage(err, this.langSvc.lang()), 'error');
    } finally {
      this.runningMlops.set(false);
    }
  }
  readonly agentRuns = signal<AgentRun[]>([]);
  readonly threats = signal<SecurityThreatEvent[]>([]);
  readonly models = signal<ModelRegistryEntry[]>([]);
  readonly chainResult = signal<AuditChainVerification | null>(null);
  readonly expandedRunId = signal<string | null>(null);

  budgetCapLakhs = 60;

  ngOnInit(): void {
    void this.loadGovernanceData();
  }

  private async loadGovernanceData(): Promise<void> {
    if (!this.bootstrapSvc.isOnline()) {
      this.loading.set(false);
      return;
    }
    this.loading.set(true);
    try {
      const [runs, threatList, modelList] = await Promise.all([
        this.apiSvc.client.listAgentRuns(),
        this.apiSvc.client.listSecurityThreats(),
        this.apiSvc.client.listModelRegistry(),
      ]);
      this.agentRuns.set(runs);
      this.threats.set(threatList);
      this.models.set(modelList);
    } catch (err) {
      this.toastSvc.push(formatProblemMessage(err, this.langSvc.lang()), 'error');
    } finally {
      this.loading.set(false);
    }
  }

  toggleTrace(runId: string): void {
    this.expandedRunId.set(this.expandedRunId() === runId ? null : runId);
  }

  async generateMonsoonBrief(): Promise<void> {
    this.runningAgent.set(true);
    try {
      const run = await this.apiSvc.client.planMonsoonBudgetAgent({
        budgetLakhs: this.budgetCapLakhs,
        lang: this.langSvc.lang(),
      });
      this.agentRuns.update((prev) => [run, ...prev]);
      this.expandedRunId.set(run.id);
      this.toastSvc.push(this.langSvc.dict().governance.briefSuccessToast, 'success');
    } catch (err) {
      this.toastSvc.push(formatProblemMessage(err, this.langSvc.lang()), 'error');
    } finally {
      this.runningAgent.set(false);
    }
  }

  async verifyAuditHashChain(): Promise<void> {
    this.verifyingChain.set(true);
    try {
      const result = await this.apiSvc.client.verifyAuditChain();
      this.chainResult.set(result);
    } catch (err) {
      this.toastSvc.push(formatProblemMessage(err, this.langSvc.lang()), 'error');
    } finally {
      this.verifyingChain.set(false);
    }
  }
}
