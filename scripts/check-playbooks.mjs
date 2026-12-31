#!/usr/bin/env node

import { lstat, readdir, readFile } from "node:fs/promises";
import { join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { countTokens } from "../skills/token-guard/scripts/token-guard.mjs";

const scriptDirectory = resolve(fileURLToPath(new URL(".", import.meta.url)));
const repositoryRoot = resolve(scriptDirectory, "..");
const skillsRoot = join(repositoryRoot, "skills");
const routerPath = join(skillsRoot, "vistack", "SKILL.md");
const errors = [];

const contents = new Map();
const read = async (path) => {
  if (!contents.has(path)) contents.set(path, await readFile(path, "utf8"));
  return contents.get(path);
};
const display = (path) => relative(repositoryRoot, path);
const fail = (path, message) => errors.push(`${display(path)}: ${message}`);

const validName = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const frontmatter = (content, path) => {
  if (!content.startsWith("---\n")) {
    fail(path, "missing frontmatter");
    return null;
  }
  const end = content.indexOf("\n---", 4);
  if (end === -1) {
    fail(path, "frontmatter is not closed");
    return null;
  }
  const fields = new Map();
  for (const line of content.slice(4, end).split(/\r?\n/)) {
    const match = line.match(/^([a-z][a-z-]*):\s*(.*)$/);
    if (match) fields.set(match[1], match[2].replace(/^['"]|['"]$/g, ""));
  }
  for (const field of ["name", "description"]) {
    if (!fields.has(field) || fields.get(field) === "") fail(path, `frontmatter lacks ${field}`);
  }
  return fields;
};

const contracts = new Map();
async function checkContract(path, name) {
  let content;
  try {
    content = await read(path);
  } catch {
    fail(path, "missing or unreadable contract");
    return;
  }
  const fields = frontmatter(content, path);
  if (!fields) return;
  if (!validName.test(name) || fields.get("name") !== name) fail(path, "frontmatter name must match the kebab-case file or directory name");
  const tokens = countTokens(Buffer.from(content));
  if (tokens > 5000) fail(path, `about ${tokens} tokens, move optional detail to references to stay within 5,000`);
  contracts.set(display(path), tokens);
  return fields;
}

const skills = (await readdir(skillsRoot, { withFileTypes: true })).filter(entry => entry.isDirectory() && !entry.name.startsWith("."));
for (const { name } of skills) await checkContract(join(skillsRoot, name, "SKILL.md"), name);
const agentsRoot = join(repositoryRoot, "agents");
const agents = (await readdir(agentsRoot)).filter(name => name.endsWith(".md"));
const editTools = ["Write", "Edit", "MultiEdit", "NotebookEdit"];
for (const file of agents) {
  const path = join(agentsRoot, file);
  const fields = await checkContract(path, file.slice(0, -3));
  if (!fields) continue;
  if (!fields.get("model")) fail(path, "frontmatter lacks model; add model: with the default this agent runs on");
  // haiku takes no effort, and the coordinator's seat is the main session.
  const effortless = fields.get("model") === "haiku" || fields.get("name") === "coordinator";
  if (!fields.get("effort") && !effortless) fail(path, "frontmatter lacks effort; add effort: (only haiku agents and the coordinator take none)");
  if (!fields.get("description")?.includes("Read-only")) continue;
  const tools = fields.get("tools")?.split(/[\s,[\]"']+/).filter(Boolean) ?? [];
  if (tools.length === 0) fail(path, `a Read-only agent with no tools gets every tool; add a tools: line without ${editTools.join(", ")}`);
  for (const tool of editTools) {
    if (tools.includes(tool)) fail(path, `a Read-only agent lists ${tool}; remove it from tools:`);
  }
}

const playbooksDirectory = join(skillsRoot, "vistack", "playbooks");
const playbookEntries = await readdir(playbooksDirectory, { withFileTypes: true });
const playbookNames = new Set();
for (const entry of playbookEntries) {
  if (!entry.isFile() || !entry.name.endsWith(".md")) continue;
  const path = join(playbooksDirectory, entry.name);
  const name = entry.name.slice(0, -3);
  playbookNames.add(name);
  const content = await read(path);
  if (!content.startsWith(`# Playbook: ${name}\n`)) fail(path, "H1 does not match filename");
  const steps = [...content.matchAll(/^(\d+)\.\s+/gm)].map((match) => Number(match[1]));
  if (steps.length === 0) fail(path, "has no numbered steps");
  steps.forEach((step, index) => {
    if (step !== index + 1) fail(path, `steps are not contiguous at ${step}`);
  });
  if (!content.includes("## Steps\n")) fail(path, "missing Steps heading");
  if (/\u2013|\u2014|[\u2018\u2019\u201c\u201d]/u.test(content)) {
    fail(path, "contains a long dash or curly quote");
  }
}

const router = await read(routerPath);
const routes = [...router.matchAll(/^\| `([a-z0-9-]+)` \|/gm)].map((match) => match[1]);
if (new Set(routes).size !== routes.length) fail(routerPath, "duplicate playbook route");
for (const name of routes) {
  if (!playbookNames.has(name)) fail(routerPath, `route has no playbook: ${name}`);
}
for (const name of playbookNames) {
  if (!routes.includes(name)) fail(routerPath, `playbook is not routed: ${name}`);
}

const pathReferences = new Map();
for (const root of [join(repositoryRoot, "skills"), join(repositoryRoot, "docs"), join(repositoryRoot, "agents")]) {
  const files = await walk(root);
  for (const path of files) {
    const content = await read(path);
    for (const match of content.matchAll(/`((?:skills|docs|agents)\/[a-zA-Z0-9_./-]+)`/g)) {
      pathReferences.set(match[1], path);
    }
  }
}
for (const [reference, source] of pathReferences) {
  if (reference.endsWith("/")) continue;
  const path = join(repositoryRoot, reference);
  if (!await exists(path)) fail(source, `referenced path does not exist: ${reference}`);
}

// Lints for mistakes agents repeated in this repo. Each error names the fix. An exception goes
// on the offending line: `lint-ok: <rule>; <reason>; expires YYYY-MM-DD; approved-by <name>`.
const lintRoots = ["agents", "commands", "docs", "integrations", "laya", "scripts", "skills"];
const lintFiles = [join(repositoryRoot, "CLAUDE.md"), join(repositoryRoot, "README.md")];
// laya/tests/ feeds the retired names to the code that rejects them; this file and its test list the patterns.
const unlinted = ["laya/tests", "scripts/check-playbooks.mjs", "scripts/check-playbooks.test.mjs"];
for (const root of lintRoots) {
  lintFiles.push(...await walkFiles(join(repositoryRoot, root), [".md", ".py", ".js", ".mjs"], unlinted));
}
const lintException = /lint-ok: ([a-z-]+); [^;]+; expires (\d{4}-\d{2}-\d{2}); approved-by \S+/;
const excepted = (line, rule, path, number) => {
  const match = line.match(lintException);
  if (!match || match[1] !== rule) return false;
  if (new Date(match[2]) < new Date()) fail(path, `line ${number}: lint-ok for ${rule} expired on ${match[2]}`);
  return true;
};

const ladderSource = await read(join(repositoryRoot, "laya", "engine.py"));
const ladder = [...(ladderSource.match(/^LADDER = \(([^)]*)\)/m)?.[1] ?? "").matchAll(/"([a-z-]+)"/g)].map((match) => match[1]);
if (ladder.length === 0) fail(join(repositoryRoot, "laya", "engine.py"), "LADDER tuple not found");
const ladderNames = ladder.map((tier) => tier[0].toUpperCase() + tier.slice(1));
const retired = [
  [/\b(?:nimble|tev1)\b/i, "an earlier Ollama decision model, no longer supported; the supported models are OLLAMA_MODELS in laya/ollama_models.py"],
  [/laya[-_]mlx|\bMLXBackend\b|convaiinnovations/i, "the Laya-MLX tier was removed; the tiers are LADDER in laya/engine.py"],
  [/clef[-_]server|clef-(?:start|stop)|(?<!@cf\/)Cloudflare\/clef-flash|setup --clef/i, "the Hugging Face Clef server was removed; clef-flash runs on Ollama (OLLAMA_MODELS in laya/ollama_models.py)"],
  [/\bkev\b|kev[-_]url|host[-_]llm|laya-setup/i, "the Kev and host-CLI tiers were removed; the tiers are LADDER in laya/engine.py"],
  [/VISTACK_LAYA_(?:MODEL|PYTHON|HOST|KEV|CLEF|WORKDIR)\b/, "an obsolete variable; laya/config.py reports leftovers under `obsolete`"],
];
const mainSessionWork = [
  /\bmain session (?:also |then |itself )?(?:writes?|wrote|edits?|implements?|ships?|fixes|renders?)\b/gi,
  /\b(?:written|rendered|implemented|fixed|captured|recorded|built|edited|made)\b[^.;|]*\bdirectly by the main session\b/gi,
  /\bOPUS [\d.]+ WORKS\b/gi,
  /\b(?:QA|qa-video|recording|screenshots?|videos?)\b[^.;|]*\b(?:stays?|runs?|run) (?:inline|in the thread|in the main session)\b/gi,
];

for (const path of lintFiles) {
  const content = await read(path);
  const lines = content.split("\n");
  lines.forEach((line, index) => {
    for (const [pattern, fix] of retired) {
      const match = line.match(pattern);
      if (match && !excepted(line, "retired", path, index + 1)) fail(path, `line ${index + 1}: \`${match[0]}\`: ${fix}`);
    }
  });
  if (!path.endsWith(".md")) continue;

  // A tier list in a command description must name exactly the tiers in LADDER.
  const description = display(path).startsWith("commands/decisions-") ? content.match(/^description: "[^"]*\(([^)]*)\)/m) : null;
  if (description && description[1].split(/,\s*/).join(",") !== ladderNames.join(",")) {
    fail(path, `description lists (${description[1]}); LADDER in laya/engine.py is (${ladderNames.join(", ")})`);
  }

  // `node --test <dir>` loads the directory as a module on Node 24 and runs no tests.
  lines.forEach((line, index) => {
    for (const match of line.matchAll(/node --test((?:\s+[^\s`]+)+)/g)) {
      const directory = match[1].trim().split(/\s+/).find((argument) => !argument.startsWith("-") && !argument.includes("*") && !/\.[cm]?[jt]s$/.test(argument));
      if (directory && !excepted(line, "node-test", path, index + 1)) {
        fail(path, `line ${index + 1}: \`node --test ${directory}\` runs no tests on Node 24; use scripts/verify.sh or \`node --test ${directory.replace(/\/$/, "")}/*.test.mjs\``);
      }
    }
  });

  // "from the plugin root" names where the script path resolves, never the working directory.
  const units = unitsOf(lines);
  for (const { number, text } of units) {
    for (const sentence of text.split(/(?<=[.;!?])\s+/)) {
      if (/from the plugin root/i.test(sentence) && !/resolv/i.test(sentence) && !excepted(sentence, "plugin-root", path, number)) {
        fail(path, `line ${number}: "${sentence.slice(0, 70)}..." reads as a working-directory change; say the path resolves from the plugin root while the working directory stays in the consuming repository (skills/vistack/references/host-adapters.md)`);
      }
    }
  }

  // The main session runs no work an owning role owns: code goes to the tier owner, QA to a background qa-verifier lane.
  for (const { text, starts } of units) {
    for (const pattern of mainSessionWork) {
      for (const match of text.matchAll(pattern)) {
        if (/\b(?:never|not|no)\b|n't/i.test(match[0])) continue;
        const number = starts.findLast(([offset]) => offset <= match.index)[1];
        if (!excepted(lines[number - 1], "main-session-work", path, number)) {
          fail(path, `line ${number}: \`${match[0]}\` gives the main session work an owning role owns; dispatch code to its tier owner and QA to a background qa-verifier lane (skills/coordinate/SKILL.md, Dispatch rules)`);
        }
      }
    }
  }
}

// viStack stops at ready to merge: prose passes only when its sentence forbids the command, code never does.
const mergeCommand = /\bgh["',[\s]+pr["',\s]+merge\b|\bgh["',[\s]+api\b[^`\n]*?\/merge\b|enablePullRequestAutoMerge|mergePullRequest/g;
const sentenceBreak = /(?<=[.;!?])\s+/;
const forbids = (text, offset) => {
  const before = text.slice(0, offset).split(sentenceBreak).at(-1);
  const sentence = before + text.slice(offset).split(sentenceBreak)[0];
  return /\b(?:never|do not|don't|must not|may not|cannot)\b/i.test(before) || /\b(?:off[ -]limits|forbidden)\b/i.test(sentence);
};
const mergeFiles = new Set(lintFiles);
for (const root of [...lintRoots, "prwatch", "hooks"]) {
  for (const path of await walkFiles(join(repositoryRoot, root), [".md", ".py", ".js", ".mjs", ".ts", ".tsx"], unlinted)) mergeFiles.add(path);
}
for (const path of mergeFiles) {
  const prose = path.endsWith(".md");
  const lines = (await read(path)).split("\n");
  const units = prose ? unitsOf(lines) : lines.map((text, index) => ({ text, starts: [[0, index + 1]] }));
  for (const { text, starts } of units) {
    for (const match of text.matchAll(mergeCommand)) {
      if (prose && forbids(text, match.index)) continue;
      const number = starts.findLast(([offset]) => offset <= match.index)[1];
      if (excepted(lines[number - 1], "merge-command", path, number)) continue;
      const fix = prose ? "remove it or forbid it in the same sentence" : "remove it";
      fail(path, `line ${number}: \`${match[0]}\` merges a PR and viStack stops at ready to merge; ${fix} (skills/vistack/SKILL.md, Merge boundary)`);
    }
  }
}

// AGENTS.md is what Codex and OpenCode read, so a partial copy gives them different rules.
const agentsGuide = join(repositoryRoot, "AGENTS.md");
const guides = await Promise.all([agentsGuide, join(repositoryRoot, "CLAUDE.md")].map((path) => readFile(path).catch(() => null)));
if (!guides[0] || !guides[1] || !guides[0].equals(guides[1])) fail(agentsGuide, "differs from CLAUDE.md; run `cp CLAUDE.md AGENTS.md`");

// The engine's cc-plugin-sec-default routes these events past a user-tier plugin, so a hook on one
// never runs and the engine reports it skipped every session (see the host facts in CLAUDE.md).
const bypassedEvent = /\bon\(\s*['"`](classic\.[A-Za-z]+|skill\.prompt|prompt\.(?:section|context|compose)|attribution\.text|settings\.read)['"`]/g;
for (const path of await walkFiles(join(repositoryRoot, "hooks"), [".ts", ".tsx"], [])) {
  const lines = (await read(path)).split("\n");
  lines.forEach((line, index) => {
    for (const match of line.matchAll(bypassedEvent)) {
      if (excepted(line, "bypassed-hook", path, index + 1)) continue;
      fail(path, `line ${index + 1}: \`on('${match[1]}')\` never runs for a user-tier plugin, because cc-plugin-sec-default bypasses it; read the same data from tool.call, prompt.submit, turn.*, agent.spawn, or session.* instead (CLAUDE.md, Rules and what enforces them)`);
    }
  });
}

// The README repeats the release version, so every host manifest and that line must agree.
const manifestPaths = [".claude-plugin", ".codex-plugin", ".grok-plugin"].map((host) => join(repositoryRoot, host, "plugin.json"));
const versions = await Promise.all(manifestPaths.map(async (path) => [path, JSON.parse(await read(path)).version]));
const release = versions[0][1];
for (const [path, version] of versions) {
  if (version !== release) fail(path, `version ${version} differs from .claude-plugin/plugin.json ${release}`);
}
const readmePath = join(repositoryRoot, "README.md");
const readmeVersion = (await read(readmePath)).match(/^\*\*Version:\*\* `(\d+\.\d+\.\d+)`$/m)?.[1];
if (readmeVersion !== release) fail(readmePath, `version line reads ${readmeVersion ?? "nothing"}; .claude-plugin/plugin.json is ${release}`);

if (errors.length > 0) {
  for (const error of errors) console.error(`FAIL ${error}`);
  process.exitCode = 1;
} else {
  console.log(`PASS ${playbookNames.size} playbooks / ${skills.length} skills / ${agents.length} agents`);
  if (process.argv.includes("--prompt-cost")) {
    for (const [path, tokens] of [...contracts].sort((a, b) => b[1] - a[1])) console.log(`${tokens}\t${path}`);
  }
}

// A table row is one unit; consecutive lines of prose join, keeping the line each offset starts on.
function unitsOf(lines) {
  const units = [];
  let paragraph = null;
  lines.forEach((line, index) => {
    const row = line.trimStart().startsWith("|");
    if (row || line.trim() === "") {
      if (paragraph) units.push(paragraph);
      paragraph = null;
      if (row) units.push({ number: index + 1, text: line, starts: [[0, index + 1]] });
    } else if (paragraph) {
      paragraph.starts.push([paragraph.text.length + 1, index + 1]);
      paragraph.text += ` ${line.trim()}`;
    } else {
      paragraph = { number: index + 1, text: line.trim(), starts: [[0, index + 1]] };
    }
  });
  if (paragraph) units.push(paragraph);
  return units;
}

async function exists(path) {
  try {
    await lstat(path);
    return true;
  } catch {
    return false;
  }
}

async function walk(directory) {
  const entries = await readdir(directory, { withFileTypes: true });
  const files = [];
  for (const entry of entries) {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) files.push(...await walk(path));
    else if (entry.isFile() && entry.name.endsWith(".md")) files.push(path);
  }
  return files;
}

async function walkFiles(directory, extensions, skipped) {
  const entries = await readdir(directory, { withFileTypes: true });
  const files = [];
  for (const entry of entries) {
    const path = join(directory, entry.name);
    if (skipped.includes(display(path)) || entry.name === "__pycache__" || entry.name === "node_modules") continue;
    if (entry.isDirectory()) files.push(...await walkFiles(path, extensions, skipped));
    else if (entry.isFile() && extensions.some((extension) => entry.name.endsWith(extension))) files.push(path);
  }
  return files;
}
