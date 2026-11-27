import { describe, expect, it } from "vitest";
import { LineBuffer } from "../line-buffer";

describe("LineBuffer", () => {
  it("splits chunks into complete lines and keeps the remainder", () => {
    const buffer = new LineBuffer();
    expect(buffer.push('{"a":1}\n{"b"')).toEqual(['{"a":1}']);
    expect(buffer.push(':2}\n')).toEqual(['{"b":2}']);
  });

  it("ignores empty lines", () => {
    const buffer = new LineBuffer();
    expect(buffer.push("\n\n")).toEqual([]);
  });
});
