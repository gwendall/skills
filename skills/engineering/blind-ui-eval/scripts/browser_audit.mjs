#!/usr/bin/env node
/**
 * Portable Playwright multi-surface rendered-DOM ergonomics auditor.
 *
 * Requires `playwright` resolvable via NODE_PATH or local node_modules.
 * Supports: web-desktop, web-mobile, watch, tv, spatial.
 * Never uses `data-testid` selectors; inspects rendered geometry, focus, console, and network.
 */

import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);

function parseArgs(argv) {
  const out = {
    url: "",
    surfaces: ["web-desktop", "web-mobile"],
    routes: ["/"],
    outFile: "",
    screenshotsDir: "",
    timeoutMs: 25000,
    browser: "chromium",
  };
  for (let i = 2; i < argv.length; i += 1) {
    const arg = argv[i];
    const next = argv[i + 1];
    if (arg === "--url" && next) { out.url = next.replace(/\/$/, ""); i += 1; }
    else if (arg === "--surfaces" && next) { out.surfaces = next.split(",").map((s) => s.trim()).filter(Boolean); i += 1; }
    else if (arg === "--routes" && next) { out.routes = next.split(",").map((s) => s.trim()).filter(Boolean); i += 1; }
    else if (arg === "--out" && next) { out.outFile = next; i += 1; }
    else if (arg === "--screenshots-dir" && next) { out.screenshotsDir = next; i += 1; }
    else if (arg === "--timeout-ms" && next) { out.timeoutMs = Number(next) || 25000; i += 1; }
    else if (arg === "--browser" && next) { out.browser = next; i += 1; }
  }
  return out;
}

const SURFACE_MATRIX = {
  "web-desktop": [
    { name: "desktop-1440", width: 1440, height: 900, isMobile: false, hasTouch: false, minTarget: 24, minInputFont: 14 },
    { name: "laptop-1280", width: 1280, height: 720, isMobile: false, hasTouch: false, minTarget: 24, minInputFont: 14 },
  ],
  "web-mobile": [
    { name: "mobile-390", width: 390, height: 844, isMobile: true, hasTouch: true, deviceScaleFactor: 3, minTarget: 44, minInputFont: 16 },
    { name: "mobile-360", width: 360, height: 800, isMobile: true, hasTouch: true, deviceScaleFactor: 2, minTarget: 44, minInputFont: 16 },
    { name: "mobile-landscape", width: 844, height: 390, isMobile: true, hasTouch: true, deviceScaleFactor: 3, minTarget: 44, minInputFont: 16 },
  ],
  watch: [
    { name: "watchos-rect", width: 205, height: 251, isMobile: true, hasTouch: true, deviceScaleFactor: 2, minTarget: 44, minInputFont: 14, mask: "rect" },
    { name: "wearos-circle", width: 227, height: 227, isMobile: true, hasTouch: true, deviceScaleFactor: 2, minTarget: 44, minInputFont: 14, mask: "circle" },
  ],
  tv: [
    { name: "tv-1080p", width: 1920, height: 1080, isMobile: false, hasTouch: false, minTarget: 64, minInputFont: 24, minBodyFont: 24, overscanX: 96, overscanY: 54 },
  ],
  spatial: [
    { name: "spatial-window", width: 1280, height: 720, isMobile: false, hasTouch: false, deviceScaleFactor: 2, minTarget: 60, minSpacing: 16, minInputFont: 18 },
  ],
};

