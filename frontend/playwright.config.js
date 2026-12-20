import {defineConfig} from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  globalTimeout: 600_000,
});
