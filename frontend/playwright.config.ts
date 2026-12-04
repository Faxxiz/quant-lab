import { defineConfig, devices } from "@playwright/test";

const databasePath = process.env.QUANT_LAB_E2E_DATABASE_PATH;
if (!databasePath) {
  throw new Error(
    "Run E2E through the root `pnpm e2e` command to create an isolated database.",
  );
}

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: 0,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:4173",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: "bash ../scripts/e2e-servers.sh",
    reuseExistingServer: false,
    timeout: 30_000,
    env: {
      QUANT_LAB_E2E_DATABASE_PATH: databasePath,
      QUANT_LAB_DATABASE_PATH: databasePath,
    },
    wait: { stdout: /ready in/ },
  },
});
