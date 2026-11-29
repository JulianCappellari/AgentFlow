import { defineConfig } from '@playwright/test';
import { resolve } from 'node:path';

const root = process.env.AGENTFLOW_TEST_ROOT;
const baseURL = process.env.PUBLIC_ORIGIN ?? 'http://127.0.0.1:3100';
const win = process.platform === 'win32';

export default defineConfig({
  testDir: './e2e',
  outputDir: './test-results',
  workers: 1,
  timeout: 60_000,
  reporter: 'list',
  use: {
    baseURL,
    browserName: 'chromium',
    channel: win ? 'msedge' : undefined,
    trace: 'retain-on-failure',
  },
  webServer: root ? {
    command: win ? '.venv\\Scripts\\python.exe scripts/start-local.py' : '.venv/bin/python scripts/start-local.py',
    cwd: resolve(root),
    url: `${baseURL}/api/health`,
    reuseExistingServer: false,
    timeout: 120_000,
  } : undefined,
});
