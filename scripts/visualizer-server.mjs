#!/usr/bin/env node

import { createHash, randomUUID } from "node:crypto";
import { execFile } from "node:child_process";
import { createServer } from "node:http";
import { lstat, readFile, readdir, realpath, unlink, writeFile } from "node:fs/promises";
import { homedir, tmpdir } from "node:os";
import { basename, dirname, join, relative, resolve } from "node:path";
import { promisify } from "node:util";
import { fileURLToPath } from "node:url";

import { readPullRequests } from "./visualizer-prs.mjs";

const execFileAsync = promisify(execFile);
const scriptDirectory = dirname(fileURLToPath(import.meta.url));
const repositoryRoot = resolve(scriptDirectory, "..");
const defaultPort = 47319;
const defaultHost = "127.0.0.1";
const defaultFlowsRoot = join(homedir(), ".claude", "workflow-docs", "projects");
const serverScript = resolve(process.argv[1]);
const parsed = parseArguments(process.argv.slice(2));
const port = parsed.port;
const instance = randomUUID();
const origin = `http://${parsed.host === "::1" ? "[::1]" : parsed.host}:${port}`;
let pendingSnapshot;
let ledgerCache = new Map();
const pidPath = join(tmpdir(), `vistack-visualizer-${hash(`${parsed.repo}:${port}`)}.json`);

const fallbackFlow = {
  app: { name: "Engineering control room", description: "Live workflow state" },
  columns: [
    { id: "actors", label: "ACTORS" },
    { id: "entry", label: "PLUGIN ENTRY" },
    { id: "workflow", label: "PLAYBOOKS" },
    { id: "roles", label: "ROLE AGENTS" },
    { id: "governance", label: "PRINCIPLES + SPECIALISTS" },
    { id: "state", label: "STATE + EVIDENCE" },
    { id: "external", label: "PROJECT / GIT SERVICES" },
  ],
  components: [],
  flows: [],
};

const memory = {
  git: { at: 0, value: null },
  prs: { at: 0, value: null },
  flow: { at: 0, value: null },
  inventory: { at: 0, value: null },
};

if (parsed.help) {
  printHelp();
  process.exit(0);
}

if (parsed.mode === "enable") {
  await enableServer();
} else if (parsed.mode === "disable") {
  await disableServer();
} else if (parsed.mode === "status") {
  await printStatus();
} else {
  await serve();
}

function parseArguments(args) {
  const options = {
    flows: process.env.VISTACK_FLOWS ?? null,
    host: process.env.VISTACK_VISUALIZER_HOST ?? defaultHost,
    mode: "serve",
    offline: false,
    port: Number(process.env.VISTACK_VISUALIZER_PORT ?? defaultPort),
    prData: process.env.VISTACK_PR_DATA ?? null,
    repo: process.env.VISTACK_REPO_ROOT ?? repositoryRoot,
  };

  for (let index = 0; index < args.length; index += 1) {
    const arg = args[index];
    if (arg === "--enable") options.mode = "enable";
    else if (arg === "--disable") options.mode = "disable";
    else if (arg === "--status") options.mode = "status";
    else if (arg === "--serve") options.mode = "serve";
    else if (arg === "--offline") options.offline = true;
    else if (arg === "--help" || arg === "-h") options.help = true;
    else if (arg === "--port") options.port = Number(args[++index]);
    else if (arg === "--host") options.host = args[++index];
    else if (arg === "--repo") options.repo = resolve(args[++index]);
    else if (arg === "--flows") options.flows = resolve(args[++index]);
    else if (arg === "--pr-data") options.prData = resolve(args[++index]);
    else throw new Error(`Unknown option: ${arg}`);
  }

  if (!Number.isInteger(options.port) || options.port < 1 || options.port > 65535) {
    throw new Error("--port must be an integer between 1 and 65535");
  }
  if (!options.repo) throw new Error("--repo cannot be empty");
  if (options.host === "localhost") options.host = defaultHost;
  if (![defaultHost, "::1"].includes(options.host)) throw new Error("--host must be a loopback address (127.0.0.1, localhost or ::1)");
  options.repo = resolve(options.repo);
  return options;
}

async function enableServer() {
  const current = await readPidRecord();
  if (current && isProcessRunning(current.pid)) {
    console.log(`visualizer already enabled at ${origin}`);
    return;
  }

  await removePidRecord();
  const childArgs = [serverScript, "--serve", "--host", parsed.host, "--port", String(port), "--repo", parsed.repo];
  if (parsed.offline) childArgs.push("--offline");
  if (parsed.flows) childArgs.push("--flows", parsed.flows);
  if (parsed.prData) childArgs.push("--pr-data", parsed.prData);
  const child = (await import("node:child_process")).spawn(process.execPath, childArgs, {
    detached: true,
    stdio: "ignore",
  });
  child.unref();

  for (let attempt = 0; attempt < 20; attempt += 1) {
    await new Promise((resolvePromise) => setTimeout(resolvePromise, 50));
    const record = await readPidRecord();
    if (record && record.pid === child.pid) {
      console.log(`visualizer enabled at ${origin}`);
      return;
    }
  }
  throw new Error("visualizer process did not publish its status file");
}

