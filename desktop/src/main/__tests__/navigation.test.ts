import { describe, expect, it } from "vitest";
import { isAllowedNavigation, isExternalHttpUrl } from "../navigation";

describe("navigation guard", () => {
  it("allows only the dev origin or local files", () => {
    expect(isAllowedNavigation("http://localhost:5173/", "http://localhost:5173")).toBe(true);
    expect(isAllowedNavigation("https://evil.example", "http://localhost:5173")).toBe(false);
    expect(isAllowedNavigation("file:///D:/app/index.html")).toBe(true);
    expect(isAllowedNavigation("https://evil.example")).toBe(false);
  });

  it("opens only http(s) externally", () => {
    expect(isExternalHttpUrl("https://example.com")).toBe(true);
    expect(isExternalHttpUrl("http://example.com")).toBe(true);
    expect(isExternalHttpUrl("javascript:alert(1)")).toBe(false);
    expect(isExternalHttpUrl("file:///etc/passwd")).toBe(false);
  });
});
