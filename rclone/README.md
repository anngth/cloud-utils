# Rclone systemd mount service

Reusable systemd setup for mounting an rclone remote (using `gd1` as the reference service) on an Ubuntu VPS.

## Prerequisites

1. Install rclone (`./setup.sh -rclone`) and `fuse3` if not already installed:

   ```bash
   sudo apt-get update && sudo apt-get install -y fuse3
   ```

2. Allow non-root FUSE mounts with `--allow-other` by uncommenting `user_allow_other` in `/etc/fuse.conf`:

   ```bash
   grep -q '^user_allow_other' /etc/fuse.conf || echo 'user_allow_other' | sudo tee -a /etc/fuse.conf
   ```

3. Copy your `rclone.conf` to `~/.config/rclone/rclone.conf`, restrict permissions, and verify the remote:

   ```bash
   mkdir -p ~/.config/rclone
   chmod 600 ~/.config/rclone/rclone.conf
   rclone about gd1:
   ```

## Setup procedure

1. Create the mount point and VFS cache directory:

   ```bash
   mkdir -p /home/ubuntu/qbittorrent/downloads/gd1 /home/ubuntu/.cache/rclone/gd1-mode-false
   ```

2. Copy [rclone-mount.service.example](rclone-mount.service.example) to `/etc/systemd/system/rclone-gd1.service` (adjusting remote name, mount path, and `--vfs-cache-max-size` as needed):

   ```bash
   sudo cp rclone/rclone-mount.service.example /etc/systemd/system/rclone-gd1.service
   ```

   `TimeoutStartSec=180` gives rclone extra time on boot to scan/initialize a large VFS cache before systemd times out.

3. Reload systemd, enable, and start the service:

   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable --now rclone-gd1.service
   ```

4. Verify the service and FUSE mount:

   ```bash
   systemctl status rclone-gd1.service --no-pager
   mount | grep fuse.rclone
   ```

## Docker / qBittorrent integration

Bind-mount the parent directory into the container with `rshared` propagation, for example:

```text
/home/ubuntu/qbittorrent/downloads:/downloads:rshared
```

With `rshared`, any new or restarted rclone submount under `/home/ubuntu/qbittorrent/downloads` appears inside the container immediately without restarting qBittorrent.

## Operations

### Toggle read-only mode

Update `Environment=MOUNT_READ_ONLY=true` in `/etc/systemd/system/rclone-gd1.service` (this automatically switches to `/home/ubuntu/.cache/rclone/gd1-mode-true` so read-only and read-write caches stay isolated), then reload and restart:

```bash
sudo systemctl daemon-reload
sudo systemctl restart rclone-gd1.service
```

### Teardown / removal

```bash
sudo systemctl disable --now rclone-gd1.service
sudo rm -f /etc/systemd/system/rclone-gd1.service
sudo systemctl daemon-reload
# Optional: remove cached VFS data
rm -rf /home/ubuntu/.cache/rclone/gd1-mode-*
```
