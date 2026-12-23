import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { runInNewContext } from "node:vm";

const page = await readFile(new URL("../visualizer/index.html", import.meta.url), "utf8");
const source = page.match(/<script>([\s\S]*?)<\/script>/)[1];

const element = () => ({
  addEventListener: () => {},
  classList: { add: () => {}, remove: () => {}, toggle: () => {} },
  dataset: {},
  querySelector: () => null,
  querySelectorAll: () => [],
  setAttribute: () => {},
});

const settle = () => new Promise((resolve) => setImmediate(resolve));

const openPage = async ({ hidden = false, savedLiveSync = "on" } = {}) => {
  const elements = new Map();
  const listeners = {};
  const ticks = [];
  const fetched = [];
  const document = {
    ...element(),
    addEventListener: (name, listener) => { listeners[name] = listener; },
    body: element(),
    getElementById: (id) => {
      if (!elements.has(id)) elements.set(id, element());
      return elements.get(id);
    },
    hidden,
  };

  runInNewContext(source, {
    document,
    fetch: async (url) => {
      fetched.push(url);
      return { json: async () => ({}), ok: true };
    },
    localStorage: { getItem: (key) => (key === "run-observer-sync" ? savedLiveSync : null), setItem: () => {} },
    window: { clearInterval: () => {}, location: { protocol: "http:" }, setInterval: (run) => { ticks.push(run); } },
  });
  await settle();
  const show = async (isShown) => {
    document.hidden = !isShown;
    listeners.visibilitychange?.();
    await settle();
  };
  const tick = async () => {
    ticks.forEach((run) => run());
    await settle();
  };
  return { fetched, show, tick };
};

test("a shown page refreshes at load and on every tick", async () => {
  const { fetched, tick } = await openPage();

  assert.equal(fetched.length, 1);
  await tick();
  await tick();
  assert.equal(fetched.length, 3);
});

test("a hidden page stops refreshing and catches up once it is shown again", async () => {
  const { fetched, show, tick } = await openPage();

  await show(false);
  await tick();
  await tick();
  assert.equal(fetched.length, 1);
  await show(true);
  assert.equal(fetched.length, 2);
  await tick();
  assert.equal(fetched.length, 3);
});

test("a page opened in the background loads once it is shown", async () => {
  const { fetched, show } = await openPage({ hidden: true });

  assert.equal(fetched.length, 0);
  await show(true);
  assert.equal(fetched.length, 1);
});

test("showing the page refreshes nothing while live sync is off", async () => {
  const { fetched, show, tick } = await openPage({ savedLiveSync: "off" });

  await show(false);
  await show(true);
  await tick();
  assert.equal(fetched.length, 1);
});
