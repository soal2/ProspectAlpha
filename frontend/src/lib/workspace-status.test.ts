import { expect, spyOn, test } from "bun:test";
import { getBacktests, getDashboardStats, getIntakeData } from "./data-service";
import { resolveApiUrl } from "./env";
import { backtestListMessage, intakeConfigMessage, sidebarCount } from "./workspace-status";

test("unavailable sidebar counts stay unknown, while loaded empty counts show zero", () => {
  expect(sidebarCount(undefined)).toBe("未知");
  expect(sidebarCount(0)).toBe("0");
});

test("backtests distinguish loading, failure, and a successful empty list", () => {
  expect(backtestListMessage(undefined, false)).toBe("正在加载回测任务…");
  expect(backtestListMessage(undefined, true)).toBe("回测任务加载失败");
  expect(backtestListMessage(0, false)).toBe("暂无回测任务");
  expect(backtestListMessage(1, false)).toBeNull();
});

test("intake configuration acknowledges failed checks and option requests", () => {
  expect(intakeConfigMessage(false, true)).toBe("配置加载失败");
  expect(intakeConfigMessage(false, false)).toBe("正在加载配置…");
  expect(intakeConfigMessage(true, false)).toBe("配置已加载");
});

test("failed browser workspace requests reject and use the same-origin API", async () => {
  const browser = { location: new URL("http://localhost:5173/analyses") };
  Object.defineProperty(globalThis, "window", { configurable: true, value: browser });
  const fetchMock = spyOn(globalThis, "fetch").mockImplementation(async () =>
    Response.json({ detail: "Unavailable" }, { status: 503 }),
  );
  try {
    const url = resolveApiUrl("/analysis-runs");
    expect(url).toBe("/api/analysis-runs");
    expect(new URL(url, browser.location).origin).toBe(browser.location.origin);
    await expect(getDashboardStats()).rejects.toMatchObject({ status: 503 });
    await expect(getIntakeData()).rejects.toMatchObject({ status: 503 });
    await expect(getBacktests()).rejects.toMatchObject({ status: 503 });
    expect(fetchMock.mock.calls.map(([path]) => path)).toEqual([
      "/api/analysis-runs",
      "/api/analysis-options",
      "/api/backtests",
    ]);
  } finally {
    Reflect.deleteProperty(globalThis, "window");
    fetchMock.mockRestore();
  }
});

test("a failed summary request makes the dashboard count unavailable", async () => {
  const fetchMock = spyOn(globalThis, "fetch").mockResolvedValueOnce(
    Response.json({ detail: "Missing run" }, { status: 404 }),
  );
  try {
    await expect(getDashboardStats()).rejects.toMatchObject({ status: 404 });
  } finally {
    fetchMock.mockRestore();
  }
});
