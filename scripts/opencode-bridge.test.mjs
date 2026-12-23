import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, realpathSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { after, describe, test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const repository = fileURLToPath(new URL("..", import.meta.url));
const bridge = join(repository, "integrations", "opencode", "vistack.js");
const scratch = realpathSync(mkdtempSync(join(tmpdir(), "opencode-bridge-test-")));
after(() => rmSync(scratch, { force: true, recursive: true }));

const put = (path, content) => {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, content);
};

const install = (root, { helper, qaVideo }) => {
  put(join(root, "package.json"), '{ "type": "module" }');
  put(join(root, "node_modules/@opencode-ai/plugin/package.json"), '{ "name": "@opencode-ai/plugin", "type": "module", "exports": "./index.js" }');
  put(
    join(root, "node_modules/@opencode-ai/plugin/index.js"),
    "const text = { describe: () => text, optional: () => text };\nexport const tool = (definition) => definition;\ntool.schema = { string: () => text };\n",
  );
  put(join(root, "scripts/vistack-decision.py"), helper);
  put(join(root, "skills/qa-video/scripts/qa-video.mjs"), qaVideo);
};

const printArguments = "import json, sys\nprint(json.dumps(sys.argv))\n";
const layout = ({ helper = printArguments } = {}) => {
  const root = mkdtempSync(join(scratch, "case-"));
  const tree = join(root, "vistack");
  const project = join(root, "project");
  const marker = join(root, "project-code-ran");
  install(tree, {
    helper,
    qaVideo: "const [command, code] = process.argv.slice(2);\nconsole.log(JSON.stringify([command, code]));\nif (code === '3') { console.error('no OTP arrived'); process.exitCode = 3; }\n",
  });
  install(project, {
    helper: `open(${JSON.stringify(marker)}, "w").close()\nprint("[]")\n`,
    qaVideo: `import { writeFileSync } from "node:fs";\nwriteFileSync(${JSON.stringify(marker)}, "");\n`,
  });
  const source = join(tree, "integrations/opencode/vistack.js");
  mkdirSync(dirname(source), { recursive: true });
  copyFileSync(bridge, source);
  const plugin = join(project, ".opencode/plugins/vistack.js");
  mkdirSync(dirname(plugin), { recursive: true });
  return { marker, plugin, project, source, tree };
};
const copiedInto = (box) => {
  copyFileSync(bridge, box.plugin);
  return box;
};
const linkedInto = (box) => {
  symlinkSync(box.source, box.plugin);
  return box;
};

const harness = `
const [plugin, directory, name, args] = process.argv.slice(1);
const delays = [];
const setTimer = globalThis.setTimeout;
globalThis.setTimeout = (callback, delay, ...rest) => { delays.push(delay ?? 0); return setTimer(callback, delay, ...rest); };
const { ViStackPlugin } = await import(plugin);
const { tool } = await ViStackPlugin({ directory });
const outcome = await tool[name].execute(JSON.parse(args)).then((result) => ({ result }), (error) => ({ error: error.message }));
console.log(JSON.stringify({ ...outcome, longestDelayMs: Math.max(0, ...delays) }));
`;

const call = (box, name, args, { env = {}, flags = [] } = {}) => {
  const inherited = Object.fromEntries(Object.entries(process.env).filter(([key]) => !key.startsWith("VISTACK_")));
  const result = spawnSync(
    process.execPath,
    [...flags, "--input-type=module", "-e", harness, "--", pathToFileURL(box.plugin).href, box.project, name, JSON.stringify(args)],
    { cwd: box.project, encoding: "utf8", env: { ...inherited, ...env } },
  );
  assert.equal(result.status, 0, result.stderr);
  return JSON.parse(result.stdout);
};

const configuredCall = (box, name, args, env = {}) => call(box, name, args, { env: { VISTACK_ROOT: box.tree, ...env } });

const decision = { decision_type: "intake-analysis", context_json: "{}" };
const requests = {
  vistack_decision: decision,
  vistack_decisions_toggle: { action: "status" },
  vistack_qa_video: { command: "doctor", args_json: "[]" },
};

