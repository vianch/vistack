import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { basename, join } from "node:path";
import { after, describe, test } from "node:test";
import { fileURLToPath } from "node:url";

const repository = fileURLToPath(new URL("..", import.meta.url));
const scratch = mkdtempSync(join(tmpdir(), "check-playbooks-test-"));
after(() => rmSync(scratch, { force: true, recursive: true }));

const copy = join(scratch, "repository");
const uncopied = [".git", ".claude", "node_modules", "__pycache__"];
cpSync(repository, copy, { filter: (source) => !uncopied.includes(basename(source)), recursive: true });

const check = () => spawnSync(process.execPath, [join(copy, "scripts", "check-playbooks.mjs")], { encoding: "utf8" });

const checkPlanted = (file, plant) => {
  const path = join(copy, file);
  const original = readFileSync(path, "utf8");
  const planted = plant(original);
  assert.notEqual(planted, original, `nothing was planted in ${file}`);
  writeFileSync(path, planted);
  try {
    return check();
  } finally {
    writeFileSync(path, original);
  }
};

const assertFails = ({ status, stderr }, file, fix) => {
  assert.notEqual(status, 0, `the planted bug in ${file} passed`);
  const reported = stderr.split("\n").some((line) => line.startsWith(`FAIL ${file}:`) && line.includes(fix));
  assert.ok(reported, `no line for ${file} with "${fix}" in:\n${stderr}`);
};

const plantedBugs = [
  {
    bug: "a playbook step runs the merge command",
    file: "skills/vistack/playbooks/bug-fix.md",
    plant: (text) => text.replace(/^1\. .*$/m, "$& Once checks pass, run `gh pr merge`."),
    fix: "Merge boundary",
  },
  {
    bug: "a read-only agent gains Write",
    file: "agents/reviewer.md",
    plant: (text) => text.replace(/^tools: .*$/m, "$&, Write"),
    fix: "remove it from tools:",
  },
  {
    bug: "a read-only agent loses its tools line",
    file: "agents/analyst.md",
    plant: (text) => text.replace(/^tools: .*\n/m, ""),
    fix: "add a tools: line",
  },
  {
    bug: "an agent loses its effort",
    file: "agents/planner.md",
    plant: (text) => text.replace(/^effort: .*\n/m, ""),
    fix: "add effort:",
  },
  {
    bug: "AGENTS.md drifts from CLAUDE.md",
    file: "AGENTS.md",
    plant: (text) => text.replace("application", "program"),
    fix: "cp CLAUDE.md AGENTS.md",
  },
  {
    bug: "a script carries the merge command",
    file: "scripts/install-aliases.mjs",
    plant: (text) => `${text}\nexport const planted = "gh pr merge";\n`,
    fix: "Merge boundary",
  },
  {
    bug: "a host manifest version differs",
    file: ".codex-plugin/plugin.json",
    plant: (text) => text.replace(/"version": "[^"]+"/, '"version": "0.0.0"'),
    fix: "differs from .claude-plugin/plugin.json",
  },
];

describe("check-playbooks", () => {
  test("the clean copy passes", () => {
    const { status, stderr } = check();
    assert.equal(status, 0, stderr);
  });

  for (const { bug, file, plant, fix } of plantedBugs) {
    test(`fails when ${bug}`, () => assertFails(checkPlanted(file, plant), file, fix));
  }

  test("a sentence passes only when it forbids the merge command", () => {
    const guide = "docs/guide/usage.md";
    const append = (sentence) => checkPlanted(guide, (text) => `${text}\n${sentence}\n`);
    assertFails(append("Run `gh pr merge` when no check fails."), guide, "Merge boundary");
    const forbidden = append("Never run `gh pr merge`.");
    assert.equal(forbidden.status, 0, forbidden.stderr);
  });
});
