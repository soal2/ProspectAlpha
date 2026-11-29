import { expect, test } from "bun:test";
import {
  eventDisplay,
  formatShanghaiTime,
  runStatusLabel,
  reportPipelineLabels,
  visibleEvidence,
} from "./analysis-display";

test("task status preserves live values and labels known states", () => {
  expect(runStatusLabel("awaiting_industry_confirmation")).toBe("待确认行业");
  expect(runStatusLabel("future_state")).toBe("future_state");
});

test("preview resolves only against current rows", () => {
  expect(visibleEvidence([{ id: "B" }], "A")).toEqual({ id: "B" });
  expect(visibleEvidence([], "A")).toBeNull();
});

test("timestamps use Shanghai time and omit raw fractional seconds", () => {
  expect(formatShanghaiTime("2026-11-25T17:50:26.694482+00:00")).toContain("2026/11/26 01:50:26");
  expect(formatShanghaiTime("n/a")).toBe("时间未知");
});

test("legacy narrative and QA titles distinguish checks from review approval", () => {
  expect(eventDisplay({ title: "战略层完整报告已生成" }).title).toBe("报告草稿已生成");
  expect(eventDisplay({ title: "质检审裁通过" }).summary).toContain("仍以审阅状态为准");
});

test("strategic narrative success and deterministic fallback share the same QA label", () => {
  const events = [
    { event_type: "report_section_generated", title: "战略层完整报告已生成" },
    { event_type: "qa_passed", title: "质检审裁通过" },
  ];
  expect(reportPipelineLabels(events)).toEqual({
    narrative: "战略叙事已通过结构及引用校验",
    qa: "证据质检未记录问题",
  });
  expect(
    reportPipelineLabels([...events, { event_type: "report_synthesis_fallback", title: "" }]),
  ).toEqual({ narrative: "确定性证据合成（回退）", qa: "证据质检未记录问题" });
});
