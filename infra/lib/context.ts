export function contextFlag(value: unknown, fallback = false): boolean {
  if (value === undefined || value === null || value === "") return fallback;
  return String(value).trim().toLowerCase() === "true";
}
