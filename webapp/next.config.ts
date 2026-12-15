import type { NextConfig } from 'next';

// A build draws a new build ID unless EEG_WEB_BUILD_ID names one (null keeps vinext's random one). With it and
// NEXT_DEPLOYMENT_ID (read by vinext for the RSC compatibility ID) two builds of one tree are the same bytes, which
// the comparison of the bundle with and without the example plugins needs (plan 0006, slice 12;
// scripts/plugin_examples.py bundle).
const nextConfig: NextConfig = {
  output: 'export',
  generateBuildId: async () => process.env.EEG_WEB_BUILD_ID?.trim() || null,
};

export default nextConfig;
