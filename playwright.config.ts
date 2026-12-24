import { existsSync } from "node:fs";
import { defineConfig } from "@playwright/test";

const preview = process.env.npm_lifecycle_event === "test:preview";
const port = preview ? 4189 : 5173;
const baseURL = process.env.ASCEND_BASE_URL ?? "http://127.0.0.1:" + port;
const localChrome =
  process.platform === "win32" &&
  existsSync("C:/Program Files/Google/Chrome/Application/chrome.exe");

export default defineConfig({
  testDir: "tests",
  timeout: 45000,
  workers: 2,
  reporter: "list",
  use: {
    baseURL,
    channel: process.env.ASCEND_BROWSER ?? (localChrome ? "chrome" : undefined),
    viewport: { width: 1440, height: 1080 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer:
    process.env.ASCEND_BASE_URL ||
    process.env.npm_lifecycle_event === "test:unit"
      ? undefined
      : {
          command: `npm run ${preview ? "preview" : "dev"} -- --host 127.0.0.1 --port ${port} --strictPort`,
          url: baseURL,
          reuseExistingServer: !preview && !process.env.CI,
        },
});
