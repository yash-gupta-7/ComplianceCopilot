import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Next.js re-generates AGENTS.md/CLAUDE.md on `next dev` by default; not needed
  // for this repo (already reviewed the bundled v16 docs during setup).
  agentRules: false,
};

export default nextConfig;