async function disableServer() {
  const current = await readPidRecord();
  if (!current) {
    console.log("visualizer already disabled");
    return;
  }
  if (isProcessRunning(current.pid)) {
    if (!current.instance) throw new Error("Legacy observer. Stop it from its own dashboard.");
    const response = await fetch(origin + "/api/server/disable", {
      method: "POST",
      headers: { "x-vistack-instance": current.instance },
      redirect: "error",
      signal: AbortSignal.timeout(3000),
    });
    if (!response.ok) throw new Error("Observer identity changed. Check --status before retrying.");
    console.log(`visualizer disabled (pid ${current.pid})`);
    return;
  } else {
    console.log("visualizer was not running; removed stale status");
  }
  await removePidRecord();
}

async function printStatus() {
  const current = await readPidRecord();
  if (!current || !isProcessRunning(current.pid)) {
    if (current) await removePidRecord();
    console.log(JSON.stringify({ enabled: false, pid: null, port, repo: parsed.repo }, null, 2));
    return;
  }
  const { pid, repo, startedAt } = current;
  console.log(JSON.stringify({ pid, repo, port, startedAt, enabled: true }, null, 2));
}

async function serve() {
  const current = await readPidRecord();
  if (current && current.pid !== process.pid && isProcessRunning(current.pid)) {
    throw new Error(`visualizer is already running at ${origin}`);
  }

  parsed.repo = await realpath(parsed.repo);
  const server = createServer(async (request, response) => {
    try {
      await handleRequest(request, response, server);
    } catch {
      sendJson(response, 500, { error: "Snapshot unavailable" });
    }
  });

  const close = async () => {
    await removePidRecord();
    server.close(() => process.exit(0));
  };
  process.once("SIGTERM", close);
  process.once("SIGINT", close);

  await new Promise((resolvePromise, reject) => {
    server.once("error", reject);
    server.listen(port, parsed.host, resolvePromise);
  });

  await writePidRecord({
    pid: process.pid,
    instance,
    port,
    repo: parsed.repo,
    startedAt: new Date().toISOString(),
  });
  console.log(`visualizer listening at ${origin}`);
}

