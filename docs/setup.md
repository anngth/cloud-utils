# Setup (macOS)

## Clone

```bash
mkdir -p ~/Documents/mac-projects
git clone https://github.com/anngth/cloud-utils.git ~/Documents/mac-projects/cloud-utils
```

## Command line tools (first-time Mac)

Only if `brew install` asks for Command Line Tools:

```bash
xcode-select --install
```

## Shell

Add to `~/.zshrc`:

```zsh
source "$HOME/Documents/mac-projects/cloud-utils/mac_init/load.zsh"
```

## CLI dependencies

Requires [Homebrew](https://brew.sh) (`brew` on your PATH). Install it first if you do not have it yet.

```bash
brew bundle --file=~/Documents/mac-projects/cloud-utils/Brewfile
```

The [Brewfile](../Brewfile) lists every package (it taps `mongodb/brew` for
`mongodb-database-tools`).

- `libpq` — PostgreSQL clients (`psql`, `pg_dump`, `pg_restore`). `dbt` can also use `postgresql@18`.
- `mongosh` / `mongodb-database-tools` — used by `dbt sync mongodb`.
- Node.js/npm — required only because `skm` invokes the external `npx skills`
  CLI; install a current release with `fnm`.
- Python 3.14 — required by `bud`, `2fa`, `gt`, and `skm`; `uv` installs and
  manages the shared project interpreter.
- `pbcopy` — provided by macOS and used by `2fa` to copy generated codes.

## Project Python environment

From the repository root, install Python 3.14 and create the local `.venv` from
the lockfile:

```bash
uv python install 3.14
uv sync --locked
```

For a runtime-only environment without test dependencies, use:

```bash
uv sync --locked --no-dev
```

Every command in `mac_scripts/` is a symlink to `mac_scripts/functions/launch`,
which picks the tool by the name it was called as. It requires `.venv/bin/python`. They
report a setup error if it is missing; wrappers do not run `uv`, activate an
environment, or create one automatically. Run `uv sync --locked` during setup
and after lock changes. SKM itself runs in this environment; Node/npm remains
necessary only for its external `npx skills` operations.

## Check the setup

`scripts/doctor` checks Homebrew packages, the project `.venv`, `npx`, the
`~/.zshrc` line, that the commands resolve to cloud-utils, and the config dir.
Every problem comes with the command that fixes it.

```bash
~/Documents/mac-projects/cloud-utils/scripts/doctor
```

`scripts/doctor --fix` also runs the safe fixes (`brew bundle`,
`uv python install 3.14`, `uv sync --locked`). It never edits `~/.zshrc`.

## Tab completion and colors

`load.zsh` adds zsh completion for `bud`, `gt`, `skm`, `dbt`, `2fa`, and `ej`,
whether it is sourced before or after `compinit`. Besides subcommands and
options, it completes names from your config: `gt backup remove <Tab>` lists
repo indexes, `skm add <Tab>` lists sources, `bud remove <Tab>` and
`bud -e <Tab>` list desired packages, and `ej <Tab>` lists mounted volumes.
You no longer need `eval "$(dbt completion zsh)"` in `~/.zshrc`.

Colors are turned off when output is piped or redirected, and whenever
`NO_COLOR` is set. Set `FORCE_COLOR=1` to keep them (for example with `less -R`).

A mistyped command suggests the closest one, e.g.
`Unknown command: lst (did you mean 'bud list'?)`.

## Verify (development)

Run the complete local verification gate from any working directory:

```bash
~/Documents/mac-projects/cloud-utils/scripts/verify
```

It synchronizes the locked Python environment, runs every test suite with
coverage (`skm` must stay at or above 95%), lints with `ruff`, type-checks
`db_tools` with `mypy`, enforces the production Python source limit for all
commands, and checks diff hygiene.

For a manual command smoke check:

```bash
exec zsh
gt fetch
bud list
dbt --help
2fa
```

## Commands

| Command | Docs |
| ------- | ---- |
| `bud` | [bud.md](bud.md) — Python CLI |
| `gt` | [gt.md](gt.md) |
| `skm` | [skm.md](skm.md) |
| `dbt` | [dbt.md](dbt.md) |
| `2fa` | [2fa.md](2fa.md) |
| `ej` | [ej.md](ej.md) |

## Local config

Personal data for `bud`, `gt`, `skm`, and `dbt` lives outside the repo (iCloud by default).

In `~/.zshrc`:

```zsh
export CLOUD_UTILS_CONFIG_DIR="$HOME/Library/Mobile Documents/com~apple~CloudDocs/Backups/cloud-utils"
```

Layout:

```text
~/Library/Mobile Documents/com~apple~CloudDocs/Backups/cloud-utils/
├── bud/
│   └── desired.json
├── dbt/
│   └── secrets.toml
├── gt/
│   └── backups.json
└── skm/
    └── sources.json
```

| Tool  | Config                                              | Template/reference in repo                                                    |
| ----- | --------------------------------------------------- | ----------------------------------------------------------------------------- |
| `bud` | `bud/desired.json`                                  | `mac_scripts/functions/brew-desired-update/desired.example.json`             |
| `gt`  | `gt/backups.json`                                   | Created by `gt backup add`; older schemas migrate automatically               |
| `skm` | `skm/sources.json`                                  | `mac_scripts/functions/skills_manager/sources.json.example` (reference only) |
| `dbt` | `dbt/secrets.toml`                                  | `mac_scripts/functions/db_tools/secrets.example.toml`                         |

On first run, `bud` bootstraps missing `desired.json` from
`desired.example.json`. `dbt` copies `secrets.example.toml` to `dbt/secrets.toml` when it is
missing. SKM creates `sources.json` automatically; legacy `profiles.json`,
`projects.json`, and `list.json` are migrated once and retained unchanged.
`gt backup` creates `backups.json` on first list use (and migrates older schemas).

Optional:

```zsh
export DBT_SECRETS_FILE="/absolute/path/to/secrets.toml"
```
