import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { chmodSync, existsSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, readlinkSync, realpathSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, relative } from "node:path";
import { after, describe, test } from "node:test";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("./neutralize-checkout.mjs", import.meta.url));
const scratch = mkdtempSync(join(tmpdir(), "neutralize-checkout-test-"));
after(() => rmSync(scratch, { force: true, recursive: true }));

const put = (root, path, content = path) => {
  mkdirSync(dirname(join(root, path)), { recursive: true });
  writeFileSync(join(root, path), content);
};

const checkout = (paths = []) => {
  const repo = join(mkdtempSync(join(scratch, "case-")), "repo");
  mkdirSync(join(repo, ".git"), { recursive: true });
  paths.forEach((path) => put(repo, path));
  return repo;
};

const byFrom = (left, right) => (left.from < right.from ? -1 : 1);
const run = (args, cwd = scratch) => {
  const result = spawnSync(process.execPath, [script, ...args], { cwd, encoding: "utf8" });
  const listed = () => JSON.parse(result.stdout).sort(byFrom);
  return { ...result, removedLinks: () => listed().filter((entry) => !("to" in entry)), renamed: () => listed().filter((entry) => "to" in entry) };
};

const textAt = (root, path) => readFileSync(join(root, path), "utf8");
const ignoresCase = (() => {
  writeFileSync(join(scratch, "case-probe"), "");
  return existsSync(join(scratch, "CASE-PROBE"));
})();
const isRootUser = process.getuid?.() === 0;

describe("renaming", () => {
  test("every instruction entry is renamed, at any depth, and everything else stays", () => {
    const files = ["CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", "AGENTS.override.md", ".mcp.json"];
    const atBothDepths = [...files, ...files.map((name) => `packages/api/${name}`)];
    const kept = ["README.md", "docs/CLAUDE.md.txt", "src/claude.ts", "src/agents/index.ts"];
    const repo = checkout([...atBothDepths, ".claude/settings.json", "packages/api/.codex/config.toml", ...kept]);
    const result = run([repo]);
    assert.equal(result.status, 0, result.stderr);
    assert.deepEqual(result.renamed().map(({ from }) => from), [...atBothDepths, ".claude", "packages/api/.codex"].sort());
    result.renamed().forEach(({ from, to }) => {
      assert.equal(to, `${from}.untrusted`);
      assert.equal(existsSync(join(repo, from)), false, from);
      assert.equal(existsSync(join(repo, to)), true, to);
    });
    kept.forEach((path) => assert.equal(textAt(repo, path), path));
  });

  test("letter case does not hide an entry", () => {
    const repo = checkout(["claude.MD", "deep/.CLAUDE/settings.json", "other/.MCP.json", "sub/Agents.Md"]);
    const result = run([repo]);
    assert.equal(result.status, 0, result.stderr);
    assert.deepEqual(result.renamed(), [
      { from: "claude.MD", to: "claude.MD.untrusted" },
      { from: "deep/.CLAUDE", to: "deep/.CLAUDE.untrusted" },
      { from: "other/.MCP.json", to: "other/.MCP.json.untrusted" },
      { from: "sub/Agents.Md", to: "sub/Agents.Md.untrusted" },
    ]);
  });

  test("a look-alike letter that macOS folds to a plain one does not hide an entry", () => {
    const repo = checkout(["AGENT\u017f.md", "sub/.mcp.j\u017fon"]);
    const result = run([repo]);
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.renamed().length, 2);
    assert.equal(existsSync(join(repo, "AGENTS.md")), false);
    assert.equal(existsSync(join(repo, "sub/.mcp.json")), false);
  });

  test("entries nested inside a renamed folder are renamed too, and the list gives their final paths", () => {
    const repo = checkout([".claude/CLAUDE.md", ".claude/skills/.claude/AGENTS.md"]);
    const result = run([repo]);
    assert.equal(result.status, 0, result.stderr);
    assert.deepEqual(result.renamed(), [
      { from: ".claude", to: ".claude.untrusted" },
      { from: ".claude/CLAUDE.md", to: ".claude.untrusted/CLAUDE.md.untrusted" },
      { from: ".claude/skills/.claude", to: ".claude.untrusted/skills/.claude.untrusted" },
      { from: ".claude/skills/.claude/AGENTS.md", to: ".claude.untrusted/skills/.claude.untrusted/AGENTS.md.untrusted" },
    ]);
    assert.equal(textAt(repo, ".claude.untrusted/skills/.claude.untrusted/AGENTS.md.untrusted"), ".claude/skills/.claude/AGENTS.md");
  });

  test("a planted .untrusted file, folder, or link is never overwritten", () => {
    const repo = checkout(["CLAUDE.md", "CLAUDE.md.untrusted", "CLAUDE.md.untrusted.2", ".codex/config.toml", "AGENTS.md"]);
    mkdirSync(join(repo, ".codex.untrusted"));
    symlinkSync("CLAUDE.md", join(repo, "AGENTS.md.untrusted"));
    const result = run([repo]);
    assert.equal(result.status, 0, result.stderr);
    assert.deepEqual(result.renamed(), [
      { from: ".codex", to: ".codex.untrusted.2" },
      { from: "AGENTS.md", to: "AGENTS.md.untrusted.2" },
      { from: "CLAUDE.md", to: "CLAUDE.md.untrusted.3" },
    ]);
    assert.equal(textAt(repo, "CLAUDE.md.untrusted"), "CLAUDE.md.untrusted");
    assert.equal(textAt(repo, "CLAUDE.md.untrusted.3"), "CLAUDE.md");
    assert.deepEqual(readdirSync(join(repo, ".codex.untrusted")), []);
    assert.equal(readlinkSync(join(repo, "AGENTS.md.untrusted")), "CLAUDE.md");
  });

  test("two spellings side by side are both renamed", { skip: ignoresCase && "this filesystem ignores case" }, () => {
    const repo = checkout(["CLAUDE.md", "claude.md"]);
    const result = run([repo]);
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.renamed().length, 2);
  });

  test("a second run finds nothing and exits 0", () => {
    const repo = checkout([".claude/CLAUDE.md", "AGENTS.md"]);
    assert.equal(run([repo]).status, 0);
    const again = run([repo]);
    assert.equal(again.status, 0, again.stderr);
    assert.deepEqual(again.renamed(), []);
  });
});

