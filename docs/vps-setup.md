# VPS setup

Run on the Ubuntu VPS from the repo root:

```bash
./setup.sh
```

## Examples

```bash
./setup.sh -apt-update -basic-tools -firewall -ssh-security -fail2ban
./setup.sh -coolify -fnm -python -uv
./setup.sh -zsh -zimfw -bash-it -zoxide -eza -fastfetch
./setup.sh -proxy -proxy-port=8080
./setup.sh -xrdp -xrdp-port=33899 -verify-xrdp
```

## Flags

Run `./setup.sh --help` for the full list with descriptions. Flags take one or two dashes (`-coolify` or `--coolify`).

Steps: `-apt-update`, `-basic-tools`, `-set-password`, `-firewall`, `-ssh-security`, `-fail2ban`, `-fnm`, `-python`, `-uv`, `-rclone`, `-coolify`, `-tailscale`, `-proxy`, `-zsh`, `-zimfw`, `-bash-it`, `-zoxide`, `-eza`, `-fastfetch`, `-xrdp`, `-verify-xrdp`.

Options: `-proxy-port=PORT` (or `-proxy:PORT`), `-ssh-port=PORT` (extra UFW hole; sshd stays on 22), `-xrdp-port=PORT`.

An unknown or mistyped flag stops the script before anything changes, with a suggestion such as `Unknown option: -fail2bn (did you mean -fail2ban?)`.

## Coolify

`-coolify` runs the official installer, which also installs Docker. Then open `http://<server-ip>:8000` and create the admin account immediately (the first visitor becomes admin). `-ssh-security` keeps root key login (`prohibit-password`) when `-coolify` is also set, because Coolify manages the host over SSH as root. With `-firewall`, ports 80, 443 and 8000 are opened. Coolify runs its own Traefik on 80/443, so do not run the Traefik stack below on the same host.

## Squid proxy

Set `PROXY_USER` and `PROXY_PASS` in the environment before choosing Squid in the interactive setup or passing `-proxy`. On a running Squid installation, setup adds or updates the supplied account in `/etc/squid/passwd` and preserves other accounts. Use `-apt-update` to request a system package upgrade.

## Docker stack

Needs Docker (installed by `-coolify`, or install it manually). Use it on a host without Coolify.

On the VPS (repo root):

```bash
cp .env.example .env
docker network create traefik_network
touch acme.json && chmod 600 acme.json
docker compose up -d
```

Traefik, Portainer, Stirling PDF, and database services (`docker-compose.yml`).

## MTProto proxy

```bash
cd mtproto
bash save_random_hex.sh
docker compose up -d
```

## Rclone transfers

From your machine (via proxy to the VPS):

```bash
cd rclone
export PROXY_URL="http://user:pass@host:port"
bash transfer.sh
```

Windows:

```powershell
cd rclone
.\transfer.ps1
```