async function auditViewport(browser, baseUrl, route, surface, vp, opts) {
  const context = await browser.newContext({
    viewport: { width: vp.width, height: vp.height },
    isMobile: vp.isMobile ?? false,
    hasTouch: vp.hasTouch ?? false,
    deviceScaleFactor: vp.deviceScaleFactor ?? 1,
    userAgent: vp.isMobile
      ? "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
      : undefined,
  });

  const page = await context.newPage();
  const consoleErrors = [];
  const pageErrors = [];
  const failedRequests = [];

  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text().slice(0, 300));
  });
  page.on("pageerror", (err) => {
    pageErrors.push(String(err).slice(0, 300));
  });
  page.on("response", (res) => {
    const status = res.status();
    if (status >= 400) {
      failedRequests.push({ url: res.url(), status });
    }
  });
  page.on("requestfailed", (req) => {
    const reason = req.failure()?.errorText || "failed";
    if (!reason.includes("ERR_ABORTED")) {
      failedRequests.push({ url: req.url(), status: 0, reason });
    }
  });

  const targetUrl = route === "/" ? `${baseUrl}/` : `${baseUrl}/${route.replace(/^\//, "")}`;
  let navStatus = 0;
  let navError = null;
  const t0 = Date.now();
  try {
    const resp = await page.goto(targetUrl, { waitUntil: "networkidle", timeout: opts.timeoutMs });
    navStatus = resp?.status() ?? 0;
  } catch (err) {
    try {
      const resp = await page.goto(targetUrl, { waitUntil: "domcontentloaded", timeout: opts.timeoutMs });
      navStatus = resp?.status() ?? 0;
    } catch (err2) {
      navError = String(err2).slice(0, 240);
    }
  }
  await page.waitForTimeout(400);
  const loadMs = Date.now() - t0;

  let metrics = null;
  let keyboardAudit = null;
  if (!navError) {
    metrics = await page.evaluate((cfg) => {
      const innerWidth = window.innerWidth;
      const innerHeight = window.innerHeight;
      const scrollWidth = Math.max(document.documentElement.scrollWidth, document.body?.scrollWidth ?? 0);
      const overflowX = Math.max(0, scrollWidth - innerWidth);

      const isVisible = (el) => {
        const style = window.getComputedStyle(el);
        if (style.display === "none" || style.visibility === "hidden" || Number(style.opacity) === 0) return false;
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
      };

      const interactive = [...document.querySelectorAll('a[href], button, input:not([type="hidden"]), select, textarea, [role="button"], [tabindex]:not([tabindex="-1"])')].filter(isVisible);
      const smallTargets = [];
      const tinyInputs = [];
      const unlabeledControls = [];
      const overscanClips = [];
      const bezelClips = [];
      const crowdedPairs = [];

      const rects = [];
      for (const el of interactive) {
        const rect = el.getBoundingClientRect();
        const style = window.getComputedStyle(el);
        const tag = el.tagName.toLowerCase();
        const text = (el.getAttribute("aria-label") || el.getAttribute("title") || el.innerText || el.getAttribute("placeholder") || "").trim().replace(/\s+/g, " ").slice(0, 60);

        if ((tag === "button" || el.getAttribute("role") === "button") && !text) {
          unlabeledControls.push({ tag, width: Math.round(rect.width), height: Math.round(rect.height) });
        }

        // Only evaluate target size on primary controls (buttons/inputs/role=button) or touch/spatial/watch surfaces.
        const isPrimaryControl = tag === "button" || tag === "input" || tag === "select" || tag === "textarea" || el.getAttribute("role") === "button";
        if (isPrimaryControl && (rect.width < cfg.minTarget || rect.height < cfg.minTarget)) {
          smallTargets.push({ tag, text: text || "(unlabeled)", width: Math.round(rect.width), height: Math.round(rect.height) });
        }

        if (tag === "input" || tag === "textarea" || tag === "select") {
          const fontSize = parseFloat(style.fontSize || "16");
          if (fontSize < cfg.minInputFont) {
            tinyInputs.push({ tag, type: el.getAttribute("type") || tag, fontSize: Math.round(fontSize * 10) / 10, placeholder: text });
          }
        }

        // TV 5% overscan safe-area check on visible above-the-fold controls.
        if (cfg.overscanX && rect.top >= 0 && rect.bottom <= innerHeight) {
          if (rect.left < cfg.overscanX || rect.right > innerWidth - cfg.overscanX || rect.top < cfg.overscanY || rect.bottom > innerHeight - cfg.overscanY) {
            overscanClips.push({ tag, text: text || "(unlabeled)", left: Math.round(rect.left), top: Math.round(rect.top) });
          }
        }

        // Circular watch bezel clipping check on visible above-the-fold controls.
        if (cfg.mask === "circle" && rect.top >= 0 && rect.bottom <= innerHeight) {
          const cx = innerWidth / 2;
          const cy = innerHeight / 2;
          const r = Math.min(innerWidth, innerHeight) / 2;
          const corners = [
            [rect.left, rect.top],
            [rect.right, rect.top],
            [rect.left, rect.bottom],
            [rect.right, rect.bottom],
          ];
          const clipped = corners.some(([x, y]) => Math.hypot(x - cx, y - cy) > r + 1);
          if (clipped) {
            bezelClips.push({ tag, text: text || "(unlabeled)", left: Math.round(rect.left), top: Math.round(rect.top) });
          }
        }

        if (cfg.minSpacing && isPrimaryControl && rect.top >= 0 && rect.bottom <= innerHeight) {
          rects.push({ tag, text, rect });
        }
      }

      // Check inter-target spacing for spatial / touch surfaces
      if (cfg.minSpacing && rects.length > 1) {
        for (let i = 0; i < Math.min(rects.length, 40); i += 1) {
          for (let j = i + 1; j < Math.min(rects.length, 40); j += 1) {
            const a = rects[i].rect;
            const b = rects[j].rect;
            const dx = Math.max(0, Math.max(a.left - b.right, b.left - a.right));
            const dy = Math.max(0, Math.max(a.top - b.bottom, b.top - a.bottom));
            const gap = Math.hypot(dx, dy);
            if (gap > 0 && gap < cfg.minSpacing) {
              crowdedPairs.push({ a: rects[i].text, b: rects[j].text, gapPx: Math.round(gap) });
              if (crowdedPairs.length >= 10) break;
            }
          }
          if (crowdedPairs.length >= 10) break;
        }
      }

      // Body font size check (important for TV 10-foot UI)
      const bodyFontSize = parseFloat(window.getComputedStyle(document.body).fontSize || "16");

      // Overflowing elements sample if overflowX > 0
      const overflowingElements = [];
      if (overflowX > 0) {
        for (const el of document.querySelectorAll("*")) {
          const rect = el.getBoundingClientRect();
          if (rect.right > innerWidth + 2 && rect.width > 0 && rect.height > 0) {
            overflowingElements.push({
              tag: el.tagName.toLowerCase(),
              right: Math.round(rect.right),
              width: Math.round(rect.width),
              text: (el.innerText || "").trim().replace(/\s+/g, " ").slice(0, 50),
            });
            if (overflowingElements.length >= 8) break;
          }
        }
      }

      return {
        title: document.title,
        htmlLang: document.documentElement.getAttribute("lang") || null,
        innerWidth,
        innerHeight,
        scrollWidth,
        overflowX,
        bodyFontSize: Math.round(bodyFontSize * 10) / 10,
        interactiveCount: interactive.length,
        smallTargets: smallTargets.slice(0, 15),
        smallTargetsTotal: smallTargets.length,
        tinyInputs: tinyInputs.slice(0, 10),
        unlabeledControls: unlabeledControls.slice(0, 10),
        overscanClips: overscanClips.slice(0, 10),
        bezelClips: bezelClips.slice(0, 10),
        crowdedPairs,
        overflowingElements,
      };
    }, vp);

    // Keyboard / D-pad Tab traversal check on desktop & TV surfaces
    if (surface === "web-desktop" || surface === "tv") {
      const visited = [];
      let invisibleFocusCount = 0;
      for (let step = 0; step < 12; step += 1) {
        await page.keyboard.press("Tab");
        const focused = await page.evaluate(() => {
          const el = document.activeElement;
          if (!el || el === document.body) return null;
          const style = window.getComputedStyle(el);
          const outlineW = parseFloat(style.outlineWidth || "0");
          const hasRing = (outlineW > 0 && style.outlineStyle !== "none") || (style.boxShadow && style.boxShadow !== "none");
          return {
            tag: el.tagName.toLowerCase(),
            text: (el.getAttribute("aria-label") || el.innerText || "").trim().slice(0, 40),
            hasVisibleFocus: Boolean(hasRing),
          };
        });
        if (!focused) break;
        visited.push(focused);
        if (!focused.hasVisibleFocus) invisibleFocusCount += 1;
      }
      keyboardAudit = { stepsVisited: visited.length, invisibleFocusCount, sample: visited.slice(0, 6) };
    }

    if (opts.screenshotsDir) {
      fs.mkdirSync(opts.screenshotsDir, { recursive: true });
      const safeRoute = route === "/" ? "root" : route.replace(/[^a-z0-9]+/gi, "_").replace(/^_|_$/g, "");
      const shotPath = path.join(opts.screenshotsDir, `${surface}_${vp.name}_${safeRoute}.png`);
      await page.screenshot({ path: shotPath, fullPage: false }).catch(() => {});
    }
  }

  await context.close();

  // Translate DOM measurements into structured issues
  const issues = [];
  if (navError || navStatus >= 400 || navStatus === 0) {
    issues.push({
      code: "NAV_ERROR",
      severity: route === "/" ? "P0" : "P1",
      surface,
      viewport: vp.name,
      route,
      message: `Navigation to ${route} (${vp.name}) failed: status=${navStatus} ${navError || ""}`.trim(),
      recommendation: "Ensure route renders cleanly without HTTP errors or timeouts.",
    });
  }
  if (pageErrors.length > 0) {
    issues.push({
      code: "UNCAUGHT_PAGE_ERROR",
      severity: "P1",
      surface,
      viewport: vp.name,
      route,
      message: `${pageErrors.length} uncaught runtime error(s) on ${route} (${vp.name}): ${pageErrors[0]}`,
      recommendation: "Fix uncaught client exceptions so the UI never crashes or leaves broken state.",
    });
  }
  if (consoleErrors.length > 0) {
    issues.push({
      code: "CONSOLE_ERROR",
      severity: "P2",
      surface,
      viewport: vp.name,
      route,
      message: `${consoleErrors.length} browser console error(s) on ${route} (${vp.name}): ${consoleErrors[0]}`,
      recommendation: "Eliminate console errors on normal page loads.",
    });
  }
  if (failedRequests.length > 0) {
    const worst5xx = failedRequests.some((r) => r.status >= 500);
    issues.push({
      code: "FAILED_NETWORK_REQUESTS",
      severity: worst5xx ? "P1" : "P2",
      surface,
      viewport: vp.name,
      route,
      message: `${failedRequests.length} failed network request(s) on ${route} (${vp.name}), e.g. HTTP ${failedRequests[0].status} ${failedRequests[0].url}`,
      recommendation: "Fix broken asset or API requests on page load.",
    });
  }
  if (metrics) {
    if (metrics.overflowX > 2) {
      issues.push({
        code: "HORIZONTAL_OVERFLOW",
        severity: surface === "web-mobile" || surface === "watch" ? "P1" : "P2",
        surface,
        viewport: vp.name,
        route,
        message: `Horizontal overflow of ${metrics.overflowX}px at ${vp.width}x${vp.height} (${vp.name}) on ${route}.`,
        recommendation: "Constrain wide tables/code blocks/containers within viewport width or wrap in overflow-x-auto.",
      });
    }
    if (metrics.tinyInputs.length > 0 && surface === "web-mobile") {
      issues.push({
        code: "IOS_INPUT_AUTOZOOM",
        severity: "P1",
        surface,
        viewport: vp.name,
        route,
        message: `${metrics.tinyInputs.length} input(s) on ${route} (${vp.name}) have font-size < 16px (triggers iOS Safari auto-zoom).`,
        recommendation: "Set font-size >= 16px on mobile form inputs, textareas, and selects.",
      });
    }
    if (metrics.smallTargetsTotal > 0 && (surface === "web-mobile" || surface === "watch" || surface === "spatial")) {
      issues.push({
        code: "UNDERSIZED_TARGETS",
        severity: surface === "spatial" || surface === "watch" ? "P1" : "P2",
        surface,
        viewport: vp.name,
        route,
        message: `${metrics.smallTargetsTotal} control(s) on ${route} (${vp.name}) are smaller than ${vp.minTarget}px minimum.`,
        recommendation: `Ensure primary interactive controls meet >= ${vp.minTarget}x${vp.minTarget}px hit-area on ${surface}.`,
      });
    }
    if (metrics.unlabeledControls.length > 0) {
      issues.push({
        code: "UNLABELED_BUTTON_DOM",
        severity: "P1",
        surface,
        viewport: vp.name,
        route,
        message: `${metrics.unlabeledControls.length} visible button(s) on ${route} (${vp.name}) lack accessible name/text.`,
        recommendation: "Add aria-label or visible text to every icon/action button.",
      });
    }
    if (metrics.overscanClips.length > 0 && surface === "tv") {
      issues.push({
        code: "TV_OVERSCAN_CLIP",
        severity: "P1",
        surface,
        viewport: vp.name,
        route,
        message: `${metrics.overscanClips.length} above-the-fold control(s) sit outside the 5% TV overscan safe area (${vp.overscanX}x${vp.overscanY}px).`,
        recommendation: "Keep TV navigation and primary controls inside the inner 90% title-safe rectangle.",
      });
    }
    if (vp.minBodyFont && metrics.bodyFontSize < vp.minBodyFont && surface === "tv") {
      issues.push({
        code: "TV_SMALL_TYPOGRAPHY",
        severity: "P1",
        surface,
        viewport: vp.name,
        route,
        message: `Body font size is ${metrics.bodyFontSize}px on ${route} (${vp.name}), below the ${vp.minBodyFont}px 10-foot readability floor.`,
        recommendation: "Use >= 24px body text and >= 32px headings for living-room TV viewing distances.",
      });
    }
    if (metrics.bezelClips.length > 0 && surface === "watch") {
      issues.push({
        code: "WATCH_BEZEL_CLIP",
        severity: "P1",
        surface,
        viewport: vp.name,
        route,
        message: `${metrics.bezelClips.length} control(s) are clipped by the circular watch bezel on ${route} (${vp.name}).`,
        recommendation: "Inset interactive controls inside the circular safe zone for round smartwatches.",
      });
    }
    if (metrics.crowdedPairs.length > 0 && surface === "spatial") {
      issues.push({
        code: "SPATIAL_CROWDED_TARGETS",
        severity: "P1",
        surface,
        viewport: vp.name,
        route,
        message: `${metrics.crowdedPairs.length} adjacent control pair(s) have < ${vp.minSpacing}px spacing on ${route} (gaze mis-pinch risk).`,
        recommendation: "Maintain >= 16pt spacing between interactive targets on eye-gaze spatial interfaces.",
      });
    }
  }
  if (keyboardAudit && keyboardAudit.stepsVisited > 0 && keyboardAudit.invisibleFocusCount === keyboardAudit.stepsVisited) {
    issues.push({
      code: "INVISIBLE_FOCUS_RING",
      severity: surface === "tv" ? "P0" : "P1",
      surface,
      viewport: vp.name,
      route,
      message: `None of the ${keyboardAudit.stepsVisited} Tab-focused controls on ${route} (${vp.name}) showed a visible outline or box-shadow focus indicator.`,
      recommendation: "Provide clear :focus-visible outline/ring styling on all interactive elements.",
    });
  }

  return {
    surface,
    viewport: vp.name,
    route,
    url: targetUrl,
    status: navStatus,
    loadMs,
    consoleErrors,
    pageErrors,
    failedRequests: failedRequests.slice(0, 15),
    metrics,
    keyboardAudit,
    issues,
  };
}

