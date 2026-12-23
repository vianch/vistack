#!/usr/bin/env node
import { lstatSync, readdirSync, readlinkSync, realpathSync, renameSync, statSync, unlinkSync } from "node:fs";
import { dirname, join } from "node:path";

const instructionNames = ["CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", "AGENTS.override.md", ".claude", ".codex", ".mcp.json"];
const suffix = ".untrusted";
const usage = [
  "usage: node neutralize-checkout.mjs <checkout>",
  `Renames ${instructionNames.join(", ")} at any depth of an untrusted checkout to <name>${suffix}.`,
  "Removes every symbolic link that leads outside the checkout or into its .git, or that does not resolve.",
  "stdout: one JSON list of { from, removedLinkTo } and { from, to }, relative to the checkout; stderr: what is left and why.",
  "exit codes: 0 none left; 1 an entry, a link, or an unreadable folder is left; 2 refused, nothing changed.",
].join("\n");

// APFS also opens `AGENT\u017f.md` (a long s) as AGENTS.md; NFKC folds that letter, toLowerCase does not.
const folded = (name) => name.normalize("NFKC").toLowerCase();
const foldedNames = new Set(instructionNames.map(folded));

const entryAt = (path) => lstatSync(path, { throwIfNoEntry: false });

const renameAside = (folder, name) => {
  let target = `${name}${suffix}`;
  for (let copy = 2; entryAt(join(folder, target)); copy += 1) target = `${name}${suffix}.${copy}`;
  renameSync(join(folder, name), join(folder, target));
  return target;
};

const isSameFolder = (left, right) => {
  const [first, second] = [left, right].map((path) => statSync(path, { bigint: true }));
  return first.dev === second.dev && first.ino === second.ino;
};

const contains = (folder, path) => isSameFolder(folder, path) || (dirname(path) !== path && contains(folder, dirname(path)));

// The kernel follows `linked/..` to the target's parent; realpathSync, like many tools, collapses it first.
const resolvers = [realpathSync.native, realpathSync];

const staysInside = (checkout, link) => {
  try {
    return resolvers.map((resolve) => resolve(link)).every((target) => contains(checkout, target) && !contains(join(checkout, ".git"), target));
  } catch {
    return false;
  }
};

const neutralize = (checkout) => {
  const changed = [];
  const left = new Map();
  const attempt = (path, action) => {
    try {
      return action();
    } catch (error) {
      left.set(path, error.code ?? error.message);
      return undefined;
    }
  };
  const linksIn = (folder) =>
    (attempt(folder || ".", () => readdirSync(join(checkout, folder), { withFileTypes: true })) ?? []).flatMap((entry) => {
      const path = join(folder, entry.name);
      const isLink = entry.isSymbolicLink();
      const isFolder = entry.isDirectory() && path !== ".git";
      if ((isLink || isFolder) && entry.name.includes("\ufffd")) left.set(path, "the name does not decode");
      if (isLink) return [path];
      return isFolder ? linksIn(path) : [];
    });
  const removeLink = (path) => {
    const link = join(checkout, path);
    const removedLinkTo = readlinkSync(link);
    unlinkSync(link);
    changed.push({ from: path, removedLinkTo });
  };
  const visit = (folder, originalFolder) => {
    const absolute = join(checkout, folder);
    const entries = attempt(originalFolder || ".", () => readdirSync(absolute, { withFileTypes: true }));
    if (!entries) return;
    for (const entry of entries) {
      const isGitData = folder === "" && entry.name === ".git";
      if (isGitData) continue;
      const from = join(originalFolder, entry.name);
      const aside = foldedNames.has(folded(entry.name)) ? attempt(from, () => renameAside(absolute, entry.name)) : undefined;
      const to = join(folder, aside ?? entry.name);
      if (aside) changed.push({ from, to });
      if (entry.isDirectory()) visit(to, from);
    }
    for (const name of instructionNames) {
      const path = join(originalFolder, name);
      if (attempt(path, () => entryAt(join(absolute, name))) && !left.has(path)) left.set(path, "still resolves");
    }
  };
  const outsideLinks = linksIn("").filter((path) => !staysInside(checkout, join(checkout, path)));
  outsideLinks.forEach((path) => attempt(path, () => removeLink(path)));
  visit("", "");
  return { changed, left };
};

const refusalFor = (args) => {
  const [checkout] = args;
  if (args.length !== 1 || checkout.startsWith("-")) return usage;
  if (!entryAt(checkout)?.isDirectory()) return `refused: ${JSON.stringify(checkout)} is not a directory`;
  if (!entryAt(join(checkout, ".git"))) return `refused: ${JSON.stringify(checkout)} has no .git entry, so it is not a checkout`;
  if (contains(checkout, process.cwd())) return "refused: the checkout is, or contains, the working directory; run this from the consuming repository";
  return null;
};

const say = (text) => process.stderr.write(`neutralize-checkout: ${text}\n`);

const args = process.argv.slice(2);
const refusal = refusalFor(args);
if (refusal) {
  say(refusal);
  process.exitCode = 2;
} else {
  const { changed, left } = neutralize(args[0]);
  process.stdout.write(`${JSON.stringify(changed, null, 2)}\n`);
  left.forEach((reason, path) => say(`left in place: ${JSON.stringify(path)} (${reason})`));
  process.exitCode = left.size ? 1 : 0;
}
