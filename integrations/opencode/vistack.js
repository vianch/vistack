// OpenCode bridge for the local advisory decision engine.

import { spawn } from "node:child_process"
import { existsSync, realpathSync } from "node:fs"
import { basename, dirname, isAbsolute, join } from "node:path"
import { fileURLToPath } from "node:url"
import { tool } from "@opencode-ai/plugin"

const DECISION_TYPES = [
  "intake-analysis",
  "grooming",
  "playbook-selection",
  "decomposition",
  "tier-selection",
  "model-selection",
  "dispatch-readiness",
  "runtime-progress",
  "verification",
  "skill-improvement",
  "tool-selection",
  "file-selection",
  "seat-model",
]

const HELPER = join("scripts", "vistack-decision.py")

function findRoot() {
  const configured = process.env.VISTACK_ROOT
  if (configured) {
    if (!isAbsolute(configured)) {
      throw new Error(`VISTACK_ROOT must be an absolute path to the viStack checkout, got ${configured}`)
    }
    if (!existsSync(join(configured, HELPER))) {
      throw new Error(`VISTACK_ROOT is ${configured}, which has no ${HELPER}`)
    }
    return configured
  }
  const bridge = realpathSync(fileURLToPath(import.meta.url))
  const tree = dirname(dirname(dirname(bridge)))
  const isInsideTree = dirname(bridge) === join(tree, "integrations", "opencode") && existsSync(join(tree, HELPER))
  if (!isInsideTree) {
    throw new Error("viStack was not found. Set VISTACK_ROOT to the absolute path of the viStack checkout and restart OpenCode")
  }
  return tree
}

const JEV_MS = 2000
const CLOUDFLARE_MS = 5000
const OLLAMA_MS = 8000
const OLLAMA_COLD_LOAD_MS = 61000
const PYTHON_START_MS = 5000

function helperTimeoutMs() {
  const raised = (variable, defaultMs) => Math.max(defaultMs, Number(process.env[variable]) || 0)
  const onePassMs =
    JEV_MS + raised("VISTACK_LAYA_CLOUDFLARE_TIMEOUT_MS", CLOUDFLARE_MS) + raised("VISTACK_LAYA_OLLAMA_TIMEOUT_MS", OLLAMA_MS)
  const contextOverflowRetryMs = onePassMs
  return onePassMs + contextOverflowRetryMs + OLLAMA_COLD_LOAD_MS + PYTHON_START_MS
}

function runPython(directory, arguments_, input) {
  const timeoutMs = helperTimeoutMs()
  return new Promise((resolve, reject) => {
    const child = spawn("python3", arguments_, { cwd: directory, stdio: ["pipe", "pipe", "pipe"] })
    let stdout = ""
    let stderr = ""
    const timer = setTimeout(() => {
      child.kill("SIGTERM")
      reject(new Error(`decision helper exceeded ${timeoutMs} ms`))
    }, timeoutMs)
    child.stdout.on("data", (chunk) => { stdout += chunk })
    child.stderr.on("data", (chunk) => { stderr += chunk })
    child.on("error", (error) => { clearTimeout(timer); reject(error) })
    child.on("close", (code) => {
      clearTimeout(timer)
      if (code !== 0) {
        reject(new Error(stderr || `decision helper exited with ${code}`))
        return
      }
      resolve(stdout)
    })
    child.stdin.end(input)
  })
}

const TOGGLE_ACTIONS = ["on", "off", "status"]

const QA_VIDEO_COMMANDS = ["doctor", "login", "record", "finish", "check"]
const OTP_COMMANDS = ["login", "record"]