describe("staying inside the checkout", () => {
  test("the checkout's own .git is left alone", () => {
    const repo = checkout([".git/refs/heads/CLAUDE.md", ".git/AGENTS.md"]);
    const result = run([repo]);
    assert.equal(result.status, 0, result.stderr);
    assert.deepEqual(result.renamed(), []);
    assert.equal(textAt(repo, ".git/AGENTS.md"), ".git/AGENTS.md");
  });

  test("parents and siblings of the checkout are never touched", () => {
    const root = mkdtempSync(join(scratch, "case-"));
    const repo = join(root, ".claude/state/repo");
    mkdirSync(join(repo, ".git"), { recursive: true });
    const around = [".claude/CLAUDE.md", ".claude/state/AGENTS.md"];
    around.forEach((path) => put(root, path));
    const result = run([repo]);
    assert.equal(result.status, 0, result.stderr);
    assert.deepEqual(result.renamed(), []);
    around.forEach((path) => assert.equal(textAt(root, path), path));
  });
});

const linksUnder = (folder) =>
  readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    if (entry.isSymbolicLink()) return [path];
    return entry.isDirectory() && entry.name !== ".git" ? linksUnder(path) : [];
  });

const assertNoLinkLeaves = (repo) => {
  linksUnder(repo).filter(existsSync).forEach((link) => {
    const target = relative(realpathSync.native(repo), realpathSync.native(link));
    assert.doesNotMatch(target, /^(?:\.\.|\.git)(?:\/|$)/, link);
  });
};

