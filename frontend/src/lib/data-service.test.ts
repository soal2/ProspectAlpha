import { expect, spyOn, test } from "bun:test";
import {
  getAnalyses,
  getAnalysis,
  getAnalysisRun,
  getMonitorData,
  streamAnalysisRun,
} from "./data-service";
import { resolveApiUrl } from "./env";

test("the API resolver produces an absolute URL in Node", () => {
  expect(new Request(resolveApiUrl("/health")).url).toBe("http://127.0.0.1:5173/api/health");
});

test("analysis loaders give server fetch an absolute URL through the Vite proxy", async () => {
  const fetchMock = spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const request = new Request(input);
    expect(request.url).toBe("http://127.0.0.1:5173/api/analysis-runs/run_test");
    return Response.json({ run_id: "run_test" });
  });
  try {
    await expect(getAnalysisRun("run_test")).resolves.toMatchObject({ run_id: "run_test" });
  } finally {
    fetchMock.mockRestore();
  }
});

test.each([
  [{}, null],
  [{ offer_price: null }, null],
  [{ offer_price: "" }, null],
  [{ offer_price: 0 }, 0],
])("analysis summary preserves the offer price state for %j", async (structuredData, expected) => {
  const fetchMock = spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    if (String(input).endsWith("/report")) {
      return Response.json({ detail: "Report not found" }, { status: 404 });
    }
    return Response.json({ run_id: "run_test", findings: [], structured_data: structuredData });
  });
  try {
    await expect(getAnalysis("run_test")).resolves.toMatchObject({ offerPrice: expected });
  } finally {
    fetchMock.mockRestore();
  }
});

test("Monitor and analyses each use a single compact list request", async () => {
  const list = [
    {
      run_id: "run_completed",
      company_name: "天岳先进",
      status: "completed",
      created_at: "2026-11-25T00:00:00Z",
      findings: [{ confidence: 0.9 }],
      evidence_count: 46,
      corroborated_count: 1,
      external_evidence_count: 0,
      report_risk_level: "medium",
      expert_count: 3,
    },
    {
      run_id: "run_second_report",
      company_name: "山东天岳先进科技股份有限公司",
      status: "completed",
      created_at: "2026-11-25T00:00:30Z",
      findings: [],
      evidence_count: 51,
      corroborated_count: 0,
      external_evidence_count: 0,
      report_risk_level: "low",
      expert_count: 3,
    },
    {
      run_id: "run_failed",
      company_name: "天岳先进",
      status: "failed",
      created_at: "2026-11-25T00:01:00Z",
      findings: [],
      evidence_count: 32,
      corroborated_count: 0,
      external_evidence_count: 0,
      report_risk_level: null,
      expert_count: 0,
    },
  ];
  const fetchMock = spyOn(globalThis, "fetch").mockImplementation(
    async (input: RequestInfo | URL) => {
      expect(new URL(new Request(input).url).pathname).toBe("/api/analysis-runs");
      return Response.json(list);
    },
  );
  try {
    const monitor = await getMonitorData();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(monitor.stats).toMatchObject({
      totalAnalyses: 3,
      coveredIssuers: 1,
      evidenceCount: 129,
      evidencePerReport: 48.5,
      crossValidationRate: 100,
      externalEvidenceCount: 0,
    });
    expect(await getAnalyses()).toEqual(monitor.analyses);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(monitor.analyses[2]).toMatchObject({ status: "failed", hasReport: false });

    fetchMock.mockResolvedValueOnce(Response.json([list[2]]));
    await expect(getMonitorData()).resolves.toMatchObject({
      stats: { evidenceCount: 32, evidencePerReport: null },
    });
  } finally {
    fetchMock.mockRestore();
  }
});

test("stream progress frames use the same connection and stop at the terminal frame", async () => {
  const message = (payload: object) => `data: ${JSON.stringify(payload)}

`;
  const fetchMock = spyOn(globalThis, "fetch").mockImplementation(
    async (input: RequestInfo | URL) => {
      expect(new URL(new Request(input).url).searchParams.get("progress")).toBe("true");
      return new Response(
        message({ type: "progress", progress: { status: "parsing" } }) +
          message({ type: "done", run: { status: "completed" } }) +
          message({ type: "progress", progress: { status: "failed" } }),
      );
    },
  );
  const received: string[] = [];
  try {
    await streamAnalysisRun(
      "run_test",
      () => {},
      (run) => received.push(run.status),
      {
        onProgress: (progress) => received.push(progress.status),
      },
    );
    expect(received).toEqual(["parsing", "completed"]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  } finally {
    fetchMock.mockRestore();
  }
});
