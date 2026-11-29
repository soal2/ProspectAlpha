export function sidebarCount(count: number | undefined): string {
  return count?.toLocaleString() ?? "未知";
}

export function backtestListMessage(count: number | undefined, failed: boolean): string | null {
  if (failed) return "回测任务加载失败";
  if (count === undefined) return "正在加载回测任务…";
  return count === 0 ? "暂无回测任务" : null;
}

export function intakeConfigMessage(loaded: boolean, failed: boolean): string {
  if (failed) return "配置加载失败";
  return loaded ? "配置已加载" : "正在加载配置…";
}
