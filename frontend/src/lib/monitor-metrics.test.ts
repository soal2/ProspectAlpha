import { expect, test } from "bun:test";
import { issuerCount } from "./monitor-metrics";

test("issuer coverage merges Tianyue aliases and excludes diagnosis placeholders", () => {
  expect(
    issuerCount([
      "山东天岳先进科技股份有限公司",
      "天岳先进",
      " Diagnostic boundary draft ",
      "x",
      "",
    ]),
  ).toBe(1);
});
