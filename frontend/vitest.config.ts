// Unit tests of the plain TypeScript modules: no Vue, no Quasar, no browser
import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    include: ['src/**/*.spec.ts'],
    environment: 'node',
  },
});
