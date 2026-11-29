import type { NextConfig } from 'next';

const config: NextConfig = {
  output: 'standalone',
  agentRules: false,
  distDir: process.env.AGENTFLOW_NEXT_DIST_DIR ?? '.next',
  poweredByHeader: false,
  devIndicators: false,
  async rewrites() {
    const api = process.env.AGENTFLOW_API_URL ?? 'http://127.0.0.1:8000';
    return [{ source: '/api/:path*', destination: `${api}/:path*` }];
  },
  async headers() {
    const scripts = process.env.NODE_ENV === 'production' ? '' : " 'unsafe-eval'";
    return [{ source: '/:path*', headers: [
      { key: 'Content-Security-Policy', value: `default-src 'self'; script-src 'self' 'unsafe-inline'${scripts}; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'` },
      { key: 'Referrer-Policy', value: 'no-referrer' },
      { key: 'X-Content-Type-Options', value: 'nosniff' },
    ] }];
  },
};

export default config;
