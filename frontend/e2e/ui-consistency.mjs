/**
 * Automated UI Consistency, Mobile/Desktop Parity & Full E2E Verification Suite
 * Runs against the live production Vite preview (http://127.0.0.1:4173) proxied to FastAPI (:8000).
 */
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const BASE_URL = process.env.E2E_BASE_URL || "http://127.0.0.1:4173";
const SCREENSHOT_DIR =
  process.env.SCREENSHOT_DIR ||
  path.resolve(process.cwd(), "test-results/screenshots");

fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });

const VIEWPORTS = [
  { name: "small-mobile-320", width: 320, height: 568, isMobile: true },
  { name: "mobile-390", width: 390, height: 844, isMobile: true },
  { name: "tablet-768", width: 768, height: 1024, isMobile: false },
  { name: "desktop-1440", width: 1440, height: 900, isMobile: false },
];

const PUBLIC_ROUTES = ["/", "/login", "/signup", "/forgot-password"];
const APP_ROUTES = [
  "/dashboard",
  "/folders",
  "/create",
  "/revise",
  "/practiced",
  "/settings",
];

function assert(cond, msg) {
  if (!cond) {
    throw new Error(`ASSERTION FAILED: ${msg}`);
  }
}

async function checkLayoutConsistency(page, route, vp, expectAppShell) {
  await page.setViewportSize({ width: vp.width, height: vp.height });
  await page.goto(`${BASE_URL}${route}`, { waitUntil: "networkidle" });
  await page.waitForTimeout(250);

  const metrics = await page.evaluate(() => {
    const docOverflow = document.documentElement.scrollWidth - document.documentElement.clientWidth;
    const vw = window.innerWidth;
    const clippedCards = [];
    for (const card of document.querySelectorAll("main section, main article, .surface-card")) {
      const r = card.getBoundingClientRect();
      if (r.width === 0) continue;
      if (r.right > vw + 1.5) {
        clippedCards.push({ tag: card.tagName, right: Math.round(r.right), vw });
      }
    }
    const h1Count = document.querySelectorAll("h1").length;
    const bodyBg = getComputedStyle(document.body).backgroundColor;
    const bodyFont = getComputedStyle(document.body).fontFamily;
    const sidebar = document.querySelector('[data-testid="desktop-sidebar"]');
    const mobileHeader = document.querySelector('[data-testid="mobile-header"]');
    const mobileNav = document.querySelector('[data-testid="mobile-bottom-nav"]');
    const isVisible = (el) => {
      if (!el) return false;
      const r = el.getBoundingClientRect();
      const s = getComputedStyle(el);
      return r.width > 0 && r.height > 0 && s.display !== "none" && s.visibility !== "hidden";
    };

    // Check interactive touch targets on main content (buttons with .touch-target)
    const smallTargets = [];
    for (const el of document.querySelectorAll(".touch-target")) {
      const r = el.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) continue;
      if (r.height < 43.5) {
        smallTargets.push({
          text: (el.textContent || "").trim().slice(0, 30),
          h: Math.round(r.height),
          w: Math.round(r.width),
        });
      }
    }

    return {
      docOverflow,
      clippedCards,
      h1Count,
      bodyBg,
      bodyFont,
      sidebarVisible: isVisible(sidebar),
      mobileHeaderVisible: isVisible(mobileHeader),
      mobileNavVisible: isVisible(mobileNav),
      smallTargets,
    };
  });

  if (metrics.docOverflow > 1) {
    throw new Error(
      `Horizontal overflow (${metrics.docOverflow}px) on ${route} @ ${vp.name} (${vp.width}px)`,
    );
  }
  if (metrics.clippedCards.length > 0) {
    throw new Error(
      `Clipped cards on ${route} @ ${vp.name}: ${JSON.stringify(metrics.clippedCards)}`,
    );
  }
  assert(
    metrics.h1Count === 1,
    `Expected exactly 1 <h1> on ${route} @ ${vp.name}, got ${metrics.h1Count}`,
  );
  if (vp.width <= 390 && metrics.smallTargets.length > 0) {
    throw new Error(
      `Small touch targets (<44px) on ${route} @ ${vp.name}: ${JSON.stringify(metrics.smallTargets)}`,
    );
  }

  if (expectAppShell) {
    if (vp.width >= 1024) {
      assert(metrics.sidebarVisible, `Desktop sidebar hidden on ${route} @ ${vp.name}`);
      assert(!metrics.mobileNavVisible, `Mobile bottom nav visible on desktop ${route}`);
    } else {
      assert(!metrics.sidebarVisible, `Desktop sidebar visible on mobile/tablet ${route} @ ${vp.name}`);
      assert(metrics.mobileHeaderVisible, `Mobile header hidden on ${route} @ ${vp.name}`);
      assert(metrics.mobileNavVisible, `Mobile bottom nav hidden on ${route} @ ${vp.name}`);
    }
  }
  return metrics;
}

