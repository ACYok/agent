export function isAllowedNavigation(url: string, devUrl?: string): boolean {
  if (devUrl) {
    return url.startsWith(devUrl);
  }
  return url.startsWith("file://");
}

export function isExternalHttpUrl(url: string): boolean {
  return url.startsWith("http://") || url.startsWith("https://");
}
