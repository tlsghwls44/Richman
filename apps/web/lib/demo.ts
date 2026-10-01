/** Server environment only. Never expose activation or private API configuration to clients. */
export function isSyntheticDemo(env: Record<string, string | undefined> = process.env): boolean {
  return env.RICHMAN_DEMO_MODE === "synthetic" || env.VERCEL_ENV === "preview";
}
