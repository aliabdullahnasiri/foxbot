import { defineConfig } from "vite";

export default defineConfig({
  base: "/analytics/",
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
