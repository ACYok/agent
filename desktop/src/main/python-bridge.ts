import { spawn, type ChildProcessWithoutNullStreams } from "child_process";
import { dirname, join } from "path";
import { LineBuffer } from "../shared/line-buffer";
import { withPathPrefix } from "./launch";
import type { AgentEvent, AgentRequest } from "../shared/protocol";

export interface PythonBridgeOptions {
  pythonBin: string;
  args: string[];
  cwd: string;
  pathPrefix: string;
  dbPath: string;
  apiKey: string;
  baseUrl: string;
  model: string;
  onEvent: (event: AgentEvent) => void;
  onError: (message: string) => void;
}

export interface BridgeEnvOptions {
  apiKey: string;
  baseUrl: string;
  model: string;
  dbPath: string;
  pathPrefix: string;
}

export function buildBridgeEnv(
  options: BridgeEnvOptions,
  baseEnv: NodeJS.ProcessEnv = process.env
): NodeJS.ProcessEnv {
  const env: NodeJS.ProcessEnv = {
    ...baseEnv,
    DEEPSEEK_API_KEY: options.apiKey,
    DEEPSEEK_BASE_URL: options.baseUrl,
    DEEPSEEK_MODEL: options.model,
    AGENT_DB_PATH: options.dbPath,
    AGENT_TRACE_DIR: join(dirname(options.dbPath), "traces"),
    PYTHONIOENCODING: "utf-8"
  };
  if (options.pathPrefix) {
    // 打包态把内置运行时前置到 PATH，MCP 配置里的 `python` 才能解析到它
    env.PATH = withPathPrefix(options.pathPrefix, baseEnv.PATH);
  }
  return env;
}


export class PythonBridge {
  private child: ChildProcessWithoutNullStreams | null = null;
  private readonly buffer = new LineBuffer();

  constructor(private readonly options: PythonBridgeOptions) {}

  start(): void {
    const child = spawn(this.options.pythonBin, this.options.args, {
      cwd: this.options.cwd,
      env: buildBridgeEnv(this.options)
    });
    this.child = child;

    child.stdout.setEncoding("utf8");
    child.stdout.on("data", (chunk: string) => {
      for (const line of this.buffer.push(chunk)) {
        try {
          this.options.onEvent(JSON.parse(line) as AgentEvent);
        } catch (error) {
          this.options.onError(`无法解析 Python 输出: ${String(error)}`);
        }
      }
    });

    child.stderr.setEncoding("utf8");
    child.stderr.on("data", (chunk: string) => {
      console.error("[python]", chunk);
    });

    child.stdin.on("error", (error) => {
      if (this.child === child) {
        this.options.onError(`与 Python 通信失败: ${error.message}`);
      }
    });

    child.on("error", (error) => {
      if (this.child === child) {
        this.options.onError(`Python 启动失败: ${error.message}`);
      }
    });

    child.on("exit", (code) => {
      if (this.child === child) {
        this.child = null;
        this.options.onError(`Python 进程已退出（code ${code}）`);
      }
    });
  }

  send(request: AgentRequest): void {
    const child = this.child;
    if (!child || child.killed) {
      this.options.onError("Python 进程不可用，请检查设置或重启应用");
      return;
    }
    try {
      child.stdin.write(`${JSON.stringify(request)}\n`);
    } catch (error) {
      this.options.onError(`发送请求失败: ${String(error)}`);
    }
  }

  stop(): void {
    const child = this.child;
    this.child = null;
    child?.kill();
  }
}
