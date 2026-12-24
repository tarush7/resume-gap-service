import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { readFileSync } from "node:fs";

export default defineConfig({
  server: { host: "127.0.0.1" },
  plugins: [
    react(),
    {
      name: "ascend-asset-notices",
      apply: "build",
      generateBundle() {
        const assets = [
          "echarts/NOTICE",
          "@fontsource-variable/inter/LICENSE",
          "@fontsource-variable/manrope/LICENSE",
        ];
        this.emitFile({
          type: "asset",
          fileName: "asset-notices.txt",
          source: assets
            .map(
              (path) =>
                path + "\n" + readFileSync("node_modules/" + path, "utf8"),
            )
            .join("\n"),
        });
      },
    },
  ],
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            { name: "zrender", test: /[\\/]node_modules[\\/]zrender[\\/]/ },
          ],
        },
      },
    },
    license: { fileName: "third-party-licenses.txt" },
  },
});
