# CLI dependencies for the macOS tools (docs/setup.md).
# Install or update: brew bundle --file=Brewfile   Check: scripts/doctor
tap "mongodb/brew"

brew "uv"          # Python 3.14 + the project .venv (bud, gt, skm, dbt, 2fa, ej)
brew "fnm"         # Node.js for npx (skm runs the external `npx skills`)
brew "libpq"       # psql, pg_dump, pg_restore for dbt
brew "mongosh"     # dbt sync mongodb
brew "mongodb/brew/mongodb-database-tools"  # mongodump/mongorestore for dbt
brew "zoxide"      # personal shell tools (not used by the scripts)
brew "rbenv"
