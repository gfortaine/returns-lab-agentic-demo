// Optional browser checks against the built UI. All requests stay inside Playwright.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");

async function check(browser, width, height) {
  const page = await browser.newPage({ viewport: { width, height }, reducedMotion: "reduce" });
  page.setDefaultTimeout(5000);
  const unexpected = [];
  page.on("pageerror", error => unexpected.push(error.message));
  await page.route("**/*", route => {
    const file = new URL(route.request().url()).pathname.slice(1) || "index.html";
    if (["index.html", "style.css", "app.js", "favicon.svg"].includes(file)) {
      return route.fulfill({ path: path.join(__dirname, "../frontend", file) });
    }
    unexpected.push(file);
    return route.abort();
  });
  await page.goto("http://localhost/");
  const ui = id => page.getByTestId(id);
  const input = ui("chat-input");
  const thread = ui("thread");
  const turns = ui("turn");
  const answers = ui("answer");
  const click = id => () => ui(id).click();
  const enter = () => input.press("Enter");
  const settled = () => ui("pending").waitFor({ state: "detached" });
  // Let the resize observer deliver and the thread apply its queued fit.
  const layout = () => page.evaluate(() => new Promise(resolve =>
    requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));

  assert.ok(await input.evaluate(node => node.closest(".field").getBoundingClientRect().bottom <= innerHeight));
  assert.equal(await page.getByRole("status").count(), 1);

  // Hold each request until the pending DOM and user interaction have been checked.
  async function hold(action) {
    let release;
    const held = new Promise(resolve => { release = resolve; });
    await page.route("**/api/chat", route => release(route), { times: 1 });
    await Promise.all([page.waitForRequest("**/api/chat"), action()]);
    return held;
  }

  let serial = 0;
  async function answer(route, message, extra = {}) {
    const { locale } = route.request().postDataJSON();
    await route.fulfill({ json: { session: "demo", locale, stage: "intake", view: {}, choices: [],
      ...(message && { message, turn_id: `turn-${++serial}` }), ...extra } });
    await settled();
  }

  await input.fill("   ");
  await enter();
  assert.ok(await ui("chat-send").isDisabled());
  assert.equal(await turns.count(), 0);
  await input.fill("Mon polo");
  await input.dispatchEvent("compositionstart");
  await input.dispatchEvent("keydown", { key: "Enter", isComposing: true });
  await input.dispatchEvent("compositionend");
  assert.equal(await turns.count(), 0);
  await input.press("Shift+Enter");
  assert.match(await input.inputValue(), /\n/);
  await input.fill("Mon polo est-il encore dans les délais ?");
  const first = await hold(enter);
  await ui("pending").waitFor();
  await input.press("Enter");
  assert.equal(await input.inputValue(), "");
  assert.equal(await page.locator('[data-role="customer"]').count(), 1);
  assert.equal(await page.locator("main").getAttribute("data-fresh"), "false");
  assert.equal(await input.evaluate(node => node === document.activeElement), true);
  assert.equal(await ui("start-eligible").count(), 0);
  const customer = await thread.locator(".sent").elementHandle();
  const original = await answers.first().elementHandle();
  const sameNode = async (node, locator) => assert.ok(await locator.evaluate((el, old) => el === old, node));
  await first.fulfill({ status: 503, json: { error: "not public prose" } });
  await ui("retry-turn").waitFor();
  await sameNode(original, answers.first());
  assert.equal(await input.inputValue(), first.request().postDataJSON().message);
  assert.ok(!(await thread.innerText()).includes("not public prose"));
  const retry = await hold(click("retry-turn"));
  await ui("pending").waitFor();
  await sameNode(original, answers.first());
  assert.deepEqual(retry.request().postDataJSON(), first.request().postDataJSON());
  const fact = { name: "Polo", decision: "eligible", delivery: "2026-10-02", deadline: "2026-10-20",
    days: 18, remaining: 8, today: "2026-10-12" };
  const message = "Il vous reste 8 jours pour le polo. Souhaitez-vous le renvoyer\u202f?";
  await answer(retry, message, { view: { reply: "window", facts: [fact], can_prepare: true } });
  await layout();
  await sameNode(original, answers.first());
  await sameNode(customer, thread.locator(".sent"));
  assert.equal(await turns.count(), 1);
  assert.equal(await ui("stage-heading").innerText(), message);
  assert.equal(await ui("stage-heading").locator("strong").textContent(), "Il vous reste 8 jours pour le polo. ");
  assert.equal(await thread.locator(".welcome").count(), 0);
  assert.match(await ui("return-facts").innerText(), /20 octobre 2026/);
  const toggle = ui("return-facts").locator("summary");
  const details = ui("return-facts").locator(".fine-print");
  assert.equal(await details.isVisible(), false);
  await toggle.focus();
  const beforeOpen = await thread.evaluate(node => node.scrollTop);
  await toggle.press("Enter");
  await details.waitFor();
  await layout();
  assert.match(await details.innerText(), /2 octobre 2026/);
  assert.match(await details.innerText(), /État requis/);
  assert.equal(await thread.evaluate(node => node.scrollTop), beforeOpen);
  await toggle.press("Space");
  await details.waitFor({ state: "hidden" });
  await layout();
  await ui("jump-latest").waitFor({ state: "detached" });
  await page.keyboard.press("Tab");
  assert.ok(await ui("prepare-return").evaluate(node => node === document.activeElement));
  await page.keyboard.press("Tab");
  assert.ok(await input.evaluate(node => node === document.activeElement));

  await input.fill("Brouillon");
  const shortcut = await hold(click("prepare-return"));
  await ui("pending").waitFor();
  assert.equal(await ui("prepare-return").count(), 0);
  assert.equal(await input.inputValue(), "Brouillon");
  const second = await answers.last().elementHandle();
  await shortcut.fulfill({ status: 429 });
  await ui("retry-turn").waitFor();
  assert.match(await answers.last().innerText(), /Trop de demandes/);
  const again = await hold(click("retry-turn"));
  await ui("pending").waitFor();
  await layout();
  assert.deepEqual(again.request().postDataJSON(), shortcut.request().postDataJSON());
  await thread.evaluate(node => { node.scrollTop = 0; });
  await ui("jump-latest").waitFor();
  await page.setViewportSize({ width, height: height - 20 });
  const item = { order: "Demo", item: "N7101-A", items: { "N7101-A": "Polo" } };
  await answer(again, "Quel est le motif du retour ?", { stage: "reason", view: item });
  await sameNode(second, answers.last());
  assert.equal(await turns.count(), 2);
  assert.equal(await thread.evaluate(node => node.scrollTop), 0);
  assert.equal(await input.inputValue(), "Brouillon");
  await ui("jump-latest").click();
  await ui("jump-latest").waitFor({ state: "detached" });
  assert.ok(await thread.evaluate(node => node.scrollHeight - node.clientHeight - node.scrollTop < 2));

  const language = await hold(() => ui("locale").selectOption("en"));
  await answer(language, null, { stage: "reason", view: item });
  await page.locator("html[lang=en]").waitFor();
  await sameNode(original, answers.first());
  assert.equal(await answers.first().locator("h2").innerText(), message);
  assert.equal(await turns.count(), 2);
  await input.fill("A".repeat(200));
  const rejected = await hold(enter);
  await ui("pending").waitFor();
  assert.ok(await thread.evaluate(node => node.scrollWidth <= node.clientWidth));
  await rejected.fulfill({ status: 400 });
  await settled();
  assert.ok(!(await thread.innerText()).includes("A".repeat(200)));
  assert.equal(await input.inputValue(), "A".repeat(200));
  await input.fill("Too small");
  const failed = await hold(enter);
  await answer(failed, null, { message: "Unverified text without a turn ID" });
  await ui("retry-turn").waitFor();
  assert.ok(!(await thread.innerText()).includes("Unverified text"));
  await input.fill("It feels too small.");
  assert.equal(await ui("retry-turn").count(), 0);
  const view = { ...item, reason: "Too small" };
  await answer(await hold(enter), "Is it undamaged and complete?", { stage: "condition", view });
  assert.equal(await turns.count(), 3);
  assert.equal(await ui("return-summary").count(), 0);
  const review = { stage: "review", view, choices: [{ action: "confirm", value: "demo-quote" }] };
  await answer(await hold(click("condition-yes")), "Please review your return.", review);
  const japanese = await hold(() => ui("locale").selectOption("ja"));
  const localized = { ...item, items: { "N7101-A": "ポロシャツ" }, reason: "サイズが小さすぎました。" };
  await answer(japanese, null, { ...review, view: localized });
  await page.locator("html[lang=ja]").waitFor();
  assert.equal(await ui("stage-heading").innerText(), "Please review your return.");
  assert.match(await ui("return-summary").innerText(), /ポロシャツ/);
  const confirm = await hold(click("confirm-return"));
  assert.equal(confirm.request().postDataJSON().value, "demo-quote");
  assert.equal(await ui("pending").count(), 0);
  await confirm.fulfill({ status: 503 });
  await ui("retry-turn").waitFor();
  assert.equal(await ui("return-reference").count(), 0);
  const replay = await hold(click("retry-turn"));
  assert.deepEqual(replay.request().postDataJSON(), confirm.request().postDataJSON());
  await answer(replay, null, { stage: "done", view: localized, return_id: "demo-receipt" });
  assert.equal(await ui("return-reference").innerText(), "demo-receipt");
  assert.equal(await turns.count(), 4);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  const reset = await hold(click("choose-another-order"));
  await reset.fulfill({ json: { session: null } });
  await turns.first().waitFor({ state: "detached" });

  // Deliberately oversize the mock to exercise the scroll boundary even on desktop.
  await input.fill("ポロシャツの返品期限は？");
  const timing = await hold(click("chat-send"));
  await ui("pending").waitFor();
  assert.ok(await ui("chat-send").isDisabled());
  assert.ok(await input.evaluate(node => node === document.activeElement));
  const verdict = "ポロシャツの返品期限まであと8日です。";
  const long = verdict + "返品のお手続きに進みますか？".repeat(48);
  await answer(timing, long);
  await layout();
  await ui("jump-latest").waitFor();
  assert.equal(await ui("stage-heading").textContent(), long);
  assert.equal(await ui("stage-heading").locator("strong").textContent(), verdict);
  assert.ok(await thread.evaluate(node => {
    const reply = node.querySelector(".answer").getBoundingClientRect();
    return reply.height > node.clientHeight && Math.abs(reply.top - node.getBoundingClientRect().top) < 2;
  }));
  await ui("jump-latest").press("Enter");
  await ui("jump-latest").waitFor({ state: "detached" });
  assert.ok(await thread.evaluate(node => node === document.activeElement &&
    node.scrollHeight - node.clientHeight - node.scrollTop < 2));
  await input.fill("こんにちは");
  const expired = await hold(enter);
  await expired.fulfill({ status: 409 });
  await settled();
  assert.match(await answers.last().innerText(), /セッションの有効期限/);
  assert.equal(await ui("retry-turn").count(), 0);

  if (width === 1366) {
    await ui("choose-another-order").click();
    await page.setViewportSize({ width, height: 900 });
    await ui("locale").selectOption("en");
    const polo = { ...item, items: { "N7101-A": "Cotton piqué polo" } };
    const pinned = async () => {
      await layout();
      assert.ok(await thread.evaluate(node => {
        const frame = node.getBoundingClientRect();
        const reply = node.querySelector(".turn:last-child .answer").getBoundingClientRect();
        return reply.top >= frame.top - 1 && reply.bottom <= frame.bottom + 1 &&
          node.scrollHeight - node.clientHeight - node.scrollTop < 2;
      }));
      assert.equal(await ui("jump-latest").count(), 0);
    };
    await answer(await hold(click("start-eligible")), "Is this the polo you want to return?",
      { stage: "item", view: { ...polo, item: null } });
    const selection = await hold(click("select-item-N7101-A"));
    await ui("pending").waitFor();
    await pinned();
    const reasons = [{ key: "too_small", label: "It's too small" }];
    await answer(selection, "The polo is eligible for return. Could you please share the reason for sending it back?",
      { stage: "reason", view: { ...polo, reasons } });
    await pinned();
    const reason = await hold(click("reason-too_small"));
    await ui("pending").waitFor();
    await pinned();
    await thread.evaluate(node => { node.scrollTop = 0; });
    await ui("jump-latest").waitFor();
    await answer(reason, "Is it undamaged and complete?", { stage: "condition", view: { ...polo, reason: "Too small" } });
    await layout();
    assert.equal(await thread.evaluate(node => node.scrollTop), 0);
    const declaration = await hold(click("condition-yes"));
    await ui("pending").waitFor();
    await pinned();
    await answer(declaration, "Please review your return.", review);
  }
  assert.deepEqual(unexpected, []);
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const [width, height] of [[320, 568], [390, 844], [1366, 850]]) await check(browser, width, height);
  } finally {
    await browser.close();
  }
})();