async function handleRequest(request, response, server) {
  const { host, origin: source } = request.headers;
  response.setHeader("Content-Security-Policy", "frame-ancestors 'none'; base-uri 'none'; connect-src 'self'; img-src 'self' data:");
  response.setHeader("Cross-Origin-Resource-Policy", "same-origin");
  if (host !== new URL(origin).host || (source !== undefined && source !== origin)) {
    return sendJson(response, 403, { error: "Foreign host or origin" });
  }
  const url = new URL(request.url, origin);
  if (url.pathname === "/api/server/disable" && request.method === "POST") {
    if (source !== origin && request.headers["x-vistack-instance"] !== instance) {
      return sendJson(response, 403, { error: "Same-origin request required" });
    }
    await removePidRecord();
    response.setHeader("Connection", "close");
    sendJson(response, 200, { enabled: false });
    server.close();
    return;
  }
  if (request.method !== "GET") return sendJson(response, 405, { error: "Expected GET" });
  if (url.pathname === "/api/snapshot") {
    pendingSnapshot ??= createSnapshot().finally(() => { pendingSnapshot = undefined; });
    return sendJson(response, 200, await pendingSnapshot);
  }
  if (url.pathname !== "/" && url.pathname !== "/index.html") {
    sendJson(response, 404, { error: "Not found" });
    return;
  }
  const content = await readFile(join(repositoryRoot, "visualizer", "index.html"));
  response.writeHead(200, { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" });
  response.end(content);
}

async function createSnapshot() {
  const [{ runs, ledgerRows, count }, flow, inventory, git, pullRequests] = await Promise.all([
    readState(),
    loadFlow(),
    loadInventory(),
    readGitSnapshot(),
    loadPullRequests(),
  ]);
  const activeRun = runs.find((run) => !["merge-ready", "paused", "blocked"].includes(run.phase)) ?? runs[0] ?? null;
  const agents = runs.flatMap((run) => toAgentRows(run));
  const activity = createActivityOverlay(activeRun, agents, ledgerRows, count, pullRequests);

  return {
    generatedAt: new Date().toISOString(),
    repo: { root: parsed.repo, ...git },
    source: {
      flows: flow.source,
      inventory: "repository",
      prs: pullRequests.source,
      state: runs.length > 0 ? "repository state roots" : "no state file found",
    },
    run: activeRun,
    runs,
    agents,
    ledger: ledgerRows.slice(-40).reverse(),
    pullRequests: pullRequests.items,
    activity,
    flow: flow.value,
    inventory,
  };
}

function createActivityOverlay(run, agents, ledgerRows, count, pullRequests) {
  const openPullRequests = pullRequests.items.filter((pullRequest) => String(pullRequest.state).toUpperCase() === "OPEN");
  const openThreads = !pullRequests.available || openPullRequests.some(pr => !pr.comments.available)
    ? null
    : openPullRequests.reduce((total, pr) => total + Number(pr.comments.unaddressed ?? 0), 0);
  const activeAgents = agents.filter((agent) => agent.role !== "coordinator" && !["complete", "done", "merge-ready"].includes(String(agent.phase).toLowerCase()));
  const latestEvidence = ledgerRows.at(-1)?.evidence ?? activeAgents[0]?.lastEvidence ?? run?.statePath ?? null;
  return {
    status: run?.phase ?? "idle",
    playbook: run?.playbook ?? null,
    objective: run?.objective ?? null,
    activeAgents: activeAgents.map((agent) => ({ role: agent.role, slice: agent.slice, phase: agent.phase, branch: agent.branch })),
    review: { openPullRequests: pullRequests.available ? openPullRequests.length : null, openThreads },
    evidence: { count, latest: latestEvidence },
    updatedAt: run?.updated_at || ledgerRows.at(-1)?.ts || null,
  };
}

async function readState() {
  const runs = [];
  const ledgerRows = [];
  let count = 0;
  const nextCache = new Map();
  for (const dir of [".claude/state", ".codex/vistack/state"]) {
    const root = join(parsed.repo, dir);
    if (await realpath(root).catch(() => null) !== root) continue;
    for (const name of await readDirectory(root)) {
      if (!/\.(json|tsv)$/.test(name)) continue;
      const file = join(root, name);
      try {
        const info = await lstat(file);
        if (!info.isFile()) continue;
        const path = relative(parsed.repo, file);
        if (name.endsWith(".json")) {
          const data = JSON.parse(await readFile(file, "utf8"));
          if (data?.phase || data?.slug) runs.push(runSummary(data, path));
          continue;
        }
        const key = [file, info.ino, info.size, info.ctimeMs, info.mtimeMs].join(":");
        const ledger = ledgerCache.get(key) ?? parseLedger(await readFile(file, "utf8"), path);
        nextCache.set(key, ledger);
        count += ledger.count;
        ledgerRows.push(...ledger.rows);
      } catch {
        // A writer may have replaced a file between listing and reading it.
      }
    }
  }
  ledgerCache = nextCache;
  runs.sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at)));
  return { runs, ledgerRows: ledgerRows.sort(byTime), count };
}

function byTime(a, b) {
  return a.ts.localeCompare(b.ts);
}

function parseLedger(text, ledgerPath) {
  const rows = [];
  for (const line of text.split(/\r?\n/)) {
    if (!line) continue;
    const [ts, phase, slice, decision, reason, evidence, result] = line.split("\t");
    rows.push({ ts, phase, slice, decision, reason, evidence, result, ledgerPath });
  }
  return { count: rows.length, rows: rows.sort(byTime).slice(-40) };
}

function runSummary(data, statePath) {
  const { slug, phase, objective, playbook, monitor } = data;
  const slices = Object.entries(data.slices ?? {}).map(([key, slice]) => {
    const { agent, model, phase, branch, worktree, pr, last_evidence, lastEvidence } = slice ?? {};
    return [key, { agent, model, phase, branch, worktree, pr, last_evidence: last_evidence ?? lastEvidence }];
  });
  return {
    slug, phase, objective, playbook, statePath, slices: Object.fromEntries(slices),
    base_branch: data.base_branch ?? data.baseBranch,
    updated_at: data.updated_at ?? data.updatedAt ?? "",
    monitor: monitor ? { status: monitor.status, last_progress_at: monitor.last_progress_at ?? monitor.lastProgressAt } : null,
  };
}

function toAgentRows(run) {
  const slices = Object.entries(run.slices ?? {});
  const coordinator = {
    id: `${run.slug ?? "run"}:coordinator`,
    role: "coordinator",
    model: "opus",
    phase: run.phase ?? "unknown",
    slice: "run",
    branch: run.base_branch ?? "-",
    worktree: "-",
    pr: null,
    lastEvidence: run.monitor?.last_progress_at ?? run.statePath,
    monitor: run.monitor ?? null,
  };
  return [coordinator, ...slices.map(([slice, value]) => ({
    id: `${run.slug ?? "run"}:${slice}`,
    role: value.agent ?? "implementer",
    model: value.model ?? "-",
    phase: value.phase ?? "planned",
    slice,
    branch: value.branch ?? "-",
    worktree: value.worktree ?? "-",
    pr: value.pr ?? null,
    lastEvidence: value.last_evidence ?? "-",
    monitor: null,
  }))];
}

