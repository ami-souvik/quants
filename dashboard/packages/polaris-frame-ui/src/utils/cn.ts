export type ClassValue =
  | string
  | number
  | boolean
  | null
  | undefined
  | ClassValue[];

function flatten(input: ClassValue, out: string[]): void {
  if (!input && input !== 0) return;
  if (typeof input === "string" || typeof input === "number") {
    const trimmed = String(input).trim();
    if (trimmed) out.push(trimmed);
    return;
  }
  if (Array.isArray(input)) {
    for (const item of input) {
      flatten(item, out);
    }
  }
}

/**
 * Joins conditional class names without requiring an external dependency.
 */
export function cn(...inputs: ClassValue[]): string {
  const out: string[] = [];
  for (const input of inputs) {
    flatten(input, out);
  }
  return out.join(" ");
}
