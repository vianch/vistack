import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { once } from "node:events";
import { mkdir, mkdtemp, readFile, realpath, rm, symlink, writeFile } from "node:fs/promises";
import { request } from "node:http";
import { createServer } from "node:net";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("./visualizer-server.mjs", import.meta.url));

async function observer(t, options = ["--offline"]) {
  const home = await realpath(await mkdtemp(join(tmpdir(), "vistack-observer-")));
  const repo = join(home, "sample");
  const state = join(repo, ".claude/state");
  await mkdir(state, { recursive: true });
  const socket = createServer();
  socket.listen(0, "127.0.0.1");
  await once(socket, "listening");
  const { port } = socket.address();
  await new Promise(resolve => socket.close(resolve));
  const env = { ...process.env, GH_REPO: "unrelated/other", HOME: home, TMPDIR: home, PATH: home + ":" + process.env.PATH };
  for (const key of Object.keys(env)) if (key.startsWith("VISTACK_")) delete env[key];
  await writeFile(join(home, "git"), "#!/bin/sh\necho git@github.com:org/sample.git\n", { mode: 0o700 });
  await writeFile(join(home, "gh"), `#!/bin/sh
[ -z "$GH_REPO" ] || exit 2
echo "$1 $2" >> "$HOME/calls"
if [ "$1" = pr ]; then cat "$HOME/list"; else cat "$HOME/reply"; fi
`, { mode: 0o700 });
  const child = spawn(process.execPath, [script, "--repo", repo, "--port", String(port), ...options], { env });
  const exited = once(child, "exit");
  t.after(async () => {
    if (child.exitCode === null) child.kill();
    await exited;
    await rm(home, { recursive: true, force: true });
  });
  let error = "";
  child.stderr.on("data", chunk => { error += chunk; });
  await Promise.race([once(child.stdout, "data"), exited.then(() => { throw Error(error); })]);
  const origin = "http://127.0.0.1:" + port;
  const snapshot = async () => (await fetch(origin + "/api/snapshot")).json();
  const cli = mode => spawnSync(process.execPath, [script, "--repo", repo, "--port", String(port), mode], { env, encoding: "utf8" });
  return { home, repo, state, origin, snapshot, exited, cli };
}

test("reject a non-loopback bind before opening the server", () => {
  const result = spawnSync(process.execPath, [script, "--host", "192.0.2.1", "--status"], { encoding: "utf8" });
  assert.match(result.stderr, /loopback/);
  assert.notEqual(result.status, 0);
});

test("only the observer page can issue browser stop requests", async t => {
  const { origin, exited } = await observer(t);
  const foreign = "http://example.invalid";
  const req = request(origin + "/api/snapshot", { headers: { host: "example.invalid" } });
  req.end();
  const [res] = await once(req, "response");
  res.resume();
  assert.equal(res.statusCode, 403);
  assert.equal((await fetch(origin + "/api/snapshot", { headers: { origin: foreign } })).status, 403);
  const stop = headers => fetch(origin + "/api/server/disable", { method: "POST", headers });
  for (const headers of [{ origin: foreign }, {}, { origin: "null" }]) assert.equal((await stop(headers)).status, 403);
  assert.equal((await fetch(origin)).status, 200);
  assert.equal((await stop({ origin })).status, 200);
  assert.equal((await exited)[0], 0);
});

