/// <reference types="vitest" />
import { defineConfig } from 'vite';

export default defineConfig({
  test: {
    include: ['../tests/viewer/**/*.{test,spec}.ts', 'src/**/*.{test,spec}.ts'],
    globals: true,
  },
});
