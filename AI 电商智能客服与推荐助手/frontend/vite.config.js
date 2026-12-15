import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// 按需引入：AntD 5 ESM 天然树摇，build.treeshake 剔除未用组件（首屏不含未用组件）。
export default defineConfig({
  plugins: [react()],
  build: {
    treeshake: true,
    rollupOptions: {
      output: {
        manualChunks: {
          'react-vendor': ['react', 'react-dom'],
          'antd-vendor': ['antd'],
        },
      },
    },
  },
});
