// The name a page carries at its top, by its address: a page that still waits for its answers shows its name at once,
// over the skeleton. Only pages whose name is fixed and stands first (a stock, a rule or a list has its own; Home none).
const NAMES: Record<string, string> = { "/positions": "Portfolio", "/activity": "Portfolio", "/rule/rules": "Rules", "/rule/lists": "Rules", "/safety": "Safety", "/more": "More" };
export const pageHeading = (path: string): string | null => NAMES[path.replace(/\/+$/, "")] ?? null;
