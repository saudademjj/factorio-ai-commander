<div align="center">

# Factorio AI Commander (Python Legacy)

**An AI engineer teammate in *Factorio* that plans your factory and builds it with its own hands.**

**English** · [简体中文](README.zh-CN.md)

[![CI](https://img.shields.io/github/actions/workflow/status/saudademjj/factorio-ai-commander/ci.yml?branch=main&style=flat-square&label=CI&logo=githubactions&logoColor=fff&labelColor=0F172A)](https://github.com/saudademjj/factorio-ai-commander/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-1E52B8?style=flat-square&labelColor=0F172A)](LICENSE)
[![Factorio 2.1](https://img.shields.io/badge/Factorio-2.1%20%2B%20Space%20Age-E39827?style=flat-square&labelColor=0F172A)](https://factorio.com)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=fff&labelColor=0F172A)](https://www.python.org)
[![MCP](https://img.shields.io/badge/MCP-server-6E56CF?style=flat-square&logo=modelcontextprotocol&logoColor=fff&labelColor=0F172A)](https://modelcontextprotocol.io)
[![Development continues in Rust](https://img.shields.io/badge/Development-continues%20in%20Rust-B7410E?style=flat-square&logo=rust&logoColor=fff&labelColor=0F172A)](https://github.com/saudademjj/factorio-ai-commander-space-age)

[Rust Edition (Active)](https://github.com/saudademjj/factorio-ai-commander-space-age) · [User Guide](docs/en/USER_GUIDE.md) · [Agent Guide](docs/en/AGENT_GUIDE.md) · [Design Blueprint](docs/AXIOMATIC_DESIGN_BLUEPRINT.md) · [Contributing](CONTRIBUTING.md)

</div>

> [!IMPORTANT]
> **Active development has moved to the Rust edition: [`factorio-ai-commander-space-age`](https://github.com/saudademjj/factorio-ai-commander-space-age).**
> It includes every tool from this repository, matches outputs on comparison cases, and ships as a single native executable with no Python runtime required—starting **~5.4× faster** and using **~86% less memory** ([benchmarks](https://github.com/saudademjj/factorio-ai-commander-space-age/blob/main/docs/BENCHMARKS.md)).
>
> **This Python repository is now in maintenance mode.** Bug fixes, offline unit tests, and documentation improvements remain welcome (and already-claimed issues proceed as planned), while all new features go to the Rust edition.

## Overview

`factorio-ai-commander` pairs the frozen `factorio_ai_bridge` Lua mod with a strictly lower-triangular 10-layer Python server (`L0 core` → `L9 interface`), allowing players to direct an in-game AI engineer via `@ai` chat or any Model Context Protocol (MCP) client:

- **Legitimate co-op gameplay**: Walks an authorized character to build entities or place ghosts without console cheats, respecting multiplayer safety zones.
- **14 orthogonal MCP tools**: Covers observation (`world_observe`, `world_events`, `world_context`), ratio math (`calc_ratio`), planning (`plan_factory`, `plan_logistics`, `plan_terrain`, `plan_defense`, `evolve_factory`, `space_ops`), and execution (`execute_plan`, `bootstrap_starter`, `manage_engineers`, `chat_player`).
- **Deep documentation**: See [docs/en/USER_GUIDE.md](docs/en/USER_GUIDE.md), [docs/en/AGENT_GUIDE.md](docs/en/AGENT_GUIDE.md), [docs/AXIOMATIC_DESIGN_BLUEPRINT.md](docs/AXIOMATIC_DESIGN_BLUEPRINT.md), and [docs/FEATURES.md](docs/FEATURES.md).

## Quick Start (Python Edition)

You can run the one-step helper (`scripts/setup_windows.bat` on Windows or `./scripts/setup.sh` on Linux/macOS), or set up in two commands:

```bash
# 1. Install the Python package and CLI
git clone https://github.com/saudademjj/factorio-ai-commander.git && cd factorio-ai-commander
python -m venv .venv
.venv/bin/pip install -e .             # Windows: .venv\Scripts\pip install -e .

# 2. Install the mod, generate RCON/config files, and verify connectivity
.venv/bin/fai setup                    # Non-interactive: .venv/bin/fai setup -y --enable-client-rcon --write-mcp claude-desktop
.venv/bin/fai doctor                   # Run after hosting a saved game or starting a dedicated server
```

### Connect an MCP Client

Register with Claude Code:

```bash
claude mcp add factorio --env FAI_RCON_PASSWORD_FILE=/path/to/factorio-ai-commander/server/rcon.pw -- /path/to/factorio-ai-commander/.venv/bin/fai-mcp
```

<details>
<summary>Claude Desktop / JSON configuration example</summary>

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
<summary>Manual setup, RCON options, mod linking & <code>FAI_*</code> environment variables</summary>

### 1. Development install & config template

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"       # Windows: .venv\Scripts\pip install -e ".[dev]"
cp server/config.example.toml server/config.toml
```

### 2. Link the Lua mod manually

- **Windows**: `mklink /J "D:\game\factorio\mods\factorio_ai_bridge" "C:\path\to\factorio-ai-commander\mod\factorio_ai_bridge"`
- **Linux**: `ln -s "$PWD/mod/factorio_ai_bridge" ~/.factorio/mods/factorio_ai_bridge`
- **macOS**: `ln -s "$PWD/mod/factorio_ai_bridge" ~/Library/Application\ Support/factorio/mods/factorio_ai_bridge`

### 3. Enable RCON

- **Dedicated server**: `scripts/start_factorio_rcon.sh ~/saves/my-world.zip 27015 34197` (or `.bat` on Windows; connect client via `--mod-directory ... --mp-connect SERVER_IP:34197`).
- **Client "Host game"**: Under `[other]` in Factorio's `config.ini`, set `local-rcon-socket=127.0.0.1:27015` and `local-rcon-password=your-password`.

### 4. Environment variables (`FAI_*`)

| Variable | Default / Notes |
| :--- | :--- |
| `FAI_CONFIG` | Path to `config.toml` |
| `FAI_RCON_HOST` / `FAI_RCON_PORT` | `127.0.0.1` / `27015` |
| `FAI_RCON_PASSWORD_FILE` | Path to RCON password file (recommended over `FAI_RCON_PASSWORD`) |
| `FAI_BUILD_MODE` | `ghost` (`ghost` / `character` / `instant`) |
| `FAI_TRANSPORT` | `fai-command` (`fai-command` / `silent-command`) |
| `FAI_STATE_FILE` | `server/base_state.json` (`WorldStore` writes `<state_root>/worlds/<surface>.world.json`) |
| `FAI_RAIL_FALLBACK` / `FAI_RAIL_ESCALATION_DIST` | On/off switch (`1` / `true` / `yes` / `on`) / `500` tiles |
| `FAI_LOGISTICS` | `auto` / `bus` / `bot` |
| `FAI_MAX_ENGINEERS_PER_PLANET` | `8` |

</details>

## Running Offline Tests

All unit and architecture-layering guard tests run offline without a Factorio binary:

```bash
.venv/bin/python -m pytest -q
```

## Contributing & Contributors

During maintenance mode, we welcome **bug fixes, offline unit test coverage, and documentation fixes** (see [`CONTRIBUTING.md`](CONTRIBUTING.md)). For new gameplay features, please head to [`factorio-ai-commander-space-age`](https://github.com/saudademjj/factorio-ai-commander-space-age).

<a href="https://github.com/saudademjj/factorio-ai-commander/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=saudademjj/factorio-ai-commander" alt="Contributors" />
</a>

## License

[MIT](LICENSE) © saudademjj

Factorio and its assets belong to Wube Software. This project is not affiliated with Wube Software, and you need your own copy of the game.