async function loadFlow() {
  if (memory.flow.value && Date.now() - memory.flow.at < 30000) return memory.flow;
  const candidate = parsed.flows ?? await discoverFlowsFile();
  if (!candidate) {
    memory.flow = { at: Date.now(), source: "built-in", value: fallbackFlow };
    return memory.flow;
  }
  try {
    memory.flow = { at: Date.now(), source: candidate, value: JSON.parse(await readFile(candidate, "utf8")) };
  } catch {
    memory.flow = { at: Date.now(), source: "built-in after unreadable source", value: fallbackFlow };
  }
  return memory.flow;
}

async function discoverFlowsFile() {
  const project = basename(parsed.repo) + "-" + hash(parsed.repo).slice(0, 8);
  const projects = await realpath(defaultFlowsRoot).catch(() => null);
  const candidates = [join(parsed.repo, "flows.json")];
  if (projects) candidates.push(join(projects, project, "flows.json"));
  for (const path of candidates) {
    if (await realpath(path).catch(() => null) === path && (await lstat(path)).isFile()) return path;
  }
  return null;
}

async function loadInventory() {
  if (memory.inventory.value && Date.now() - memory.inventory.at < 30000) return memory.inventory.value;
  const skillEntries = await readDirectory(join(parsed.repo, "skills"));
  const skills = [];
  for (const entry of skillEntries) {
    if (entry.startsWith(".")) continue;
    if (await exists(join(parsed.repo, "skills", entry, "SKILL.md"))) skills.push(entry);
  }
  const playbookEntries = await readDirectory(join(parsed.repo, "skills", "vistack", "playbooks"));
  const playbooks = playbookEntries.filter((entry) => entry.endsWith(".md")).map((entry) => entry.slice(0, -3));
  memory.inventory = { at: Date.now(), value: { skills: skills.sort(), playbooks: playbooks.sort() } };
  return memory.inventory.value;
}

async function readGitSnapshot() {
  if (memory.git.value && Date.now() - memory.git.at < 5000) return memory.git.value;
  const [branch, status] = await Promise.all([
    command("git", ["branch", "--show-current"]),
    command("git", ["status", "--porcelain"]),
  ]);
  const value = {
    branch: branch.stdout.trim() || "detached",
    dirty: status.stdout.trim().length > 0,
    statusCount: status.stdout.trim() ? status.stdout.trim().split(/\r?\n/).length : 0,
  };
  memory.git = { at: Date.now(), value };
  return value;
}

async function loadPullRequests() {
  if (memory.prs.value && Date.now() - memory.prs.at < 15000) return memory.prs.value;
  const value = await readPullRequests(parsed, command);
  memory.prs = { at: Date.now(), value };
  return value;
}

async function command(file, args) {
  try {
    const env = { ...process.env };
    delete env.GH_REPO;
    const { stdout } = await execFileAsync(file, args, { cwd: parsed.repo, env, timeout: 8000, maxBuffer: 4 * 1024 * 1024 });
    return { code: 0, stdout };
  } catch {
    return { code: 1, stdout: "" };
  }
}

async function readPidRecord() {
  try {
    const record = JSON.parse(await readFile(pidPath, "utf8"));
    return Number.isSafeInteger(record.pid) && record.pid > 1 && record.port === port ? record : null;
  } catch {
    return null;
  }
}

async function writePidRecord(value) {
  await removePidRecord();
  await writeFile(pidPath, JSON.stringify(value, null, 2), { flag: "wx", mode: 0o600 });
}

async function removePidRecord() {
  await unlink(pidPath).catch(() => undefined);
}

function isProcessRunning(pid) {
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
}

async function readDirectory(path) {
  try {
    return (await readdir(path)).sort();
  } catch {
    return [];
  }
}

async function exists(path) {
  try {
    await lstat(path);
    return true;
  } catch {
    return false;
  }
}

function hash(value) {
  return createHash("sha1").update(value).digest("hex").slice(0, 10);
}

function sendJson(response, status, value) {
  response.writeHead(status, { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" });
  response.end(JSON.stringify(value));
}

function printHelp() {
  console.log(`Usage: node scripts/visualizer-server.mjs [option]

  --enable                 Start a detached local server
  --status                 Print lifecycle status as JSON
  --disable                Stop the detached local server
  --serve                  Run in the foreground (the default)
  --offline                Do not query GitHub for pull requests
  --repo <path>            Repository to observe
  --flows <path>           Workflow graph JSON source
  --pr-data <path>         Local pull-request fixture JSON
  --host <host>            Loopback only (default: ${defaultHost})
  --port <port>            Bind port (default: ${defaultPort})
`);
}
