import { formatShanghaiTime } from "@/lib/analysis-display";
import { createFileRoute } from "@tanstack/react-router";
import { Target, Database, Sparkles, ShieldCheck, Clock, Zap, Activity } from "lucide-react";
import { useState, useEffect } from "react";
import { getMonitorData } from "@/lib/data-service";
import { type AnalysisSummary, type DashboardStats } from "@/lib/types";
import { RiskBadge } from "@/components/risk-badge";

export const Route = createFileRoute("/monitor")({
  head: () => ({
    meta: [
      { title: "风险监控中心 · ProspectAlpha IPO RiskAgent" },
      {
        name: "description",
        content: "把每一次招股书分析沉淀为可复用的风险记忆 · 覆盖、证据、闭环价值与持续追踪",
      },
    ],
  }),
  component: MonitorPage,
});

function MonitorPage() {
  const [analyses, setAnalyses] = useState<AnalysisSummary[]>([]);
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getMonitorData()
      .then(({ analyses, stats }) => {
        if (!cancelled) {
          setAnalyses(analyses);
          setStats(stats);
        }
      })
      .catch(() => {
        if (!cancelled) setLoadFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);
  return (
    <div className="px-6 py-8 sm:px-10">
      <h1 className="font-serif text-3xl font-semibold">风险监控中心</h1>
      <p className="mt-1 text-sm text-muted-foreground">
        把每一次招股书分析沉淀为可复用的风险记忆 —— 覆盖广度、证据厚度、链路可信度与持续追踪
      </p>

      {loadFailed && (
        <p role="alert" className="mt-4 text-sm text-destructive">
          监控数据加载失败
        </p>
      )}
      <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {stats && (
          <>
            <KpiCard
              icon={Target}
              label="覆盖公司"
              value={stats.coveredIssuers}
              caption="按去重名称统计；排除草稿及占位名，天岳先进与全称合并"
            />
            <KpiCard
              icon={Database}
              label="证据沉淀"
              value={stats.evidenceCount}
              caption={`累计联网取证 ${stats.externalEvidenceCount} 条（每项任务内按成功获取且有内容记录的网址去重） · 平均每篇报告 ${stats.evidencePerReport === null ? "暂无报告" : `${stats.evidencePerReport.toFixed(1)} 条`}`}
            />
            <KpiCard
              icon={Sparkles}
              label="产出结论"
              value={stats.conclusions}
              caption="分析任务中的结论总数"
            />
            <KpiCard
              icon={ShieldCheck}
              label="交叉验证率"
              value={
                stats.crossValidationRate === null ? "暂无结论" : `${stats.crossValidationRate}%`
              }
              caption="≥2 个独立来源相互印证的结论占比。以引用对应的来源文档 ID 区分，同一文档多处引用只计一次；分母为全部结论。当前来源记录无法识别跨文档转载。"
            />
          </>
        )}
      </div>

      <section className="mt-8 rounded-2xl border border-border bg-card p-6">
        <div className="flex items-center gap-2">
          <Activity className="size-4 text-primary" />
          <h2 className="font-serif text-lg font-semibold">业务闭环价值</h2>
          <span className="text-xs text-muted-foreground">
            目前缺少配对的人工和系统工时，以及完整的模型用量记录。
          </span>
        </div>
        <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {stats && (
            <>
              <ValueTile icon={Clock} value="暂无数据" unit="" label="累计节省人力" />
              <ValueTile icon={Zap} value="暂无数据" unit="" label="平均效率提升" />
              <ValueTile icon={Sparkles} value="暂无数据" unit="" label="累计模型 Token" />
            </>
          )}
        </div>
      </section>

      <section className="mt-8 rounded-2xl border border-border bg-card p-6">
        <h2 className="font-serif text-lg font-semibold">每次分析概览</h2>
        <p className="mt-1 text-xs text-muted-foreground">
          每项分析任务单独列出，保留任务记录中的公司名称（含别名和占位名），并展示证据、风险评级与专家参与情况。
        </p>
        <div className="mt-4 overflow-hidden rounded-xl border border-border">
          <table className="w-full text-sm">
            <thead className="bg-muted/50 text-xs text-muted-foreground">
              <tr>
                <th className="px-4 py-2 text-left font-medium">公司</th>
                <th className="px-4 py-2 text-left font-medium">行业</th>
                <th className="px-4 py-2 text-left font-medium">风险等级</th>
                <th className="px-4 py-2 text-right font-medium">证据</th>
                <th className="px-4 py-2 text-right font-medium">高置信</th>
                <th className="px-4 py-2 text-right font-medium">专家</th>
                <th className="px-4 py-2 text-right font-medium">创建时间</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {analyses.map((a) => (
                <tr key={a.id} className="hover:bg-muted/30">
                  <td className="px-4 py-2.5">
                    <div className="font-medium">{a.name}</div>
                    <div className="text-[11px] text-muted-foreground tabular">{a.code}</div>
                  </td>
                  <td className="px-4 py-2.5 text-xs text-muted-foreground">{a.industry}</td>
                  <td className="px-4 py-2.5">
                    <RiskBadge level={a.riskLevel} />
                  </td>
                  <td className="px-4 py-2.5 text-right tabular">{a.evidenceCount}</td>
                  <td className="px-4 py-2.5 text-right tabular">{a.highConfidence}</td>
                  <td className="px-4 py-2.5 text-right tabular">{a.experts}</td>
                  <td className="px-4 py-2.5 text-right text-xs text-muted-foreground tabular">
                    {formatShanghaiTime(a.createdAt)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

function KpiCard({
  icon: Icon,
  label,
  value,
  caption,
}: {
  icon: typeof Target;
  label: string;
  value: string | number;
  caption: string;
}) {
  return (
    <div className="rounded-2xl border border-border bg-card p-5">
      <div className="grid size-9 place-items-center rounded-xl bg-primary/8 text-primary">
        <Icon className="size-4" />
      </div>
      <div className="mt-4 font-serif text-4xl font-semibold tabular">{value}</div>
      <div className="mt-1 text-sm font-medium">{label}</div>
      <div className="mt-2 text-xs text-muted-foreground">{caption}</div>
    </div>
  );
}

function ValueTile({
  icon: Icon,
  value,
  unit,
  label,
}: {
  icon: typeof Target;
  value: string;
  unit: string;
  label: string;
}) {
  return (
    <div className="rounded-xl border border-border bg-background p-4">
      <div className="grid size-8 place-items-center rounded-lg bg-primary/8 text-primary">
        <Icon className="size-3.5" />
      </div>
      <div className="mt-3 font-serif text-2xl font-semibold tabular">
        {value}
        <span className="ml-0.5 text-xs text-muted-foreground">{unit}</span>
      </div>
      <div className="mt-1 text-xs text-muted-foreground">{label}</div>
    </div>
  );
}