test("snapshots stay in this project, omit private state and follow ledger changes", async t => {
  const { home, repo, state, snapshot } = await observer(t);
  const projects = join(home, ".claude/workflow-docs/projects");
  const key = createHash("sha1").update(repo).digest("hex").slice(0, 8);
  for (const name of ["sample-" + key, "unrelated"]) {
    const dir = join(projects, name);
    await mkdir(dir, { recursive: true });
    await writeFile(join(dir, "flows.json"), JSON.stringify({ name }));
  }
  await writeFile(join(state, "ok.json"), JSON.stringify({
    slug: "ok", phase: "qa", request: "private", monitor: { status: "active", owner: "private" },
    slices: { one: { phase: "qa", session_id: "private", qa: { secret: "private" } } },
  }));
  await writeFile(join(home, "outside.json"), '{"slug":"private","phase":"qa"}');
  await symlink(join(home, "outside.json"), join(state, "link.json"));
  await symlink(home, join(repo, ".codex"));
  await mkdir(join(home, "vistack/state"), { recursive: true });
  await writeFile(join(home, "vistack/state/other.tsv"), "private");
  const ledger = join(state, "ok.tsv");
  const lines = Array.from({ length: 70 }, (_, i) => String(i + 10) + "\tqa\tone\tcheck\twhy\tfile\tok\n");
  await writeFile(ledger, lines.reverse().join(""));
  const data = await snapshot();
  assert.equal(data.flow.name, "sample-" + key);
  assert.equal(data.run.slug, "ok");
  assert.equal(data.activity.review.openThreads, null);
  assert.equal(data.agents.length, 2);
  assert.ok(!JSON.stringify(data).includes('"private"'));
  assert.equal(data.ledger.length, 40);
  assert.equal(data.ledger[0].ts, "79");
  assert.equal(data.activity.evidence.count, 70);
  await writeFile(ledger, lines.at(-1));
  assert.equal((await snapshot()).activity.evidence.count, 1);
  await rm(ledger);
  assert.equal((await snapshot()).ledger.length, 0);
});

test("simultaneous snapshots share one GitHub query and keep incomplete threads unknown", async t => {
  const { home, snapshot } = await observer(t, []);
  const nodes = Array.from({ length: 30 }, (_, i) => ({
    number: i + 1, state: "OPEN", reviewThreads: {
      pageInfo: { hasNextPage: i === 1 },
      nodes: [{ isResolved: i !== 0, comments: { nodes: [{ author: { login: "reviewer" } }] } }],
    },
  }));
  await writeFile(join(home, "list"), JSON.stringify(nodes));
  await writeFile(join(home, "reply"), JSON.stringify({ data: { repository: { pullRequests: { nodes } } } }));
  const snapshots = await Promise.all([snapshot(), snapshot(), snapshot()]);
  assert.deepEqual((await readFile(join(home, "calls"), "utf8")).trim().split("\n"), ["api graphql"]);
  for (const data of snapshots) {
    assert.equal(data.pullRequests.length, 30);
    assert.equal(data.pullRequests[0].comments.unaddressed, 1);
    assert.equal(data.pullRequests[1].comments.available, false);
    assert.equal(data.pullRequests[2].comments.addressed, 1);
    assert.equal(data.activity.review.openThreads, null);
  }
});

test("distinguish missing GitHub data from an empty repository", async t => {
  const unavailable = await observer(t, []);
  assert.deepEqual((await unavailable.snapshot()).activity.review, { openPullRequests: null, openThreads: null });
  const empty = await observer(t, []);
  await writeFile(join(empty.home, "reply"), JSON.stringify({ data: { repository: { pullRequests: { nodes: [] } } } }));
  assert.deepEqual((await empty.snapshot()).activity.review, { openPullRequests: 0, openThreads: 0 });
});

test("CLI stop reaches its own instance and status never prints the shutdown key", async t => {
  const { cli, exited } = await observer(t);
  const status = JSON.parse(cli("--status").stdout);
  assert.equal(status.enabled, true);
  assert.equal(status.instance, undefined);
  const stop = cli("--disable");
  assert.equal(stop.status, 0, stop.stderr);
  assert.equal((await exited)[0], 0);
  assert.equal(JSON.parse(cli("--status").stdout).enabled, false);
});

test("dashboard renders unavailable reviews and its stop button shuts down the observer", async t => {
  if (!process.env.QA_VIDEO_PLAYWRIGHT) return t.skip("set QA_VIDEO_PLAYWRIGHT to run Chromium");
  const { chromium } = createRequire(import.meta.url)(process.env.QA_VIDEO_PLAYWRIGHT);
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const { home, origin } = await observer(t, []);
  const nodes = [{ number: 3, state: "OPEN", title: "Example change", reviewThreads: null }];
  await writeFile(join(home, "reply"), JSON.stringify({ data: { repository: { pullRequests: { nodes } } } }));
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  await page.goto(origin);
  await page.getByText("Thread data unavailable").waitFor();
  assert.equal(await page.locator("#metric-threads").textContent(), "N/A");
  await page.locator("#server-stop").click();
  await page.getByRole("button", { name: "SERVER DISABLED" }).waitFor();
});
