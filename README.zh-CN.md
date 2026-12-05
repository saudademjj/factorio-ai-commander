<div align="center">

# Factorio AI Commander（Python 维护版）

**《异星工厂》里的 AI 工程师队友：自己规划产线、自己动手建造。**

[English](README.md) · **简体中文**

[![CI](https://img.shields.io/github/actions/workflow/status/saudademjj/factorio-ai-commander/ci.yml?branch=main&style=flat-square&label=CI&logo=githubactions&logoColor=fff&labelColor=0F172A)](https://github.com/saudademjj/factorio-ai-commander/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-1E52B8?style=flat-square&labelColor=0F172A)](LICENSE)
[![Factorio 2.1](https://img.shields.io/badge/Factorio-2.1%20%2B%20Space%20Age-E39827?style=flat-square&labelColor=0F172A)](https://factorio.com)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=fff&labelColor=0F172A)](https://www.python.org)
[![MCP](https://img.shields.io/badge/MCP-server-6E56CF?style=flat-square&logo=modelcontextprotocol&logoColor=fff&labelColor=0F172A)](https://modelcontextprotocol.io)
[![Development continues in Rust](https://img.shields.io/badge/Development-continues%20in%20Rust-B7410E?style=flat-square&logo=rust&logoColor=fff&labelColor=0F172A)](https://github.com/saudademjj/factorio-ai-commander-space-age)

[Rust 主力新版](https://github.com/saudademjj/factorio-ai-commander-space-age) · [使用指南](docs/USER_GUIDE.md) · [Agent 指南](docs/AGENT_GUIDE.md) · [公理化架构蓝图](docs/AXIOMATIC_DESIGN_BLUEPRINT.md) · [参与贡献](CONTRIBUTING.zh-CN.md)

</div>

> [!IMPORTANT]
> **新功能开发已全面迁移至 Rust 重写版：[`factorio-ai-commander-space-age`](https://github.com/saudademjj/factorio-ai-commander-space-age)。**
> Rust 版完整对齐了本仓库的所有工具与评测输出，并打包为单个原生可执行文件（无需安装 Python 环境），MCP 启动速度**快约 5.4 倍**、内存占用**减少约 86%**（[查看基准测试报告](https://github.com/saudademjj/factorio-ai-commander-space-age/blob/main/docs/BENCHMARKS.md)）。
>
> **本 Python 仓库现处于仅维护状态（Maintenance Mode）。** 仍欢迎提交 Bug 修复、离线单元测试与文档改进（已认领的 Issue 按原计划推进），所有新特性请前往 Rust 版本仓库。

## 项目简介

`factorio-ai-commander` 由冻结协议的 `factorio_ai_bridge` Lua 模组与严格下三角 10 层 Python 服务端（`L0 core` → `L9 interface`）构成，支持在游戏内通过 `@ai` 聊天或任意 MCP 客户端指挥 AI 工程师协同建厂：

- **零作弊联机施工**：操控授权角色亲手放置实体或铺设蓝图虚影，遵守安全边界与多人联机规范。
- **14 个正交领域原语工具**：覆盖世界感知（`world_observe`、`world_events`、`world_context`）、配比计算（`calc_ratio`）、产线与星际规划（`plan_factory`、`plan_logistics`、`plan_terrain`、`plan_defense`、`evolve_factory`、`space_ops`）以及分步执行与角色管理（`execute_plan`、`bootstrap_starter`、`manage_engineers`、`chat_player`）。
- **完整设计文档**：详见 [docs/USER_GUIDE.md](docs/USER_GUIDE.md)、[docs/AGENT_GUIDE.md](docs/AGENT_GUIDE.md)、[docs/AXIOMATIC_DESIGN_BLUEPRINT.md](docs/AXIOMATIC_DESIGN_BLUEPRINT.md) 与 [docs/FEATURES.md](docs/FEATURES.md)。

## 快速上手（Python 版）

可直接运行一键配置脚本（Windows 下 `scripts/setup_windows.bat`，Linux/macOS 下 `./scripts/setup.sh`），或执行以下两步命令：

```bash
# 1. 克隆仓库并安装 Python 包与 CLI
git clone https://github.com/saudademjj/factorio-ai-commander.git && cd factorio-ai-commander
python -m venv .venv
.venv/bin/pip install -e .             # Windows: .venv\Scripts\pip install -e .

# 2. 安装启用模组、生成 RCON 与配置文件并执行连通性自检
.venv/bin/fai setup                    # 非交互一键配置：.venv/bin/fai setup -y --enable-client-rcon --write-mcp claude-desktop
.venv/bin/fai doctor                   # 在主持游戏存档或启动专用服后运行自检
```

### 接入 MCP 客户端

使用 Claude Code 注册：

```bash
claude mcp add factorio --env FAI_RCON_PASSWORD_FILE=/path/to/factorio-ai-commander/server/rcon.pw -- /path/to/factorio-ai-commander/.venv/bin/fai-mcp
```

<details>
<summary>Claude Desktop / JSON 手动配置示例</summary>

```json
{
  "mcpServers": {
    "factorio": {
      "command": "C:\\path\\to\\factorio-ai-commander\\.venv\\Scripts\\python.exe",
      "args": ["-m", "server.interface.mcp_server"],
      "env": {
        "FAI_CONFIG": "C:\\path\\to\\factorio-ai-commander\\server\\config.toml",
        "FAI_RCON_PASSWORD_FILE": "C:\\path\\to\\factorio-ai-commander\\server\\rcon.pw"
      }
    }
  }
}
```

</details>

<details>
<summary>手动安装、模组软链、开启 RCON 与 <code>FAI_*</code> 环境变量参考</summary>

### 1. 开发依赖安装与配置模板

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"       # Windows: .venv\Scripts\pip install -e ".[dev]"
cp server/config.example.toml server/config.toml
```

### 2. 手动链接模组至 `mods` 目录

- **Windows**：`mklink /J "D:\game\factorio\mods\factorio_ai_bridge" "C:\path\to\factorio-ai-commander\mod\factorio_ai_bridge"`
- **Linux**：`ln -s "$PWD/mod/factorio_ai_bridge" ~/.factorio/mods/factorio_ai_bridge`
- **macOS**：`ln -s "$PWD/mod/factorio_ai_bridge" ~/Library/Application\ Support/factorio/mods/factorio_ai_bridge`

### 3. 开启 RCON

- **专用服务器**：运行 `scripts/start_factorio_rcon.sh ~/saves/my-world.zip 27015 34197`（Windows 下对应 `.bat`，客户端通过 `--mod-directory ... --mp-connect SERVER_IP:34197` 接入）。
- **游戏客户端“主持游戏”**：在 Factorio `config.ini` 的 `[other]` 节下添加 `local-rcon-socket=127.0.0.1:27015` 与 `local-rcon-password=your-password`。

### 4. `FAI_*` 环境变量一览

| 变量名 | 默认值与说明 |
| :--- | :--- |
| `FAI_CONFIG` | 指定 `config.toml` 配置文件路径 |
| `FAI_RCON_HOST` / `FAI_RCON_PORT` | 默认 `127.0.0.1` / `27015` |
| `FAI_RCON_PASSWORD_FILE` | 从文件读取 RCON 密码（推荐优先于 `FAI_RCON_PASSWORD`） |
| `FAI_BUILD_MODE` | 默认 `ghost`（可选 `ghost` / `character` / `instant`） |
| `FAI_TRANSPORT` | 默认 `fai-command`（可选 `fai-command` / `silent-command`） |
| `FAI_STATE_FILE` | 默认 `server/base_state.json`（`WorldStore` 写入 `<state_root>/worlds/<surface>.world.json`） |
| `FAI_RAIL_FALLBACK` / `FAI_RAIL_ESCALATION_DIST` | 开关（`1` / `true` / `yes` / `on`）/ 默认 `500` 格 |
| `FAI_LOGISTICS` | 可选 `auto` / `bus` / `bot` |
| `FAI_MAX_ENGINEERS_PER_PLANET` | 默认单星上限 `8` 名工程师 |

</details>

## 运行离线自动化测试

全套单元测试与 L0–L9 架构分层守卫测试无需安装游戏客户端即可离线运行：

```bash
.venv/bin/python -m pytest -q
```

## 参与贡献与贡献者

在仅维护阶段，我们非常欢迎 **Bug 修复、离线单元测试补齐与文档勘误**（详见 [`CONTRIBUTING.zh-CN.md`](CONTRIBUTING.zh-CN.md)）。新功能开发请移步 [`factorio-ai-commander-space-age`](https://github.com/saudademjj/factorio-ai-commander-space-age)。

<a href="https://github.com/saudademjj/factorio-ai-commander/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=saudademjj/factorio-ai-commander" alt="Contributors" />
</a>

## 许可证

[MIT](LICENSE) © saudademjj

Factorio 及其美术资产归 Wube Software 所有。本项目与 Wube Software 无关，运行需自备正版游戏。
