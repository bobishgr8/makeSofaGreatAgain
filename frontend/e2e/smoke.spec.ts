import { expect, test } from "@playwright/test";

// Read-only smoke tests: they only load pages and never write data,
// so they are safe to run against the live Firebase project.

test("landing page loads with guest navigation", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const nav = page.getByRole("navigation", { name: "Main" });
  for (const label of ["Furniture", "Wishlist", "Donate", "Help"]) {
    await expect(nav.getByRole("link", { name: label })).toBeVisible();
  }
  await expect(page.getByRole("link", { name: "Log in" })).toBeVisible();
});

test("furniture list loads", async ({ page }) => {
  await page.goto("/furniture");
  await expect(page.getByRole("heading", { name: "Available furniture." })).toBeVisible();
});

test("wishlist loads without an error", async ({ page }) => {
  await page.goto("/wishlist");
  await expect(page.getByRole("heading", { name: "Wishlist." })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Something went wrong." })).toHaveCount(0);
});

test("help page loads", async ({ page }) => {
  await page.goto("/help");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});

test("login page shows the sign-in form", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Welcome back." })).toBeVisible();
  await expect(page.getByLabel("Email")).toBeVisible();
  await expect(page.getByLabel("Password")).toBeVisible();
});

for (const path of ["/donate", "/donor", "/workspace", "/admin", "/profile"]) {
  test(`guest visiting ${path} is sent to login`, async ({ page }) => {
    await page.goto(path);
    await expect(page).toHaveURL(/\/login$/);
  });
}

test("unknown routes redirect home", async ({ page }) => {
  await page.goto("/does-not-exist");
  await expect(page).toHaveURL(/\/$/);
});
