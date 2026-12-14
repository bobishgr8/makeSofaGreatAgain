import { defineConfig, devices } from "@playwright/test";

// End-to-end tests run against the real app: the Flask API on :5000 and the
// Vite dev server on :3000. If either is already running (e.g. via dev.ps1)
// Playwright reuses it; otherwise it starts it and stops it afterwards.
//
// NOTE: backend/.env points at the LIVE Firebase project. Keep tests
// read-only unless you point the backend at the Firestore emulator.
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: "http://localhost:3000",
    trace: "on-first-retry",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: process.platform === "win32" ? ".venv\\Scripts\\python.exe run.py" : ".venv/bin/python run.py",
      cwd: "../backend",
      url: "http://localhost:5000/api/furniture",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
    {
      command: "npm run dev",
      url: "http://localhost:3000",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
  ],
});
