import { expect, test } from "bun:test";
import {
  evidenceRecordLegend,
  frozenScoreDisplay,
  offerPriceDisplay,
} from "./analysis-credibility";

test("evidence counts use record identity and status, including records sharing a PDF anchor", () => {
  expect(
    evidenceRecordLegend([
      { id: "ev-1", verifierStatus: "supported" },
      { id: "ev-2", verifierStatus: "weakly_supported" },
      { id: "ev-1", verifierStatus: "supported" },
      { id: "ev-3", verifierStatus: "retrieval_candidate" },
      { id: "ev-4", verifierStatus: "rejected_by_debate" },
    ]),
  ).toBe("证据库 4 条记录 · 门禁支持 2 条 · 检索候选 1 条 · 其他审计记录 1 条");
});

test("frozen score displays the saved total and explains missing coverage", () => {
  const display = frozenScoreDisplay({
    score: 47.53,
    scorecard_version: "ipo-risk-v2-hidden-first",
    risk_level: "medium",
    breakdown: { D1: 0, D2: 30, D3: 17.53, EXT: 0 },
    limitations: ["D1（显性财务风险）没有可计分因子；贡献为 0 分不代表低风险。"],
  });
  expect(display.total).toBe("47.53/100");
  expect(display.components.join(" ")).toContain("EXT");
  expect(display.limitations.join(" ")).toContain("没有可计分因子");
  expect(display.limitations.join(" ")).toContain("外部覆盖未知");
});

test("offer price distinguishes missing from zero", () => {
  expect(offerPriceDisplay(null)).toBe("未知");
  expect(offerPriceDisplay(0)).toBe("HK$ 0");
});

test("only completed stages display 100 percent", async () => {
  const { materialProgressDisplay } = await import("./analysis-credibility");
  expect(materialProgressDisplay("completed", 26, 26)).toEqual({ percent: 100, status: "已完成" });
  expect(materialProgressDisplay("indexing", 8, 8)).toEqual({ percent: 99, status: "处理中" });
  expect(materialProgressDisplay("failed", 8, 8)).toEqual({ percent: 99, status: "失败" });
  expect(materialProgressDisplay("pending", 0, 32)).toEqual({ percent: 0, status: "等待启动" });
});
