export class PendingEvents<T> {
  private items: T[] = [];
  private ready = false;

  push(item: T): void {
    if (!this.ready) {
      this.items.push(item);
    }
  }

  markReady(): T[] {
    this.ready = true;
    const flushed = this.items;
    this.items = [];
    return flushed;
  }

  get isReady(): boolean {
    return this.ready;
  }
}