async function run() {
  const browser = await chromium.launch({
    executablePath: "/usr/bin/google-chrome",
    headless: true,
    args: ["--no-sandbox", "--disable-dev-shm-usage"],
  });

  const consoleErrors = [];
  const pageErrors = [];
  const failedAssets = [];

  try {
    const context = await browser.newContext({
      viewport: { width: 1440, height: 900 },
      reducedMotion: "reduce",
    });
    const page = await context.newPage();

    page.on("console", (msg) => {
      if (msg.type() === "error") {
        const text = msg.text();
        if (!text.includes("favicon")) consoleErrors.push(text);
      }
    });
    page.on("pageerror", (err) => pageErrors.push(err.message));
    page.on("requestfailed", (req) => {
      const reason = req.failure()?.errorText || "";
      if (reason === "net::ERR_ABORTED") return; // normal during rapid SPA route navigation
      failedAssets.push(`${req.url()} (${reason})`);
    });

    // 1. Check Public Routes across all 4 viewports
    console.log("1. Checking public routes across 320 / 390 / 768 / 1440...");
    for (const route of PUBLIC_ROUTES) {
      for (const vp of VIEWPORTS) {
        await checkLayoutConsistency(page, route, vp, false);
      }
    }

    // Verify landing page SEO metadata & JSON-LD
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${BASE_URL}/`, { waitUntil: "networkidle" });
    const seo = await page.evaluate(() => ({
      title: document.title,
      desc: document.querySelector('meta[name="description"]')?.getAttribute("content") || "",
      canonical: document.querySelector('link[rel="canonical"]')?.getAttribute("href") || "",
      hasJsonLd: Boolean(document.querySelector('script[type="application/ld+json"]')),
    }));
    assert(seo.title.includes("Memoriq"), `Bad title: ${seo.title}`);
    assert(seo.desc.length > 40, `Description too short: ${seo.desc}`);
    assert(seo.hasJsonLd, "Missing WebApplication JSON-LD on landing page");
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "landing-desktop-light.png"), fullPage: true });

    await page.setViewportSize({ width: 390, height: 844 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "landing-mobile-light.png"), fullPage: true });

    // 2. Verify unauthenticated protected route guard redirects to /login
    console.log("2. Verifying auth guard redirect...");
    await page.goto(`${BASE_URL}/dashboard`, { waitUntil: "networkidle" });
    assert(page.url().includes("/login"), `Expected redirect to /login, got ${page.url()}`);

    // 3. Log in using seeded demo account
    console.log("3. Logging in with seeded demo account...");
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.getByRole("button", { name: /fill demo credentials/i }).click();
    await page.getByRole("button", { name: /^sign in$/i }).click();
    await page.waitForURL("**/dashboard", { timeout: 10000 });
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(300);

    // 4. Audit ALL protected app routes across all 4 viewports (consistency + overflow + touch targets + shell parity!)
    console.log("4. Checking all protected app routes across 320 / 390 / 768 / 1440...");
    const fontFamilies = new Set();
    for (const route of APP_ROUTES) {
      for (const vp of VIEWPORTS) {
        const m = await checkLayoutConsistency(page, route, vp, true);
        fontFamilies.add(m.bodyFont);
      }
    }
    assert(fontFamilies.size === 1, `Inconsistent body font across routes: ${[...fontFamilies].join(" | ")}`);

    // Capture key desktop + mobile screenshots (Light mode)
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${BASE_URL}/dashboard`, { waitUntil: "networkidle" });
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "dashboard-desktop-light.png"), fullPage: true });

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${BASE_URL}/dashboard`, { waitUntil: "networkidle" });
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "dashboard-mobile-light.png"), fullPage: true });

    // Open mobile folder drawer & verify it opens cleanly
    await page.getByRole("button", { name: /open folders menu/i }).click();
    await page.waitForTimeout(250);
    assert(
      await page.getByRole("dialog", { name: /folder navigation drawer/i }).isVisible(),
      "Mobile folder drawer did not open",
    );
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "mobile-folder-drawer.png") });
    await page.getByRole("button", { name: /close folders menu/i }).click();

    // 5. Toggle Dark Mode & capture desktop + mobile screenshots
    console.log("5. Verifying Dark Mode theme parity...");
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${BASE_URL}/dashboard`, { waitUntil: "networkidle" });
    await page.getByRole("button", { name: /toggle color theme/i }).first().click();
    await page.waitForTimeout(250);
    const isDark = await page.evaluate(() => document.documentElement.classList.contains("dark"));
    assert(isDark, "Dark mode class did not toggle on <html>");
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "dashboard-desktop-dark.png"), fullPage: true });

    // 6. Test Create Studio JSON Format Guide modal
    console.log("6. Checking Create Studio + JSON Format Guide...");
    await page.goto(`${BASE_URL}/create?tab=json`, { waitUntil: "networkidle" });
    await page.getByRole("button", { name: /json format & ai prompt guide/i }).click();
    await page.waitForTimeout(200);
    assert(
      await page.getByTestId("json-guide-modal").isVisible(),
      "JSON Format Guide modal failed to open",
    );
    await page.getByRole("button", { name: /close guide/i }).click();

    // 7. Full Fault-Tolerant Revision Flow + Zero Per-Card GET Audit
    console.log("7. Running Revision Session + reload resume + network cache audit...");
    const cardGetRequests = [];
    page.on("request", (req) => {
      if (req.method() === "GET" && /\/api\/v1\/questions\/[0-9a-f]{24}$/.test(req.url())) {
        cardGetRequests.push(req.url());
      }
    });

    await page.goto(`${BASE_URL}/dashboard`, { waitUntil: "networkidle" });
    await page.getByRole("button", { name: /revise all due/i }).click();
    await page.waitForURL("**/revise/**", { timeout: 10000 });
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(400);

    const activeSessionUrl = page.url();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "revise-desktop-dark.png"), fullPage: true });

    // Mobile revision screenshot
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(250);
    const revOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    assert(revOverflow <= 1, `Revision mobile horizontal overflow: ${revOverflow}px`);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "revise-mobile-dark.png"), fullPage: true });

    // Interact with active card (MCQ or Q/A)
    await page.setViewportSize({ width: 1440, height: 900 });
    const hasMcq = (await page.locator('[data-testid="mcq-card"]').count()) > 0;
    if (hasMcq) {
      await page.locator('[data-testid="mcq-option-0"]').click();
      await page.waitForTimeout(300);
      const st = await page.locator('[data-testid="mcq-card"]').getAttribute("data-state");
      if (st === "wrong_attempt") {
        await page.getByRole("button", { name: /reveal answer/i }).click();
        await page.waitForTimeout(250);
      }
    } else {
      await page.locator('[data-qa-flip-surface="true"]').click();
      await page.waitForTimeout(350);
    }

    assert(
      await page.getByTestId("srs-rating-bar").isVisible(),
      "SRS Rating Bar did not appear after revealing card",
    );
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "revise-resolved-desktop-dark.png"), fullPage: true });

    // Refresh browser mid-session -> verify exact session URL resumes cleanly!
    await page.reload({ waitUntil: "networkidle" });
    await page.waitForTimeout(400);
    assert(page.url() === activeSessionUrl, "Reload did not preserve session URL");
    assert(
      (await page.locator('[data-testid="mcq-card"], [data-testid="qa-card"]').count()) > 0,
      "Active card missing after page reload",
    );

    // Rate card to advance and verify zero per-card GETs
    const isResolvedNow = (await page.locator('[data-testid="srs-rating-bar"]').count()) > 0;
    if (isResolvedNow) {
      await page.getByTestId("srs-rate-medium").click();
      await page.waitForTimeout(500);
    }
    assert(
      cardGetRequests.length === 0,
      `Expected 0 per-card GET requests, saw ${cardGetRequests.length}: ${cardGetRequests.join(", ")}`,
    );

    // Clean up test session & toggle back to light mode
    await page.goto(`${BASE_URL}/settings`, { waitUntil: "networkidle" });
    await page.getByRole("button", { name: /^light$/i }).click();

    console.log("\n=== E2E & UI CONSISTENCY SUMMARY ===");
    console.log(`Console errors: ${consoleErrors.length}`);
    console.log(`Page errors:    ${pageErrors.length}`);
    console.log(`Failed assets:  ${failedAssets.length}`);
    console.log(`Per-card GETs:  ${cardGetRequests.length}`);
    console.log(`Screenshots:    ${SCREENSHOT_DIR}`);

    if (consoleErrors.length) console.error("CONSOLE ERRORS:", consoleErrors);
    if (pageErrors.length) console.error("PAGE ERRORS:", pageErrors);
    if (failedAssets.length) console.error("FAILED ASSETS:", failedAssets);

    assert(consoleErrors.length === 0, `Saw ${consoleErrors.length} console errors`);
    assert(pageErrors.length === 0, `Saw ${pageErrors.length} uncaught page errors`);
    assert(failedAssets.length === 0, `Saw ${failedAssets.length} failed asset requests`);

    console.log("ALL UI CONSISTENCY & E2E CHECKS PASSED!");
  } finally {
    await browser.close();
  }
}

run().catch((err) => {
  console.error(err);
  process.exit(1);
});
