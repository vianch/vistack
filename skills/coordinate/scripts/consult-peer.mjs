import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const claudeArgs = [
  "-p", "--safe-mode", "--strict-mcp-config", "--no-session-persistence", "--tools", "", "--output-format", "json",
];
const codexArgs = [
  "exec", "--json", "--ephemeral", "--sandbox", "read-only", "--ignore-user-config", "--skip-git-repo-check",
  "--disable", "shell_tool", "--disable", "apps", "--disable", "plugins", "--disable", "hooks",
  "--disable", "multi_agent", "--disable", "goals", "--disable", "image_generation", "--disable", "view_image",
  "-c", 'approval_policy="never"', "-c", 'web_search="disabled"', "-",
];

function claudeReply(stdout) {
  const result = JSON.parse(stdout);
  if (result?.type === "result" && result.subtype === "success" && result.is_error === false) {
    return result.result;
  }
}

function codexReply(stdout) {
  let reply;
  let completed = false;
  for (const line of stdout.trim().split("\n")) {
    const event = JSON.parse(line);
    if (event?.type === "turn.failed") return;
    if (event?.type === "turn.completed") completed = true;
    if (!completed && event?.type === "item.completed" && event.item?.type === "agent_message") {
      reply = event.item.text;
    }
  }
  if (completed) return reply;
}

function withStderrTail(message, stderr) {
  const tail = String(stderr ?? "").trim().slice(-300).replace(/\r?\n/g, " | ");
  return tail ? `${message}: ${tail}` : message;
}

function consult(peer, timeout) {
  const brief = readFileSync(0, "utf8");
  if (!brief.trim()) throw new Error("the brief is empty");
  if (process.env.CODEX_SANDBOX_NETWORK_DISABLED === "1") {
    throw new Error("the Codex sandbox blocks network access; rerun this command with network access allowed (escalated permissions or sandbox_workspace_write.network_access=true)");
  }
  const cwd = mkdtempSync(join(tmpdir(), "vistack-consult-"));
  try {
    const result = spawnSync(peer, peer === "claude" ? claudeArgs : codexArgs, {
      cwd,
      input: brief,
      encoding: "utf8",
      timeout: timeout * 1000,
      killSignal: "SIGKILL",
      maxBuffer: 4 * 1024 * 1024,
    });
    if (result.error?.code === "ENOENT") throw new Error(`${peer} not found on PATH`);
    if (result.error?.code === "ETIMEDOUT") throw new Error(withStderrTail(`${peer} timed out after ${timeout} seconds`, result.stderr));
    if (result.error) throw new Error(`${peer} process failed (${result.error.code})`);
    if (result.status !== 0) {
      const outcome = result.signal ? `was interrupted by ${result.signal}` : `exited with status ${result.status}`;
      throw new Error(withStderrTail(`${peer} ${outcome}`, result.stderr));
    }

    let reply;
    try {
      reply = peer === "claude" ? claudeReply(result.stdout) : codexReply(result.stdout);
    } catch (error) {
      if (!(error instanceof SyntaxError)) throw error;
      throw new Error(withStderrTail(`${peer} returned invalid JSON`, result.stderr));
    }
    if (typeof reply !== "string" || !reply.trim()) throw new Error(withStderrTail(`${peer} returned no completed reply`, result.stderr));
    return reply.trim();
  } finally {
    rmSync(cwd, { recursive: true, force: true });
  }
}

const [peer, flag, seconds, ...extra] = process.argv.slice(2);
const timeout = seconds === undefined ? 120 : Number(seconds);
try {
  if ((peer !== "claude" && peer !== "codex") || extra.length ||
      (flag !== undefined && (flag !== "--timeout" || !/^[0-9]+$/.test(seconds))) ||
      timeout < 1 || timeout > 300) {
    throw new Error("usage: node consult-peer.mjs <claude|codex> [--timeout SECONDS] < brief.txt (1–300 seconds)");
  }
  console.log(consult(peer, timeout));
} catch (error) {
  console.error(`consult-peer: ${error.message}`);
  process.exitCode = 1;
}
