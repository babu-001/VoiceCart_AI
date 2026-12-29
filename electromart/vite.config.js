import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import process from 'node:process';

const apiTarget = process.env.ELECTROMART_API_TARGET || 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    proxy: {
      '/api': apiTarget,
      '/health': apiTarget,
      '/uploads': apiTarget,
    }
  }
});