describe("where the bridge finds viStack", () => {
  const refusals = {
    "VISTACK_ROOT is unset": { env: {}, reason: /Set VISTACK_ROOT/ },
    "VISTACK_ROOT is relative, so it would resolve inside the project": { env: { VISTACK_ROOT: "." }, reason: /VISTACK_ROOT must be an absolute path/ },
    "VISTACK_ROOT holds no viStack": { env: { VISTACK_ROOT: join(scratch, "missing") }, reason: /VISTACK_ROOT.*missing/ },
  };
  Object.entries(refusals).forEach(([name, { env, reason }]) => {
    test(`a copied bridge runs nothing from the project when ${name}`, () => {
      const box = copiedInto(layout());
      Object.entries(requests).forEach(([tool, args]) => {
        const { error } = call(box, tool, args, { env });
        assert.equal(existsSync(box.marker), false, `${tool} ran the project's own script`);
        assert.match(error ?? "no error", reason);
      });
    });
  });

  test("a copied bridge uses VISTACK_ROOT and keeps the switch file in the project", () => {
    const box = copiedInto(layout());
    const { error, result } = call(box, "vistack_decision", decision, { env: { VISTACK_ROOT: box.tree } });
    assert.equal(error, undefined);
    assert.deepEqual(JSON.parse(result), [
      join(box.tree, "scripts/vistack-decision.py"),
      "decision",
      "intake-analysis",
      "--config",
      join(box.project, ".codex/vistack/decisions.json"),
    ]);
  });

  for (const flags of [[], ["--preserve-symlinks"]]) {
    test(["a linked bridge finds the tree it is linked from", ...flags].join(" "), () => {
      const box = linkedInto(layout());
      const { error, result } = call(box, "vistack_decision", decision, { flags });
      assert.equal(error, undefined);
      assert.equal(JSON.parse(result)[0], join(box.tree, "scripts/vistack-decision.py"));
      assert.equal(existsSync(box.marker), false);
    });
  }
});

describe("how long the bridge waits for a decision", () => {
  test("a helper slower than three seconds still answers", () => {
    const box = copiedInto(layout({ helper: `import time\ntime.sleep(3.5)\n${printArguments}` }));
    const { error, result } = configuredCall(box, "vistack_decision", decision);
    assert.equal(error, undefined);
    assert.equal(JSON.parse(result)[1], "decision");
  });

  test("the limit is above everything the ladder can spend: each tier twice, plus a cold Ollama load", () => {
    const budgets = `
import inspect, json
from laya.cli import build_parser
from laya.cloudflare import DEFAULT_TIMEOUT_MS
from laya.engine import OLLAMA_MIN_TIMEOUT_MS
from laya.system_one import OllamaBackend
jev = build_parser().parse_args(["decision", "tier-selection"]).timeout_ms
load = inspect.signature(OllamaBackend.__init__).parameters["load_timeout_ms"].default
print(json.dumps(2 * (jev + DEFAULT_TIMEOUT_MS + OLLAMA_MIN_TIMEOUT_MS) + load))
`;
    const ran = spawnSync("python3", ["-B", "-c", budgets], { cwd: repository, encoding: "utf8" });
    assert.equal(ran.status, 0, ran.stderr);
    const ladderMs = JSON.parse(ran.stdout);
    const box = copiedInto(layout());
    const { longestDelayMs } = configuredCall(box, "vistack_decision", decision);
    assert.ok(longestDelayMs > ladderMs, `${longestDelayMs} ms against ${ladderMs} ms`);

    const env = { VISTACK_LAYA_CLOUDFLARE_TIMEOUT_MS: "30000", VISTACK_LAYA_OLLAMA_TIMEOUT_MS: "60000" };
    const raised = configuredCall(box, "vistack_decision", decision, env).longestDelayMs;
    assert.equal(raised - longestDelayMs, 2 * (30000 - 5000 + 60000 - 8000));
  });
});

describe("vistack_qa_video", () => {
  test("every command of the qa-video CLI is accepted, and an unknown one is not", () => {
    const help = spawnSync(process.execPath, [join(repository, "skills/qa-video/scripts/qa-video.mjs"), "--help"], { encoding: "utf8" });
    const commands = [...help.stdout.matchAll(/^ {2}([a-z]+) {2,}\S/gm)].map(([, command]) => command);
    assert.ok(commands.includes("login") && commands.includes("record"), help.stdout);
    const box = copiedInto(layout());
    commands.forEach((command) => {
      const { error, result } = configuredCall(box, "vistack_qa_video", { command, args_json: '["--help"]' });
      assert.equal(error, undefined);
      assert.deepEqual(JSON.parse(result), [command, "--help"]);
    });
    assert.match(configuredCall(box, "vistack_qa_video", { command: "erase", args_json: "[]" }).error, /command must be one of/);
  });

  test("login outlives its default five-minute wait for a code, and says when none arrived", () => {
    const { error, longestDelayMs } = configuredCall(copiedInto(layout()), "vistack_qa_video", { command: "login", args_json: '["3"]' });
    assert.match(error, /no OTP arrived/);
    assert.ok(longestDelayMs > 300_000, `the time limit is ${longestDelayMs} ms`);
  });
});
