import type { NextConfig } from "next";
import { runtimeIdentity } from "./lib/runtime";

runtimeIdentity();
if (process.env.VERCEL_ENV === "production") {
  throw new Error("Vercel production deployment is outside Phase 1");
}

const config: NextConfig = {
  poweredByHeader: false,
  reactStrictMode: true,
};

export default config;
