import { fileURLToPath, URL } from 'node:url';
import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';
// `npm run dev` proxies /api to the FastAPI chat API on :8000 (backend/main_api.py).
// In containers, nginx performs the same proxy (frontend/nginx.conf).
export default defineConfig({
    base: process.env.VITE_BASE_PATH || '/',
    plugins: [vue()],
    server: {
        proxy: {
            '/api': {
                target: process.env.VITE_DEV_API_TARGET || 'http://127.0.0.1:8000',
                changeOrigin: true,
                secure: false,
            },
        },
    },
    resolve: {
        alias: {
            '@': fileURLToPath(new URL('./src', import.meta.url)),
        },
    },
});
