import { defineConfig } from 'vite';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  resolve: {
    alias: {
      '@sparkjsdev/spark': path.resolve(__dirname, 'node_modules/@sparkjsdev/spark'),
    },
  },
  test: {
    include: ['../tests/viewer/**/*.{test,spec}.ts', 'src/**/*.{test,spec}.ts'],
    globals: true,
    server: {
      deps: {
        inline: ['@sparkjsdev/spark'],
      },
    },
  },
});
