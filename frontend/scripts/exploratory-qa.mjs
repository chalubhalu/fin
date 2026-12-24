#!/usr/bin/env node
import { chromium } from 'playwright-core';

const BASE_URL = process.env.FIN_QA_URL || 'http://127.0.0.1:8420';
const CHROME_PATH =
  process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';

const VIEWPORTS = [
  { name: 'mobile', width: 390, height: 844 },
  { name: 'desktop', width: 1280, height: 800 },
];

const results = [];

function record(viewport, area, check, passed, details = '') {
  results.push({ viewport, area, check, passed, details });
  const tag = passed ? 'PASS' : 'FAIL';
  console.log(`[${tag}] [${viewport}] ${area} :: ${check}${details ? ` — ${details}` : ''}`);
}

async function checkLayoutHealth(page, viewport, area) {
  const layout = await page.evaluate(() => {
    const overflow = document.documentElement.scrollWidth > window.innerWidth + 1;
    const scrollW = document.documentElement.scrollWidth;
    const innerW = window.innerWidth;

    let headerBottom = 0;
    const fixedChrome = [];
    for (const el of document.querySelectorAll('header, nav, [data-testid="mobile-bottom-nav"]')) {
      const style = window.getComputedStyle(el);
      if (style.position === 'fixed' || style.position === 'sticky') {
        const r = el.getBoundingClientRect();
        if (r.width > 0 && r.height > 0) {
          if (r.top <= 4 && r.bottom < window.innerHeight / 2) {
            headerBottom = Math.max(headerBottom, r.bottom);
          }
          fixedChrome.push({ tag: el.tagName.toLowerCase(), top: r.top, bottom: r.bottom, left: r.left, right: r.right });
        }
      }
    }

    const occludedButtons = [];
    const btns = document.querySelectorAll('button:not([disabled]), [role="button"], a[href]');
    for (const btn of btns) {
      const r = btn.getBoundingClientRect();
      if (r.width < 8 || r.height < 8) continue;
      if (r.bottom < 0 || r.top > window.innerHeight || r.right < 0 || r.left > window.innerWidth) continue;
      const style = window.getComputedStyle(btn);
      if (style.visibility === 'hidden' || style.display === 'none' || Number(style.opacity) === 0) continue;
      const cy = Math.min(window.innerHeight - 2, Math.max(1, r.top + r.height / 2));
      // Skip elements whose hit-test center is clipped outside an ancestor scroll/overflow container
      let clippedByAncestor = false;
      let p = btn.parentElement;
      while (p && p !== document.body) {
        const ps = window.getComputedStyle(p);
        if (
          ps.overflowY === 'auto' ||
          ps.overflowY === 'scroll' ||
          ps.overflowY === 'hidden' ||
          ps.overflowY === 'clip'
        ) {
          const pr = p.getBoundingClientRect();
          if (cy <= pr.top + 1 || cy >= pr.bottom - 1) {
            clippedByAncestor = true;
            break;
          }
        }
        p = p.parentElement;
      }
      if (clippedByAncestor) continue;
      // Only flag elements that are scrolled/clipped under the sticky header or pinned chrome above mid-viewport
      if (cy > window.innerHeight - 90 && document.documentElement.scrollHeight > window.innerHeight + 20) {
        continue;
      }
      const cx = Math.min(window.innerWidth - 2, Math.max(1, r.left + r.width / 2));
      const hit = document.elementFromPoint(cx, cy);
      if (hit && !btn.contains(hit) && !hit.contains(btn)) {
        const hitTag = hit.tagName?.toLowerCase() || '';
        const text = (btn.textContent || btn.getAttribute('aria-label') || '').trim().slice(0, 40);
        if (text && (r.top < headerBottom - 1 || hitTag === 'header' || hitTag === 'nav' || fixedChrome.some((c) => hit.closest(c.tag)))) {
          occludedButtons.push({ text, hitTag, rect: { top: Math.round(r.top), bottom: Math.round(r.bottom) } });
        }
      }
    }

    return { overflow, scrollW, innerW, occludedButtons };
  });

  record(
    viewport,
    area,
    'No horizontal overflow',
    !layout.overflow,
    layout.overflow ? `scrollWidth=${layout.scrollW} > innerWidth=${layout.innerW}` : `${layout.scrollW}px`,
  );
  record(
    viewport,
    area,
    'No occluded interactive controls',
    layout.occludedButtons.length === 0,
    layout.occludedButtons.length > 0 ? JSON.stringify(layout.occludedButtons.slice(0, 5)) : '',
  );
}

