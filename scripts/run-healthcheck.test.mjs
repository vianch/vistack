import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, describe, test } from "node:test";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("./run-healthcheck.sh", import.meta.url));
const scratch = mkdtempSync(join(tmpdir(), "run-healthcheck-test-"));
after(() => rmSync(scratch, { force: true, recursive: true }));

const fakeHost = `#!/bin/sh
printf '%s\\n' "$(basename "$0")" "$@" >"$FAKE_RECORD"
last_message=""
while [ "$#" -gt 0 ]; do
  [ "$1" != -o ] || last_message="$2"
  shift
done
if [ -n "$last_message" ]; then printf '%s' "$FAKE_REPORT" >"$last_message"; else printf '%s' "$FAKE_REPORT"; fi
`;

const sandbox = () => {
  const root = mkdtempSync(join(scratch, "case-"));
  const bin = join(root, "bin");
  mkdirSync(bin);
  ["claude", "codex", "opencode"].forEach((name) => writeFileSync(join(bin, name), fakeHost, { mode: 0o755 }));
  const record = join(root, "record");
  const reports = join(root, "reports");
  const run = (args, report = "one finding\n") =>
    spawnSync(script, args, {
      encoding: "utf8",
      env: { FAKE_RECORD: record, FAKE_REPORT: report, HOME: root, PATH: `${bin}:/usr/bin:/bin`, VISTACK_HEALTHCHECK_DIR: reports },
    });
  const started = () => (existsSync(record) ? readFileSync(record, "utf8").trim().split("\n") : null);
  return { reports, run, started };
};

describe("run-healthcheck.sh", () => {
  test("opencode is refused with exit 64 before it starts, because it has no read-only run", () => {
    const box = sandbox();
    const result = box.run(["routine-healthcheck", "opencode"]);
    assert.equal(result.status, 64, result.stderr);
    assert.match(result.stderr, /opencode/);
    assert.match(result.stderr, /read-only/);
    assert.match(result.stderr, /claude or codex/);
    assert.equal(box.started(), null);
    assert.equal(existsSync(box.reports), false);
  });

  const readOnlyFlags = { claude: ["--permission-mode", "plan"], codex: ["--sandbox", "read-only"] };
  Object.entries(readOnlyFlags).forEach(([host, [flag, value]]) => {
    test(`${host} runs read-only and its report is saved`, () => {
      const box = sandbox();
      const result = box.run(["transcript-healthcheck", host]);
      assert.equal(result.status, 0, result.stderr);
      const [name, ...args] = box.started();
      assert.equal(name, host);
      assert.equal(args[args.indexOf(flag) + 1], value);
      const [report] = readdirSync(box.reports);
      assert.match(report, /^transcript-healthcheck-\d{4}-\d{2}-\d{2}\.md$/);
      assert.equal(readFileSync(join(box.reports, report), "utf8"), "one finding\n");
    });

    test(`a quiet ${host} run leaves no report`, () => {
      const box = sandbox();
      assert.equal(box.run(["routine-healthcheck", host], " \n").status, 0);
      assert.equal(existsSync(box.reports), false);
    });
  });

  test("an unknown routine or host exits 64 and starts nothing", () => {
    for (const args of [["nightly", "claude"], ["routine-healthcheck", "other"]]) {
      const box = sandbox();
      const result = box.run(args);
      assert.equal(result.status, 64);
      assert.match(result.stderr, /unknown/);
      assert.equal(box.started(), null);
    }
  });
});
