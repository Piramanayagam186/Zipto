import { defineConfig } from "vite";
const proxy = { "/api": "http://127.0.0.1:8000" };
export default defineConfig({
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            { name: "render", test: /[\\/]zrender[\\/]/ },
            { name: "charts", test: /[\\/]echarts[\\/]/ },
          ],
        },
      },
    },
  },
  server: { proxy },
  preview: { proxy },
});
