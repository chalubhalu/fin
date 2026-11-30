import { startVitest } from 'vitest/node';

const ctx = await startVitest('test', [], {
  run: true,
  config: false,
  environment: 'jsdom',
  globals: true,
  setupFiles: ['./src/test/setup.ts'],
  css: false,
});

const failed = ctx?.state.getCountOfFailedTests() ?? 1;
await ctx?.close();
process.exit(failed > 0 ? 1 : 0);
