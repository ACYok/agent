import { describe, expect, it } from "vitest";
import { PendingEvents } from "../pending-events";

describe("PendingEvents", () => {
  it("buffers events until ready, then flushes once", () => {
    const queue = new PendingEvents<number>();
    queue.push(1);
    queue.push(2);
    expect(queue.isReady).toBe(false);
    expect(queue.markReady()).toEqual([1, 2]);
    expect(queue.isReady).toBe(true);
    expect(queue.markReady()).toEqual([]);
  });

  it("does not buffer after ready", () => {
    const queue = new PendingEvents<number>();
    queue.markReady();
    queue.push(3);
    expect(queue.markReady()).toEqual([]);
  });
});
