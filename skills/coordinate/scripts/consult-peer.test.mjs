import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { delimiter, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("./consult-peer.mjs", import.meta.url));
const brief = "Explain this edge case.\nKeep $() and `backticks` literal.";

function run(t, peer, scenario, { input = brief, args = [], env = {} } = {}) {
  const bin = mkdtempSync(join(tmpdir(), "consult-peer-test-"));
  t.after(() => rmSync(bin, { recursive: true, force: true }));
  if (scenario !== "missing") {
    writeFileSync(join(bin, peer), `#!${process.execPath}
const { readdirSync, readFileSync } = require("node:fs");
const args = process.argv.slice(2);
const brief = readFileSync(0, "utf8");
const scenario = process.env.PEER_TEST_SCENARIO;
const claude = ${JSON.stringify(peer)} === "claude";
const report = JSON.stringify({ args, brief, files: readdirSync(".") });
if (claude) {
  console.log(JSON.stringify({ type: "result", subtype: "success", is_error: scenario === "error", result: report }));
} else {
  console.log(JSON.stringify({type: "item.completed", item: {type: "agent_message", text: "prior answer"}}));
  console.log(JSON.stringify({type: "item.completed", item: {type: "agent_message", text: report}}));
  if (scenario === "error") console.log(JSON.stringify({ type: "turn.failed" }));
  if (scenario !== "partial" && scenario !== "timeout") console.log(JSON.stringify({type: "turn.completed"}));
}
if (scenario === "timeout") setInterval(() => {}, 1000);
if (scenario === "exit") process.exitCode = 2;
if (scenario === "login") {
  console.error("not logged in");
  process.exit(2);
}
if (scenario === "hang") {
  console.error("auth required");
  setInterval(() => {}, 1000);
}
if (scenario === "marker") require("node:fs").writeFileSync(process.env.PEER_TEST_MARKER, "ran");
`, { mode: 0o700 });
  }
  const { CODEX_SANDBOX_NETWORK_DISABLED: _unused, ...inherited } = process.env;
  return spawnSync(process.execPath, [script, peer, ...args], {
    input,
    encoding: "utf8",
    env: {
      ...inherited,
      PATH: scenario === "missing" ? bin : `${bin}${delimiter}${process.env.PATH}`,
      PEER_TEST_SCENARIO: scenario,
      ...env,
    },
    timeout: 8_000,
  });
}

test("Claude returns the final response from a fresh tool-free session", (t) => {
  const result = run(t, "claude", "success");
  assert.equal(result.status, 0, result.stderr);
  const response = JSON.parse(result.stdout);
  assert.equal(response.brief, brief);
  assert.deepEqual(response.files, []);
  assert.deepEqual(response.args, [
    "-p", "--safe-mode", "--strict-mcp-config", "--no-session-persistence", "--tools", "", "--output-format", "json",
  ]);
});

test("Codex returns the last completed response and disables shell, apps, and hooks", (t) => {
  const result = run(t, "codex", "success");
  assert.equal(result.status, 0, result.stderr);
  const response = JSON.parse(result.stdout);
  assert.equal(response.brief, brief);
  assert.deepEqual(response.files, []);
  for (const flag of ["--ephemeral", "read-only", "--ignore-user-config", "--skip-git-repo-check",
    "shell_tool", "apps", "plugins", "hooks", "multi_agent", "goals", "image_generation", "view_image", 'approval_policy="never"', 'web_search="disabled"']) {
    assert.ok(response.args.includes(flag), flag);
  }
  assert.equal(response.args.at(-1), "-");
});

test("CLI errors, nonzero exits, and incomplete turns publish no reply", (t) => {
  for (const [peer, scenario] of [["claude", "error"], ["codex", "exit"], ["codex", "error"], ["codex", "partial"]]) {
    const result = run(t, peer, scenario);
    assert.equal(result.status, 1);
    assert.equal(result.stdout, "");
    assert.match(result.stderr, /no completed reply|exited with status/);
  }
});

test("empty input, a missing CLI, and a timeout surface explicit failures", (t) => {
  for (const [scenario, options, error] of [
    ["success", { input: " " }, /brief is empty/],
    ["missing", {}, /not found on PATH/],
    ["timeout", { args: ["--timeout", "1"] }, /timed out after 1 second/],
  ]) {
    const result = run(t, "codex", scenario, options);
    assert.equal(result.status, 1);
    assert.equal(result.stdout, "");
    assert.match(result.stderr, error);
  }
});

test("a failing peer's stderr tail is appended to the error", (t) => {
  const result = run(t, "claude", "login");
  assert.equal(result.status, 1);
  assert.equal(result.stdout, "");
  assert.match(result.stderr, /exited with status 2: not logged in/);
});

test("a network-blocked Codex sandbox fails before the peer runs", (t) => {
  const marker = join(mkdtempSync(join(tmpdir(), "consult-peer-marker-")), "ran");
  t.after(() => rmSync(marker, { force: true }));
  const result = run(t, "claude", "marker", {
    env: { CODEX_SANDBOX_NETWORK_DISABLED: "1", PEER_TEST_MARKER: marker },
  });
  assert.equal(result.status, 1);
  assert.equal(result.stdout, "");
  assert.match(result.stderr, /network access allowed \(escalated permissions or sandbox_workspace_write\.network_access=true\)/);
  assert.equal(existsSync(marker), false);
});

test("a peer that hangs on auth reports its stderr in the timeout error", (t) => {
  const result = run(t, "claude", "hang", { args: ["--timeout", "1"] });
  assert.equal(result.status, 1);
  assert.equal(result.stdout, "");
  assert.match(result.stderr, /timed out after 1 seconds?: auth required/);
});