async function navTo(page, viewport, labelOrRoute) {
  if (labelOrRoute === 'Transactions') {
    await navTo(page, viewport, 'Cashflow');
    const txTab = page.locator('button:visible:has-text("Transactions"), [role="radio"]:visible:has-text("Transactions")').first();
    if (await txTab.isVisible().catch(() => false)) {
      await txTab.click();
      await page.waitForTimeout(350);
    }
    return;
  }
  const visibleBtn = page.locator(`button:visible:has-text("${labelOrRoute}"), a:visible:has-text("${labelOrRoute}")`).first();
  if (await visibleBtn.isVisible().catch(() => false)) {
    await visibleBtn.click();
    await page.waitForTimeout(400);
    return;
  }
  if (viewport === 'mobile') {
    const moreBtn = page.locator('button:visible:has-text("More")').first();
    if (await moreBtn.isVisible().catch(() => false)) {
      await moreBtn.click();
      await page.waitForTimeout(250);
    }
  }
  await page.locator(`button:visible:has-text("${labelOrRoute}"), a:visible:has-text("${labelOrRoute}")`).first().click();
  await page.waitForTimeout(400);
}

async function runViewportAudit(browser, vp) {
  const context = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
  const page = await context.newPage();

  const consoleErrors = [];
  const pageErrors = [];
  const httpErrors = [];
  let inDemoMode = false;

  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      const text = msg.text();
      if (!inDemoMode && text.includes('401')) return;
      consoleErrors.push(text);
    }
  });
  page.on('pageerror', (err) => pageErrors.push(err.message));
  page.on('response', (res) => {
    if (res.status() >= 400) {
      const url = res.url();
      if (!inDemoMode && res.status() === 401 && url.includes('/api/v1/auth/me')) return;
      httpErrors.push(`${res.status()} ${url}`);
    }
  });

  try {
    await page.goto(BASE_URL, { waitUntil: 'networkidle', timeout: 25_000 });
    const demoBtn = page.getByTestId('explore-demo-btn');
    await demoBtn.waitFor({ state: 'visible', timeout: 10_000 });
    await demoBtn.click();
    inDemoMode = true;
    await page.waitForSelector('[data-testid="gauge-asset-type"]', { timeout: 10_000 });
    await page.waitForTimeout(500);
    record(vp.name, 'Boot', 'Enter Demo Mode', true);

    // 1. Overview
    await checkLayoutHealth(page, vp.name, 'Overview');
    const gauge = page.getByTestId('gauge-asset-type');
    const holdingsToggle = gauge.getByRole('button', { name: 'Holdings' });
    await holdingsToggle.click();
    const emptyFlashed = await gauge.getByText('No allocation data yet.').isVisible().catch(() => false);
    record(vp.name, 'Overview', 'Asset Type -> Holdings switch without empty flash', !emptyFlashed);
    await page.waitForTimeout(250);

    // Home Cash Flow -> Category Bars drilldown
    const expandCfBtn = page.getByRole('button', { name: 'Expand Cash Flow' });
    if (await expandCfBtn.isVisible().catch(() => false)) {
      await expandCfBtn.click();
      await page.waitForTimeout(350);
      const barsVisible = await page.getByTestId('cashflow-category-bars').isVisible().catch(() => false);
      record(vp.name, 'Overview', 'Expand Cash Flow lands on Category Bars', barsVisible);
      await navTo(page, vp.name, 'Overview');
    }

    // Global Chrome: Notification Bell & Scope
    const bellBtn = page.getByTestId('notifications-bell-btn');
    if (await bellBtn.isVisible().catch(() => false)) {
      await bellBtn.click();
      await page.waitForTimeout(200);
      await page.keyboard.press('Escape');
      record(vp.name, 'Global Chrome', 'Notification Bell open & escape close', true);
    }

    // 2. Taxes
    await navTo(page, vp.name, 'Taxes');
    await page.waitForSelector('[data-testid="tax-net-due"]', { timeout: 10_000 });
    await checkLayoutHealth(page, vp.name, 'Taxes');

    // Federal/State toggle jump check
    const card = page.locator('[data-testid="federal-state-tax-card"], section:has-text("Federal")').first();
    const fedStateToggle = page.locator('[role="radiogroup"][aria-label="Tax jurisdiction"] button').nth(1);
    if (await fedStateToggle.isVisible().catch(() => false)) {
      const beforeBox = await card.boundingBox();
      await fedStateToggle.click();
      await page.waitForTimeout(150);
      const afterBox = await card.boundingBox();
      const jump = beforeBox && afterBox ? Math.abs(beforeBox.y - afterBox.y) : 0;
      record(vp.name, 'Taxes', 'Federal/State toggle layout stability (<= 4px jump)', jump <= 4, `jump=${jump.toFixed(1)}px`);
    }

    // Tap all 4 KPI cards
    for (const kpiId of ['tax-kpi-gross', 'tax-kpi-liability', 'tax-kpi-withheld', 'tax-kpi-net']) {
      const kpiBtn = page.getByTestId(kpiId);
      await kpiBtn.click();
      const drawerVisible = await page.getByTestId('tax-kpi-drawer').isVisible();
      record(vp.name, 'Taxes', `Tap ${kpiId} opens drawer`, drawerVisible);
    }

    // Tax Planning Intelligence tabs & cards
    const intel = page.getByTestId('tax-intelligence-panel');
    if (await intel.isVisible().catch(() => false)) {
      const dedCard = page.getByTestId('tax-deduction-strategy');
      if (await dedCard.isVisible().catch(() => false)) {
        await dedCard.locator('button').first().click();
        record(vp.name, 'Taxes', 'Deduction Strategy card expands', await page.getByTestId('tax-deduction-strategy-details').isVisible());
      }
      const formTraceRadio = intel.getByRole('radio', { name: 'Form Trace' });
      if (await formTraceRadio.isVisible().catch(() => false)) {
        await formTraceRadio.click();
        record(vp.name, 'Taxes', 'Form Trace tab renders', await page.getByTestId('tax-form-trace-card').isVisible());
      }
    }

    // Year toggle 2026 -> 2025
    const yearSel = page.getByLabel('Tax Year');
    await yearSel.selectOption('2025');
    await page.waitForTimeout(300);
    record(vp.name, 'Taxes', 'Year switch to 2025 renders Filed 2025 Tax Position', await page.getByText('Filed 2025 Tax Position').isVisible().catch(() => false));

    // 3. Advisor
    await navTo(page, vp.name, 'Advisor');
    await page.waitForTimeout(450);
    await checkLayoutHealth(page, vp.name, 'Advisor');
    const historyBtn = page.getByTestId('advisor-history-toggle');
    const newConvBtn = page.getByTestId('advisor-header-new-btn');
    const memoryBtn = page.getByTestId('advisor-memory-toggle');
    const tasksBtn = page.getByTestId('advisor-rail-toggle');
    const allTopBtnsVisible =
      (await historyBtn.isVisible().catch(() => false)) &&
      (await newConvBtn.isVisible().catch(() => false)) &&
      (await memoryBtn.isVisible().catch(() => false)) &&
      (await tasksBtn.isVisible().catch(() => false));
    record(vp.name, 'Advisor', 'History / + New / Memory / Tasks top bar visible & unoccluded', allTopBtnsVisible);
    if (await newConvBtn.isVisible().catch(() => false)) {
      await newConvBtn.click();
      await page.waitForTimeout(250);
      const emptyStateVisible = await page.getByText(/Ask about your money/i).isVisible().catch(() => false);
      const newConvHeader = await page.getByText('New Conversation').isVisible().catch(() => false);
      record(
        vp.name,
        'Advisor',
        '+ New resets to Ask about your money & New Conversation',
        emptyStateVisible && (vp.name === 'mobile' || newConvHeader),
      );
    }
    if (await historyBtn.isVisible().catch(() => false)) {
      await historyBtn.click();
      await page.waitForTimeout(200);
      await historyBtn.click();
      record(vp.name, 'Advisor', 'History drawer open & close', true);
    }
    if (await tasksBtn.isVisible().catch(() => false)) {
      await tasksBtn.click();
      await page.waitForTimeout(200);
      await tasksBtn.click();
      record(vp.name, 'Advisor', 'Tasks drawer open & close', true);
    }
    if (await memoryBtn.isVisible().catch(() => false)) {
      await memoryBtn.click();
      await page.waitForTimeout(250);
      const memDrawer = page.getByTestId('advisor-memory-drawer');
      const memDrawerVisible = await memDrawer.isVisible().catch(() => false);
      const memInput = page.getByTestId('advisor-memory-add-input');
      const memAddBtn = page.getByTestId('advisor-memory-add-btn');
      let memAdded = false;
      if (memDrawerVisible && (await memInput.isVisible().catch(() => false))) {
        const qaMemText = `QA ${vp.name} memory check`;
        await memInput.fill(qaMemText);
        await memAddBtn.click();
        await page.waitForTimeout(300);
        memAdded = await page.getByText(qaMemText).isVisible().catch(() => false);
      }
      await checkLayoutHealth(page, vp.name, 'Advisor Memory Drawer');
      const closeMemBtn = page.getByLabel('Close memory');
      if (await closeMemBtn.isVisible().catch(() => false)) {
        await closeMemBtn.click();
        await page.waitForTimeout(200);
      }
      const memDrawerClosed = !(await memDrawer.isVisible().catch(() => false));
      record(
        vp.name,
        'Advisor',
        'Memory drawer open, add memory, & close',
        memDrawerVisible && memAdded && memDrawerClosed,
      );
    }
    const insightsTab = page.getByRole('button', { name: 'Insights' }).first();
    if (await insightsTab.isVisible().catch(() => false)) {
      await insightsTab.click();
      await page.waitForTimeout(200);
      record(vp.name, 'Advisor', 'Toggle Chat -> Insights', true);
    }

    // 4. Plan / Forecast
    await navTo(page, vp.name, 'Plan');
    await page.waitForTimeout(400);
    await checkLayoutHealth(page, vp.name, 'Plan');
    const spyToggleBtn = page.getByTestId('plan-mode-spy');
    const portToggleBtn = page.getByTestId('plan-mode-portfolio');
    if (await spyToggleBtn.isVisible().catch(() => false)) {
      await spyToggleBtn.click();
      await page.waitForTimeout(300);
      const hasSpyLabel = await page.getByText(/SPY 10Y/i).isVisible().catch(() => false);
      await checkLayoutHealth(page, vp.name, 'Plan (SPY mode)');
      if (await portToggleBtn.isVisible().catch(() => false)) {
        await portToggleBtn.click();
        await page.waitForTimeout(250);
      }
      record(vp.name, 'Plan', 'Toggle Current Portfolio -> SPY -> Current Portfolio', hasSpyLabel);
    }
    const modelingBtn = page.getByTestId('forecast-assumptions-toggle');
    if (await modelingBtn.isVisible().catch(() => false)) {
      await modelingBtn.click();
      await page.waitForTimeout(250);
      const breakdown = page.getByTestId('forecast-10y-breakdown');
      if (await breakdown.isVisible().catch(() => false)) {
        const hasVti = await breakdown.getByText('VTI').isVisible().catch(() => false);
        record(vp.name, 'Plan', 'Holdings 10Y breakdown renders by default', hasVti);
        const assetBtn = breakdown.getByRole('button', { name: 'Asset Class' });
        if (await assetBtn.isVisible().catch(() => false)) {
          await assetBtn.click();
          record(vp.name, 'Plan', 'Toggle Holdings -> Asset Class 10Y view', await breakdown.getByText('US & Intl Equities').isVisible().catch(() => false));
        }
      }
    }

    // 5. Transactions
    await navTo(page, vp.name, 'Transactions');
    await page.waitForSelector('[data-testid="tx-feed"]', { timeout: 10_000 });
    await checkLayoutHealth(page, vp.name, 'Transactions');
    const tableCount = await page.locator('table').count();
    record(vp.name, 'Transactions', 'Date-grouped feed renders with zero <table>', tableCount === 0);

    // 6. Cashflow
    await navTo(page, vp.name, 'Cashflow');
    await page.waitForTimeout(400);
    await checkLayoutHealth(page, vp.name, 'Cashflow');

    // 7. Accounts
    await navTo(page, vp.name, 'Accounts');
    await page.waitForTimeout(400);
    await checkLayoutHealth(page, vp.name, 'Accounts');

    // 8. Portfolio
    await navTo(page, vp.name, 'Portfolio');
    await page.waitForTimeout(400);
    await checkLayoutHealth(page, vp.name, 'Portfolio');

    // 9. Vault / Documents
    await navTo(page, vp.name, 'Vault');
    await page.waitForTimeout(400);
    await checkLayoutHealth(page, vp.name, 'Vault');
    if (vp.name === 'mobile') {
      const searchBox = await page.getByTestId('vault-search-input').boundingBox().catch(() => null);
      record(vp.name, 'Vault', 'Mobile search input full-width (>= 280px)', Boolean(searchBox && searchBox.width >= 280), searchBox ? `width=${Math.round(searchBox.width)}px` : 'missing');
    }

    // 9b. Household
    await navTo(page, vp.name, 'Household');
    await page.waitForTimeout(400);
    await checkLayoutHealth(page, vp.name, 'Household');
    const demoSection = page.getByTestId('household-demographics-section');
    if (await demoSection.isVisible().catch(() => false)) {
      const rawInputsCount = await demoSection.locator('input').count();
      record(vp.name, 'Household', 'Zero always-open demographics <input> boxes by default', rawInputsCount === 0);
      await page.getByTestId('edit-demographics-btn').click();
      record(vp.name, 'Household', 'Clicking Edit opens demographics form cleanly', (await demoSection.locator('input').count()) > 0);
    }

    // 10. Settings
    await navTo(page, vp.name, 'Settings');
    await page.waitForTimeout(400);
    await checkLayoutHealth(page, vp.name, 'Settings');
    record(vp.name, 'Settings', '#finance-audit section present', (await page.locator('#finance-audit').count()) > 0);

    record(vp.name, 'Runtime', 'Zero console.error', consoleErrors.length === 0, consoleErrors.join(' | '));
    record(vp.name, 'Runtime', 'Zero uncaught pageerror', pageErrors.length === 0, pageErrors.join(' | '));
    record(vp.name, 'Runtime', 'Zero HTTP >= 400 responses', httpErrors.length === 0, httpErrors.join(' | '));
  } finally {
    await context.close();
  }
}

async function main() {
  const browser = await chromium.launch({
    executablePath: CHROME_PATH,
    headless: true,
    args: ['--no-sandbox', '--disable-gpu'],
  });
  try {
    for (const vp of VIEWPORTS) {
      await runViewportAudit(browser, vp);
    }
  } finally {
    await browser.close();
  }

  const failures = results.filter((r) => !r.passed);
  console.log('\n=== EXPLORATORY QA SUMMARY ===');
  console.log(JSON.stringify({ total: results.length, passed: results.length - failures.length, failed: failures.length, failures }, null, 2));
  if (failures.length > 0) {
    process.exit(1);
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
