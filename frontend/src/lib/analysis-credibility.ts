export function evidenceRecordLegend(items: { id: string; verifierStatus: string }[]): string {
  const records = new Map(items.map(({ id, verifierStatus }) => [id, verifierStatus]));
  let supported = 0;
  let candidates = 0;
  for (const status of records.values()) {
    if (status === "supported" || status === "weakly_supported") supported++;
    if (status === "retrieval_candidate") candidates++;
  }
  return (
    `证据库 ${records.size} 条记录 · 门禁支持 ${supported} 条 · 检索候选 ${candidates} 条 · ` +
    `其他审计记录 ${records.size - supported - candidates} 条`
  );
}

const scoreLabels = {
  D1: "标准化财务指标",
  D2: "非标隐性风险",
  D3: "文本粉饰度",
  EXT: "外部共振",
};

export type FrozenRiskScore = {
  score: number;
  risk_level: string;
  scorecard_version: string;
  breakdown?: Partial<Record<keyof typeof scoreLabels, number>>;
  limitations?: string[];
};

export function frozenScoreDisplay(score: FrozenRiskScore) {
  const components = (Object.keys(scoreLabels) as (keyof typeof scoreLabels)[]).flatMap((key) => {
    const value = score.breakdown?.[key];
    return value === undefined ? [] : [`${key} ${scoreLabels[key]} ${value.toFixed(2)} 分`];
  });
  const limitations = [...(score.limitations ?? [])];
  if (score.breakdown?.D1 === 0 && !limitations.some((limit) => limit.includes("D1"))) {
    limitations.push("D1 贡献为 0，历史快照未说明因子覆盖，不能据此判断风险低。");
  }
  if (score.breakdown?.EXT === 0) {
    limitations.push("EXT 为 0 表示缺少独立外部佐证，外部覆盖未知，不能据此判断风险低。");
  }
  return { total: `${score.score.toFixed(2)}/100`, components, limitations };
}

export function offerPriceDisplay(price: number | null) {
  return price === null ? "未知" : `HK$ ${price}`;
}

export function materialProgressDisplay(status: string | undefined, done: number, total: number) {
  const labels: Record<string, string> = {
    completed: "已完成",
    parsing: "处理中",
    indexing: "处理中",
    failed: "失败",
    pending: "等待启动",
    incomplete: "索引覆盖不完整",
    unavailable: "索引状态不可用",
  };
  return {
    percent:
      total > 0
        ? Math.max(0, Math.min(status === "completed" ? 100 : 99, Math.round((done / total) * 100)))
        : 0,
    status: labels[status ?? ""] ?? "进度未知",
  };
}
