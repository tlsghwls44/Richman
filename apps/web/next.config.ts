import type { NextConfig } from "next";
import { runtimeIdentity } from "./lib/runtime";
import { isSyntheticDemo } from "./lib/demo";

runtimeIdentity();
if (process.env.VERCEL_ENV === "production" && !isSyntheticDemo()) {
  throw new Error("Production requires explicit frontend-only RICHMAN_DEMO_MODE=synthetic");
}

const config: NextConfig = {
  poweredByHeader: false,
  reactStrictMode: true,
};

export default config;