// qa-video exits 1 when the evidence itself failed; its stdout JSON says why, so that is a result, not an error.
function runQaVideo(directory, script, command, cliArguments) {
  const timeoutMs = OTP_COMMANDS.includes(command) ? 15 * 60 * 1000 : 5 * 60 * 1000
  const executable = /^node(\.exe)?$/i.test(basename(process.execPath)) ? process.execPath : "node"
  return new Promise((resolve, reject) => {
    const child = spawn(executable, [script, command, ...cliArguments], { cwd: directory, stdio: ["ignore", "pipe", "pipe"] })
    let stdout = ""
    let stderr = ""
    const timer = setTimeout(() => {
      child.kill("SIGTERM")
      reject(new Error(`qa-video ${command} exceeded ${timeoutMs} ms`))
    }, timeoutMs)
    child.stdout.on("data", (chunk) => { stdout += chunk })
    child.stderr.on("data", (chunk) => { stderr += chunk })
    child.on("error", (error) => { clearTimeout(timer); reject(error) })
    child.on("close", (code) => {
      clearTimeout(timer)
      if (code === 0) {
        resolve(stdout)
        return
      }
      if (code === 1 && command !== "doctor") {
        resolve(stderr ? `${stdout}\n${stderr}` : stdout)
        return
      }
      reject(new Error(stderr || stdout || `qa-video ${command} exited with ${code}`))
    })
  })
}

export const ViStackPlugin = async ({ directory }) => {
  const config = join(directory, ".codex", "vistack", "decisions.json")
  return {
    tool: {
      vistack_decision: tool({
        description: "Get a typed, advisory viStack decision. Execution rules and fences remain authoritative.",
        args: {
          decision_type: tool.schema.string().describe(`One of: ${DECISION_TYPES.join(", ")}`),
          context_json: tool.schema.string().describe("JSON DecisionContext without secrets"),
        },
        async execute(args) {
          if (!DECISION_TYPES.includes(args.decision_type)) {
            throw new Error(`unsupported decision type: ${args.decision_type}`)
          }
          return await runPython(
            directory,
            [join(findRoot(), HELPER), "decision", args.decision_type, "--config", config],
            args.context_json,
          )
        },
      }),
      vistack_decisions_toggle: tool({
        description: "Turn the default-on fork-layer decision models on or off, or inspect their status.",
        args: {
          action: tool.schema.string().describe(`One of: ${TOGGLE_ACTIONS.join(", ")}`),
          ollama_model: tool.schema
            .string()
            .optional()
            .describe("Ollama decision model: clef-flash, or none; used only when action is on"),
        },
        async execute(args) {
          if (!TOGGLE_ACTIONS.includes(args.action)) {
            throw new Error(`action must be one of: ${TOGGLE_ACTIONS.join(", ")}`)
          }
          const command = [join(findRoot(), HELPER), "decisions", args.action, "--config", config]
          if (args.action === "on" && args.ollama_model) {
            command.push("--ollama-model", args.ollama_model)
          }
          return await runPython(directory, command, "")
        },
      }),
      vistack_qa_video: tool({
        description: "Log in for, record, finish, or check QA screen evidence (webm, step PNGs, captions, manifest). Credentials come from the environment, never from arguments. login blocks until someone else writes the one-time code to <out>/otp.txt, so tell the user the path before calling it.",
        args: {
          command: tool.schema.string().describe(`One of: ${QA_VIDEO_COMMANDS.join(", ")}`),
          args_json: tool.schema
            .string()
            .describe('JSON array of CLI argument strings, for example ["--manifest", "qa/flow.manifest.json", "--mp4"]. Never credentials.'),
        },
        async execute(args) {
          if (!QA_VIDEO_COMMANDS.includes(args.command)) {
            throw new Error(`command must be one of: ${QA_VIDEO_COMMANDS.join(", ")}`)
          }
          let cliArguments
          try {
            cliArguments = JSON.parse(args.args_json || "[]")
          } catch {
            throw new Error("args_json must be a JSON array of strings")
          }
          if (!Array.isArray(cliArguments) || !cliArguments.every((item) => typeof item === "string")) {
            throw new Error("args_json must be a JSON array of strings")
          }
          const qaVideo = join(findRoot(), "skills", "qa-video", "scripts", "qa-video.mjs")
          return await runQaVideo(directory, qaVideo, args.command, cliArguments)
        },
      }),
    },
  }
}