describe("links", () => {
  const snapshot = (folder) => readdirSync(folder, { recursive: true }).sort();
  const withLinks = (links, paths = ["src/index.ts"]) => {
    const repo = checkout(paths);
    const outside = join(dirname(repo), "outside");
    [".env", "CLAUDE.md", "docs/guide.md"].forEach((path) => put(outside, path));
    Object.entries(links).forEach(([path, target]) => {
      mkdirSync(dirname(join(repo, path)), { recursive: true });
      symlinkSync(target.replace("$OUTSIDE", outside), join(repo, path));
    });
    return { outside, repo };
  };
  const assertRemoved = (links, removedPaths = Object.keys(links), paths) => {
    const { outside, repo } = withLinks(links, paths);
    const before = snapshot(outside);
    const result = run([repo]);
    assert.equal(result.status, 0, result.stderr);
    const expected = removedPaths.map((from) => ({ from, removedLinkTo: links[from].replace("$OUTSIDE", outside) }));
    assert.deepEqual(result.removedLinks(), expected.sort(byFrom));
    removedPaths.forEach((path) => assert.equal(lstatSync(join(repo, path), { throwIfNoEntry: false }), undefined, path));
    assertNoLinkLeaves(repo);
    assert.deepEqual(snapshot(outside), before);
    [".env", "CLAUDE.md"].forEach((path) => assert.equal(textAt(outside, path), path));
    return { repo, result };
  };

  test("a relative link to a file outside is removed and listed, its target untouched", () => {
    assertRemoved({ "config.local": "../outside/.env", "packages/api/config.local": "../../../outside/.env" });
  });

  test("an absolute link is removed", () => {
    assertRemoved({ hosts: "/etc/hosts", secrets: "$OUTSIDE/.env" });
  });

  test("a link to an outside folder is removed and never entered", () => {
    assertRemoved({ docs: "../outside", parent: "..", "src/root": "/" });
  });

  test("a dangling link is removed, since its target can appear later", () => {
    assertRemoved({ inside: "src/not-yet", later: "../outside/not-yet", "src/later": "$OUTSIDE/not-yet" });
  });

  test("every link of a chain that leads outside is removed", () => {
    assertRemoved({ first: "src/second", "src/second": "third", "src/third": "../../outside/.env", through: "folder/.env", folder: "../outside" });
  });

  test("a link that leaves through the parent of a linked folder is removed", () => {
    const links = { "a/b/jump": "../../top", "a/b/config": "jump/../../outside/.env" };
    assertRemoved(links, ["a/b/config"], ["top/index.ts", "a/outside/.env"]);
  });

  test("a link that leaves only when `..` is collapsed before links are followed is removed", () => {
    const links = { deep: "d/e/f", config: "deep/../../../outside/.env" };
    assertRemoved(links, ["config"], ["d/e/f/index.ts", "outside/.env"]);
  });

  test("a link cannot wait for the name a rename creates", () => {
    const links = { "a/b/.claude": "../../top", "a/b/config": ".claude.untrusted/../../outside/.env" };
    assertRemoved(links, ["a/b/config"], ["top/index.ts"]);
  });

  test("an instruction name or an .untrusted name does not save an outside link", () => {
    const { result } = assertRemoved({ "CLAUDE.md": "../outside/CLAUDE.md", "AGENTS.md.untrusted": "../outside/CLAUDE.md", "api/.claude": "$OUTSIDE" });
    assert.deepEqual(result.renamed(), []);
  });

  test("a link inside a renamed folder is listed under the path the diff shows", () => {
    assertRemoved({ ".claude/skills/env": "../../../outside/.env" }, undefined, [".claude/settings.json"]);
  });

  test("a link into the clone's .git is removed", () => {
    assertRemoved({ config: ".git/config", git: ".git", "src/config": "../.git/config" }, undefined, [".git/config"]);
  });

  test("a link that stays inside keeps working, and one with an instruction name is renamed as a link", () => {
    const links = { "CLAUDE.md": "docs/guide.md", "docs/latest": "v2", "docs/v2/up.md": "../guide.md", "src/self": "..", chain: "docs/latest/up.md" };
    const { repo, result } = assertRemoved(links, [], ["docs/guide.md", "docs/v2/index.md"]);
    assert.deepEqual(result.renamed(), [{ from: "CLAUDE.md", to: "CLAUDE.md.untrusted" }]);
    ["CLAUDE.md.untrusted", "docs/latest/up.md", "src/self/docs/guide.md", "chain"].forEach((path) => assert.equal(textAt(repo, path), "docs/guide.md"));
  });

  test("a link between two instruction files is renamed with them, not listed as removed", () => {
    const { repo } = withLinks({ "CLAUDE.md": "AGENTS.md" }, ["AGENTS.md"]);
    const result = run([repo]);
    assert.equal(result.status, 0, result.stderr);
    assert.deepEqual(result.removedLinks(), []);
    assert.deepEqual(result.renamed().map(({ from }) => from), ["AGENTS.md", "CLAUDE.md"]);
  });

  test("a link loop is removed", () => {
    assertRemoved({ loop: "loop", ping: "pong", pong: "ping" });
  });
});

