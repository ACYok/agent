export class LineBuffer {
  private remainder = "";

  push(chunk: string): string[] {
    this.remainder += chunk;
    const parts = this.remainder.split("\n");
    this.remainder = parts.pop() ?? "";
    return parts.filter((line) => line.trim() !== "");
  }
}