async function main() {
  const opts = parseArgs(process.argv);
  if (!opts.url || !opts.outFile) {
    console.error("Usage: browser_audit.mjs --url <baseUrl> --out <file.json> [--surfaces web-desktop,web-mobile] [--routes /,/pricing] [--screenshots-dir <dir>]");
    process.exit(2);
  }

  let playwright;
  try {
    playwright = require("playwright");
  } catch (err) {
    console.error("Could not load 'playwright'. Install playwright or set NODE_PATH to a node_modules containing playwright.");
    process.exit(1);
  }

  const launcher = playwright[opts.browser] || playwright.chromium;
  const browser = await launcher.launch({ headless: true });

  const checks = [];
  const allIssues = [];
  try {
    for (const surface of opts.surfaces) {
      const viewports = SURFACE_MATRIX[surface];
      if (!viewports) continue;
      for (const route of opts.routes) {
        for (const vp of viewports) {
          const res = await auditViewport(browser, opts.url, route, surface, vp, opts);
          checks.push(res);
          allIssues.push(...res.issues);
        }
      }
    }
  } finally {
    await browser.close();
  }

  // Deduplicate identical (code, surface, route) issues while preserving viewport context
  const seen = new Set();
  const dedupedIssues = [];
  for (const issue of allIssues) {
    const key = `${issue.code}|${issue.surface}|${issue.route}|${issue.viewport}`;
    if (seen.has(key)) continue;
    seen.add(key);
    dedupedIssues.push(issue);
  }

  const payload = {
    tool: "blind-ui-eval/browser_audit",
    url: opts.url,
    browser: opts.browser,
    surfaces: opts.surfaces,
    routes: opts.routes,
    checks,
    issues: dedupedIssues,
    counts: {
      checks_executed: checks.length,
      issues_total: dedupedIssues.length,
      p0: dedupedIssues.filter((i) => i.severity === "P0").length,
      p1: dedupedIssues.filter((i) => i.severity === "P1").length,
      p2: dedupedIssues.filter((i) => i.severity === "P2").length,
    },
  };

  fs.mkdirSync(path.dirname(opts.outFile), { recursive: true });
  fs.writeFileSync(opts.outFile, JSON.stringify(payload, null, 2) + "\n", "utf-8");
  console.log(JSON.stringify({ ok: true, out: opts.outFile, counts: payload.counts }));
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
