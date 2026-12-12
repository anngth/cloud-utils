# cloud-utils

Scripts and configs for VPS setup (`setup.sh`), MTProto proxy (`mtproto/`), and Rclone systemd mounts (`rclone/`).

## VPS setup

Run as a non-root user with `sudo` privileges and at least one public key in `~/.ssh/authorized_keys` (before using `-ssh-security`):

```bash
./setup.sh
```

### Examples

```bash
./setup.sh -apt-update -basic-tools -ssh-security -fail2ban
./setup.sh -coolify -tailscale
./setup.sh -proxy -proxy-port=8080
```

### Flags

Run `./setup.sh --help` for the full list with descriptions. Flags take one or two dashes (`-coolify` or `--coolify`).

Steps: `-apt-update`, `-basic-tools`, `-ssh-security`, `-fail2ban`, `-rclone`, `-coolify`, `-tailscale`, `-proxy`.

Options: `-proxy-port=PORT` (or `-proxy:PORT`).

An unknown or mistyped flag stops the script before anything changes, with a suggestion such as `Unknown option: -fail2bn (did you mean -fail2ban?)`.

### Coolify

`-coolify` runs the official installer, which also installs Docker. Then open `http://<server-ip>:8000` and create the admin account immediately (the first visitor becomes admin). `-ssh-security` keeps root key login (`prohibit-password`) when `-coolify` is set or Coolify is already running, because Coolify manages the host over SSH as root. In your Cloud Firewall, allow `80` and `443` (and temporarily `8000`, `6001`, `6002` until your domain is configured, plus `41641/udp` for direct Tailscale P2P).

### Security defaults

- `-ssh-security` disables password and keyboard-interactive authentication (`KbdInteractiveAuthentication no`) after verifying `~/.ssh/authorized_keys` is non-empty.
- `-fail2ban` installs `fail2ban` with `python3-systemd` and configures `backend = systemd` for Ubuntu 24.04 compatibility.

### Squid proxy

Set `PROXY_USER` and `PROXY_PASS` in the environment before choosing Squid in the interactive setup or passing `-proxy` (default port `3128`). On a running Squid installation, setup adds or updates the supplied account in `/etc/squid/passwd` and preserves other accounts. Use `-apt-update` to request a system package upgrade.

## MTProto proxy

```bash
cd mtproto
bash save_random_hex.sh
docker compose --profile mtg up -d   # or --profile telegram
```

## Rclone mount service

Systemd unit template and setup/operations runbook for persistent rclone mounts (`gd1`):

- Runbook: [rclone/README.md](rclone/README.md)
- Unit template: [rclone/rclone-mount.service.example](rclone/rclone-mount.service.example)
