const statusLabels = new Map(
  Object.entries({
    completed: "任务已完成",
    failed: "任务失败",
    clarifying: "待补充信息",
    awaiting_industry_confirmation: "待确认行业",
    awaiting_human_review: "待人工复核",
    awaiting_expert_selection: "待选择专家",
    queued: "排队中",
    parsing: "解析中",
    indexing: "索引中",
    agent_running: "专家分析中",
    reporting: "生成报告中",
    quality_review: "证据质检中",
  }),
);

export function runStatusLabel(status: string) {
  return statusLabels.get(status) ?? status;
}

export function visibleEvidence<T extends { id: string }>(rows: T[], id: string | null): T | null {
  return rows.find((row) => row.id === id) ?? rows[0] ?? null;
}

const shanghaiFormatter = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

export function formatShanghaiTime(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "时间未知"
    : `${shanghaiFormatter.format(date)}（北京时间）`;
}

export const FROZEN_SCORE_MEANING = "冻结评分衡量 IPO 上市风险，不代表破发或违约概率。";

export function reviewStatusLabel(status: string) {
  return status === "draft" ? "草稿 · 待审阅" : status;
}

export function eventDisplay<T extends { title: string; summary?: string | null }>(
  event: T,
): T & { summary?: string | null } {
  switch (event.title) {
    case "战略层完整报告已生成":
    case "报告生成完成":
      return {
        ...event,
        title: "报告草稿已生成",
        summary: event.title === "报告生成完成" ? "等待证据质检。" : event.summary,
      };
    case "质检审裁通过":
      return {
        ...event,
        title: "证据质检未记录问题",
        summary: "报告仍以审阅状态为准，弱支持结论可能需要人工复核。",
      };
    case "质检审裁完成":
      return {
        ...event,
        title: "证据质检结束",
        summary: event.summary?.replace("review_status=draft", "报告仍为草稿"),
      };
    default:
      return event;
  }
}

export function reportPipelineLabels(events: { event_type: string; title: string }[]) {
  const has = (type: string) => events.some((event) => event.event_type === type);
  const fallback = has("report_synthesis_fallback");
  const narrative = fallback
    ? "确定性证据合成（回退）"
    : events.some((event) => event.title === "战略层完整报告已生成")
      ? "战略叙事已通过结构及引用校验"
      : "暂无战略叙事记录";
  const qa = has("qa_issue_found")
    ? "证据质检发现问题"
    : has("qa_passed")
      ? "证据质检未记录问题"
      : has("qa_no_verified_findings")
        ? "证据质检结束，未形成通过证据门禁的结论"
        : "暂无证据质检结果";
  return { narrative, qa };
}