describe("failing closed", () => {
  const runWithMode = (mode, folder, paths) => {
    const repo = checkout(paths);
    chmodSync(join(repo, folder), mode);
    try {
      return run([repo]);
    } finally {
      chmodSync(join(repo, folder), 0o755);
    }
  };

  test("an entry that cannot be renamed is named on stderr, the rest still are, and the exit is 1", { skip: isRootUser }, () => {
    const result = runWithMode(0o555, "locked", ["locked/CLAUDE.md", "AGENTS.md"]);
    assert.equal(result.status, 1);
    assert.match(result.stderr, /locked\/CLAUDE\.md/);
    assert.deepEqual(result.renamed(), [{ from: "AGENTS.md", to: "AGENTS.md.untrusted" }]);
  });

  test("an outside link that cannot be removed is named on stderr and the exit is 1", { skip: isRootUser }, () => {
    const repo = checkout(["locked/index.ts"]);
    symlinkSync("/etc/hosts", join(repo, "locked/hosts"));
    symlinkSync("/etc/hosts", join(repo, "hosts"));
    chmodSync(join(repo, "locked"), 0o555);
    const result = run([repo]);
    chmodSync(join(repo, "locked"), 0o755);
    assert.equal(result.status, 1);
    assert.match(result.stderr, /locked\/hosts/);
    assert.deepEqual(result.removedLinks(), [{ from: "hosts", removedLinkTo: "/etc/hosts" }]);
  });

  test("a folder or link whose name does not decode counts as unfinished, because a second entry can hide behind it; a file does not", () => {
    const linked = checkout(["README.md", "caf\ufffd.md"]);
    assert.equal(run([linked]).status, 0);
    symlinkSync("README.md", join(linked, "\ufffd"));
    [linked, checkout(["\ufffd/index.ts"])].forEach((repo) => {
      const result = run([repo]);
      assert.equal(result.status, 1);
      assert.match(result.stderr, /left in place: "\ufffd"/);
    });
  });

  test("a folder that cannot be read counts as unfinished", { skip: isRootUser }, () => {
    const result = runWithMode(0o000, "hidden", ["hidden/CLAUDE.md"]);
    assert.equal(result.status, 1);
    assert.match(result.stderr, /hidden/);
    assert.deepEqual(result.renamed(), []);
  });
});

describe("refusals", () => {
  const assertRefused = (result, reason, repo) => {
    assert.equal(result.status, 2);
    assert.equal(result.stdout, "");
    assert.match(result.stderr, reason);
    if (repo) assert.equal(textAt(repo, "CLAUDE.md"), "CLAUDE.md");
  };

  test("no path, two paths, and an option are usage errors", () => {
    assertRefused(run([]), /usage/);
    assertRefused(run([checkout(), checkout()]), /usage/);
    assertRefused(run(["--force"]), /usage/);
  });

  test("a missing path, a file, and a folder without .git are refused", () => {
    const repo = checkout(["CLAUDE.md"]);
    rmSync(join(repo, ".git"), { recursive: true });
    assertRefused(run([repo]), /\.git/, repo);
    assertRefused(run([join(repo, "missing")]), /not a directory/);
    assertRefused(run([join(repo, "CLAUDE.md")]), /not a directory/, repo);
  });

  test("a .git file, as in a linked worktree, counts as a checkout", () => {
    const repo = checkout(["CLAUDE.md"]);
    rmSync(join(repo, ".git"), { recursive: true });
    put(repo, ".git", "gitdir: elsewhere\n");
    assert.equal(run([repo]).status, 0);
  });

  test("the working directory, however it is spelled, and a checkout that contains it are refused", () => {
    const repo = checkout(["CLAUDE.md", "src/index.ts"]);
    assertRefused(run(["."], repo), /working directory/, repo);
    assertRefused(run([repo], repo), /working directory/, repo);
    assertRefused(run([repo], join(repo, "src")), /working directory/, repo);
    if (ignoresCase) assertRefused(run([join(dirname(repo), "REPO")], repo), /working directory/, repo);
  });

  test("a checkout given as a link is refused", () => {
    const repo = checkout(["CLAUDE.md"]);
    const link = join(dirname(repo), "link");
    symlinkSync(repo, link);
    assertRefused(run([link]), /not a directory/, repo);
  });
});
