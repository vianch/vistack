import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("./worktree-audit.sh", import.meta.url));

const stubGit = (main, spaced) => `#!/bin/sh
case "$1 $2" in "worktree list") printf 'worktree ${main}\\nHEAD aaaaaaa\\nbranch refs/heads/main\\n\\nworktree ${spaced}\\nHEAD bbbbbbb\\nbranch refs/heads/feat/x\\n\\n'; exit 0;; esac
[ "$1" = -C ] || { echo "unexpected git $*" >&2; exit 64; }
directory="$2"; shift 2
case "$directory" in "${main}"|"${spaced}") ;; *) exit 128;; esac
case "$1" in
  rev-parse) if [ "$directory" = "${main}" ]; then echo aaaaaaa; else echo bbbbbbb; fi;;
  symbolic-ref) if [ "$directory" = "${main}" ]; then echo main; else echo feat/x; fi;;
  log) date +%s;;
  status) if [ "$directory" = "${main}" ]; then :; else printf ' M a.ts\\n?? b.ts\\n'; fi;;
  show-ref) [ "$directory" = "${main}" ];;
  *) echo "unexpected git $*" >&2; exit 64;;
esac
`;

test("a worktree whose path holds a space is audited under its whole path", async (t) => {
  const home = await mkdtemp(join(tmpdir(), "worktree-audit-"));
  t.after(() => rm(home, { recursive: true, force: true }));
  const main = join(home, "app");
  const spaced = join(home, "my slices", "feat x");
  const bin = join(home, "bin");
  await Promise.all([main, spaced, bin].map((directory) => mkdir(directory, { recursive: true })));
  await writeFile(join(bin, "git"), stubGit(main, spaced), { mode: 0o700 });

  const ran = spawnSync("bash", [script, main], { encoding: "utf8", env: { HOME: home, PATH: `${bin}:/usr/bin:/bin` } });

  assert.equal(ran.stderr, "");
  assert.equal(ran.status, 0);
  assert.deepEqual(ran.stdout.trim().split("\n").slice(1).map((line) => line.split("\t")), [
    [main, "main", "aaaaaaa", "0d", "clean", "tracked"],
    [spaced, "feat/x", "bbbbbbb", "0d", "dirty:2", "no-remote"],
  ]);
});
