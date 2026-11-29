export function issuerCount(names: string[]) {
  const placeholders = new Set([
    "",
    "x",
    "-",
    "unknown",
    "未知",
    "未命名",
    "待确认",
    "待补充",
    "草稿",
  ]);
  const issuers = names.map((name) => name.normalize("NFKC").trim().toLowerCase());
  return new Set(
    issuers
      .filter((name) => !placeholders.has(name) && !/\bdraft\b|草稿/.test(name))
      .map((name) => (name === "山东天岳先进科技股份有限公司" ? "天岳先进" : name)),
  ).size;
}
