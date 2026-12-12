#!/bin/bash

# =============================================================================
# VPS Setup Script - Comprehensive VPS Configuration and Tool Installation
# =============================================================================
#
# Docs: README.md
#
# Quick Start: ./setup.sh (interactive) or ./setup.sh --help
#
# =============================================================================

set -uo pipefail  # Exit on undefined vars, pipe failures (not -e for interactive mode)

# =============================================================================
# CONSTANTS AND CONFIGURATION
# =============================================================================

# Default ports
readonly DEFAULT_PROXY_PORT="3128"

# Squid credentials must be supplied when proxy setup is selected.
readonly PROXY_USER="${PROXY_USER:-}"
readonly PROXY_PASS="${PROXY_PASS:-}"

# =============================================================================
# LOGGING AND ERROR HANDLING
# =============================================================================

log_info() {
    echo "[INFO] $*"
}

log_success() {
    echo "✅ $*"
}

log_error() {
    echo "❌ $*" >&2
}

log_warning() {
    echo "⚠️  $*"
}

# =============================================================================
# FLAG AND VALUE MANAGEMENT
# =============================================================================

# Every step, in the order it runs. Help, validation and the runner all read this list.
readonly COMPONENT_ORDER=(
  apt-update basic-tools ssh-security fail2ban
  rclone coolify tailscale proxy
)

declare -A COMPONENT_DESCRIPTIONS=(
  ["apt-update"]="System updates"
  ["basic-tools"]="Basic tools (git, tmux, wget, curl, etc.)"
  ["ssh-security"]="SSH Security (key-only)"
  ["fail2ban"]="Fail2ban intrusion prevention"
  ["rclone"]="Rclone cloud storage sync"
  ["coolify"]="Coolify (self-hosted PaaS + Docker)"
  ["tailscale"]="Tailscale mesh VPN"
  ["proxy"]="Squid proxy server"
)

declare -A FLAGS=()
for component in "${COMPONENT_ORDER[@]}"; do FLAGS["$component"]=false; done

declare -A VALUES=(
  ["proxy-port"]="$DEFAULT_PROXY_PORT"
)

show_help() {
  cat <<'EOF'
Usage: ./setup.sh               Interactive setup (asks before each step)
       ./setup.sh -STEP ...     Run only the chosen steps (-STEP or --STEP)

Steps (always run in this order):
EOF
  local component
  for component in "${COMPONENT_ORDER[@]}"; do
    printf '  -%-14s %s\n' "$component" "${COMPONENT_DESCRIPTIONS[$component]}"
  done
  cat <<'EOF'

Options:
  -proxy-port=PORT  Squid port (default 3128; -proxy:PORT also works)
  -h, --help        Show this help

Environment:
  PROXY_USER, PROXY_PASS    Required by -proxy

Example: ./setup.sh -apt-update -basic-tools -ssh-security -fail2ban
Docs:    README.md
EOF
}

# Closest known step for a mistyped one: any step that shares its first 4 letters.
suggest_flag() {
  local typed="$1" component
  [[ ${#typed} -ge 3 ]] || return 0
  for component in "${COMPONENT_ORDER[@]}" "${!VALUES[@]}"; do
    if [[ "$component" == "${typed:0:4}"* || "$typed" == "${component:0:4}"* ]]; then
      printf " (did you mean -%s?)" "$component"
      return 0
    fi
  done
}

# Parse args. Anything unknown stops the script before it touches the host:
# a silently dropped typo (e.g. -fail2bn) would otherwise skip a security step.
UNKNOWN_ARGS=()
for arg in "$@"; do
  case "$arg" in
    -h|-help|--help) show_help; exit 0 ;;
    -*) ;;
    *) UNKNOWN_ARGS+=("$arg"); continue ;;
  esac
  flag="${arg#-}"
  flag="${flag#-}"
  if [[ "$flag" == *"="* ]]; then
    key="${flag%%=*}"
    if [[ -v "VALUES[$key]" ]]; then VALUES["$key"]="${flag#*=}"; else UNKNOWN_ARGS+=("$arg"); fi
  elif [[ "$flag" == proxy:* ]]; then
    VALUES["proxy-port"]="${flag#proxy:}"
    FLAGS["proxy"]=true
  elif [[ -v "FLAGS[$flag]" ]]; then
    FLAGS["$flag"]=true
  else
    UNKNOWN_ARGS+=("$arg")
  fi
done

if (( ${#UNKNOWN_ARGS[@]} > 0 )); then
  for arg in "${UNKNOWN_ARGS[@]}"; do
    typed="${arg#-}"; typed="${typed#-}"
    log_error "Unknown option: $arg$(suggest_flag "${typed%%=*}")"
  done
  log_error "Nothing was changed. Run ./setup.sh --help to see every step."
  exit 2
fi

PROXY_PORT=${VALUES["proxy-port"]}

# =============================================================================
# PREREQUISITE CHECKS
# =============================================================================

# Check if running as root or with sudo
if [ "$EUID" -eq 0 ]; then
    log_error "This script should not be run as root. Please run as a regular user with sudo privileges."
    exit 1
fi

# Check if sudo is available
if ! command -v sudo >/dev/null 2>&1; then
    log_error "sudo is not available. Please install sudo first."
    exit 1
fi

# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================

# Validate port numbers
validate_port() {
    local port=$1
    local name=$2
    
    if ! [[ "$port" =~ ^[0-9]{1,5}$ ]] || [ "$port" -lt 1 ] || [ "$port" -gt 65535 ]; then
        log_error "Invalid $name port: $port. Must be between 1-65535"
        return 1
    fi
    return 0
}

validate_proxy_credentials() {
  if [[ -z "$PROXY_USER" || -z "$PROXY_PASS" ]]; then
    log_error "Set PROXY_USER and PROXY_PASS before configuring Squid."
    return 1
  fi
  if [[ "$PROXY_USER$PROXY_PASS" == *[$'\r\n']* ]]; then
    log_error "PROXY_USER and PROXY_PASS must each fit on one line."
    return 1
  fi
}

validate_ssh_keys() {
  if [[ ! -s "$HOME/.ssh/authorized_keys" ]]; then
    log_error "No SSH keys found in $HOME/.ssh/authorized_keys. Add your public key before disabling password auth."
    return 1
  fi
}

# Reject bad input before changing the host.
validate_port "${VALUES[proxy-port]}" "proxy" || exit 1
if [[ "${FLAGS[proxy]}" == true ]]; then
  validate_proxy_credentials || exit 1
fi
if [[ "${FLAGS[ssh-security]}" == true ]]; then
  validate_ssh_keys || exit 1
fi

# Detect SSH service name
get_ssh_service() {
  if systemctl list-unit-files | grep -q "^ssh.service"; then
    echo "ssh"
  elif systemctl list-unit-files | grep -q "^sshd.service"; then
    echo "sshd"
  else
    echo "ssh"  # Default fallback
  fi
}

readonly SSH_SERVICE=$(get_ssh_service)

# =============================================================================
# INSTALLATION FUNCTIONS
# =============================================================================

APT_UPDATED=false

_apt() {
  sudo DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt "$@"
}

SUDO_KEEPALIVE_PID=""

_start_sudo_keepalive() {
  sudo -v || return 1
  (
    while true; do
      sleep 60
      sudo -n true 2>/dev/null || exit 0
    done
  ) </dev/null >/dev/null 2>&1 &
  SUDO_KEEPALIVE_PID=$!
}

_stop_sudo_keepalive() {
  if [[ -n "${SUDO_KEEPALIVE_PID:-}" ]]; then
    kill "$SUDO_KEEPALIVE_PID" 2>/dev/null || true
    wait "$SUDO_KEEPALIVE_PID" 2>/dev/null || true
    SUDO_KEEPALIVE_PID=""
  fi
}

trap _stop_sudo_keepalive EXIT

_apt_update_once() {
  if [[ "$APT_UPDATED" == true ]]; then
    return 0
  fi
  _apt -y update || return 1
  APT_UPDATED=true
}

update_apt() {
  log_info "Updating and upgrading apt packages..."
  _apt_update_once || return 1
  _apt -y -o Dpkg::Options::=--force-confold full-upgrade || return 1
  log_success "System packages updated successfully."
}

install_basic_tools() {
  log_info "Installing basic tools..."
  _apt_update_once || return 1
  _apt -y install git tmux wget zip unzip curl htop || return 1
  log_success "Basic tools installed successfully."
}

install_rclone() {
  log_info "Installing Rclone..."
  local -a missing_pkgs=()
  command -v curl >/dev/null 2>&1 || missing_pkgs+=(curl)
  command -v unzip >/dev/null 2>&1 || missing_pkgs+=(unzip)
  if (( ${#missing_pkgs[@]} > 0 )); then
    _apt_update_once && _apt install -y "${missing_pkgs[@]}" || return 1
  fi
  local installer rc
  installer="$(mktemp)" || return 1
  if ! curl -fsSL https://rclone.org/install.sh -o "$installer"; then
    rm -f -- "$installer"
    log_error "Could not download the Rclone installer."
    return 1
  fi
  sudo bash "$installer"
  rc=$?
  rm -f -- "$installer"
  [ $rc -eq 0 ] || return 1
  rclone config file || return 1
  log_success "Rclone installed successfully."
}

PROXY_FRESH_INSTALL=false

install_proxy() {
  log_info "Installing Proxy..."
  local was_running=false
  PROXY_FRESH_INSTALL=false

  if sudo ss -lntp 2>/dev/null | grep -q squid; then
    was_running=true
    log_info "Squid is already running. Applying the supplied account."
  else
    PROXY_FRESH_INSTALL=true
    _apt_update_once || return 1
    _apt install -y squid apache2-utils || return 1
    if ! sudo test -f /etc/squid/squid.conf.orig && sudo test -f /etc/squid/squid.conf; then
      sudo cp -p /etc/squid/squid.conf /etc/squid/squid.conf.orig || return 1
    fi
    cat <<EOF | sudo tee /etc/squid/squid.conf >/dev/null || return 1
auth_param basic program /usr/lib/squid/basic_ncsa_auth /etc/squid/passwd
auth_param basic realm Squid Proxy
acl authenticated proxy_auth REQUIRED
http_access allow authenticated
http_access deny all
http_port ${PROXY_PORT}
forwarded_for delete
via off
EOF
  fi

  local password_file=/etc/squid/passwd
  local -a auth_args=(-i)
  if ! sudo test -f "$password_file"; then
    auth_args+=(-c)
  fi
  printf '%s\n' "$PROXY_PASS" | sudo /usr/bin/htpasswd "${auth_args[@]}" "$password_file" "$PROXY_USER" || return 1
  sudo chmod 640 "$password_file" || return 1
  sudo chgrp proxy "$password_file" 2>/dev/null || true
  sudo squid -k parse || return 1
  if [[ "$was_running" == true ]]; then
    sudo systemctl reload squid || return 1
  else
    sudo systemctl enable squid && sudo systemctl restart squid || return 1
  fi
  log_success "Squid proxy account configured successfully (port ${PROXY_PORT})."
}

change_proxy_port() {
  local new_port=$1
  
  if ! validate_port "$new_port" "Proxy"; then
    return 1
  fi
  
  log_info "Configuring proxy port to $new_port..."
  if sudo grep -q '^http_port[[:space:]]' /etc/squid/squid.conf; then
    sudo sed -i "s/^http_port[[:space:]].*/http_port $new_port/" /etc/squid/squid.conf || return 1
  else
    printf 'http_port %s\n' "$new_port" | sudo tee -a /etc/squid/squid.conf >/dev/null || return 1
  fi
  sudo squid -k parse || return 1
  sudo systemctl reload squid || return 1
  sudo ss -lntp 2>/dev/null | grep squid || true
  log_success "Proxy port configured to $new_port."
}

install_coolify() {
  if sudo docker ps --format '{{.Names}}' 2>/dev/null | grep -qx 'coolify'; then
    log_success "Coolify is already running. Skipping..."
    return 0
  fi
  if ! command -v curl >/dev/null 2>&1; then
    _apt_update_once && _apt install -y curl || return 1
  fi
  # The official installer also installs Docker, so no separate Docker step is needed.
  log_info "Installing Coolify (installs Docker if missing)..."
  local installer
  installer="$(mktemp)" || return 1
  if ! curl -fsSL https://cdn.coollabs.io/coolify/install.sh -o "$installer"; then
    rm -f -- "$installer"
    log_error "Could not download the Coolify installer."
    return 1
  fi
  sudo -H bash "$installer"
  local rc=$?
  rm -f -- "$installer"
  [ $rc -eq 0 ] || return 1
  # Let a non-root user run docker without sudo.
  if [ "$(id -u)" -ne 0 ] && getent group docker >/dev/null; then
    sudo usermod -aG docker "$USER" || return 1
    log_info "Added $USER to the 'docker' group. Open a new SSH session before using docker without sudo."
  fi
  log_success "Coolify installed. Open http://<server-ip>:8000 and create the admin account right away."
  log_warning "Port 8000 is open until restricted in your Cloud Firewall (or Tailscale / IP allow list)."
  log_info "Ports used: 8000 (dashboard), 80/443 (proxy), 6001/6002 (realtime/terminal)."
}

install_tailscale() {
  if command -v tailscale >/dev/null 2>&1; then
    log_success "Tailscale is already installed. Skipping..."
    return 0
  fi
  if ! command -v curl >/dev/null 2>&1; then
    log_info "curl not found; installing curl..."
    _apt_update_once && _apt install -y curl || return 1
  fi
  # Tailscale docs: curl -fsSL https://tailscale.com/install.sh | sh (here: sudo sh when not root)
  log_info "Installing Tailscale: curl -fsSL https://tailscale.com/install.sh | sh"
  local installer rc
  installer="$(mktemp)" || return 1
  if ! curl -fsSL https://tailscale.com/install.sh -o "$installer"; then
    rm -f -- "$installer"
    log_error "Could not download the Tailscale installer."
    return 1
  fi
  sudo sh "$installer"
  rc=$?
  rm -f -- "$installer"
  [ $rc -eq 0 ] || return 1
  if ! command -v tailscale >/dev/null 2>&1; then
    log_error "tailscale not found in PATH after install."
    return 1
  fi
  log_success "Tailscale install finished. Next: sudo tailscale up"
}

cleanup() {
  log_info "Removing unused packages and cleaning apt cache..."
  _apt -y autoremove || return 1
  _apt clean || return 1
  log_success "Cleanup completed successfully."
}

_set_ssh_option() {
  local config="$1" key="$2" value="$3"
  if sudo grep -q "^#\?${key}[[:space:]]" "$config"; then
    sudo sed -i "s/^#\?${key}[[:space:]].*/$key $value/" "$config"
  else
    printf '%s %s\n' "$key" "$value" | sudo tee -a "$config" >/dev/null
  fi
}

configure_ssh_security() {
  log_info "Configuring SSH security..."

  validate_ssh_keys || return 1

  # Disable root password login. Coolify manages its own host over SSH as root, so keep
  # key-only root login when Coolify is selected or already running.
  local root_login="no"
  if [[ "${FLAGS[coolify]:-false}" == "true" ]] ||
    sudo docker ps --format '{{.Names}}' 2>/dev/null | grep -qx 'coolify'; then
    root_login="prohibit-password"
    log_warning "Coolify detected/selected: PermitRootLogin set to prohibit-password (root key login stays allowed)."
  fi

  local use_dropin=false config=/etc/ssh/sshd_config backup="" existed=false restart_failed=false
  if sudo test -d /etc/ssh/sshd_config.d; then
    use_dropin=true
    config=/etc/ssh/sshd_config.d/00-security.conf
    if sudo test -f "$config"; then
      existed=true
      backup=$(sudo mktemp "$config.backup.XXXXXXXX") || return 1
      sudo cp -p "$config" "$backup" || return 1
    fi
    if printf 'PermitRootLogin %s\nPasswordAuthentication no\nKbdInteractiveAuthentication no\nPubkeyAuthentication yes\n' "$root_login" | sudo tee "$config" >/dev/null &&
      sudo sshd -t; then
      if sudo systemctl restart "$SSH_SERVICE"; then
        [[ -n "$backup" ]] && sudo rm -f -- "$backup"
        log_success "SSH security configured successfully."
        log_warning "Password authentication is now DISABLED - SSH keys required!"
        return 0
      fi
      restart_failed=true
    fi
  else
    existed=true
    backup=$(sudo mktemp "$config.backup.XXXXXXXX") || return 1
    sudo cp -p "$config" "$backup" || return 1
    if _set_ssh_option "$config" PermitRootLogin "$root_login" &&
      _set_ssh_option "$config" PasswordAuthentication no &&
      _set_ssh_option "$config" KbdInteractiveAuthentication no &&
      _set_ssh_option "$config" PubkeyAuthentication yes &&
      sudo sshd -t; then
      if sudo systemctl restart "$SSH_SERVICE"; then
        sudo rm -f -- "$backup"
        log_success "SSH security configured successfully."
        log_warning "Password authentication is now DISABLED - SSH keys required!"
        return 0
      fi
      restart_failed=true
    fi
  fi

  log_error "Could not apply SSH security settings. Restoring the previous config."
  if [[ "$use_dropin" == true && "$existed" == false ]]; then
    sudo rm -f -- "$config" || log_error "Could not remove $config."
  elif ! sudo cp -p "$backup" "$config"; then
    log_error "Could not restore $config from $backup."
  fi
  [[ -n "$backup" ]] && sudo rm -f -- "$backup"
  if [[ "$restart_failed" == true ]] && ! sudo systemctl restart "$SSH_SERVICE"; then
    log_error "Could not restart SSH with the restored configuration."
  fi
  return 1
}

install_fail2ban() {
  log_info "Installing and configuring Fail2ban..."

  _apt_update_once || return 1
  _apt install -y fail2ban python3-systemd || return 1

  if ! command -v fail2ban-client >/dev/null 2>&1; then
    log_error "Failed to install Fail2ban. Please check your package manager."
    return 1
  fi

  if sudo test -d /etc/fail2ban/jail.d; then
    printf '[DEFAULT]\nbackend = systemd\n' | sudo tee /etc/fail2ban/jail.d/00-systemd.local >/dev/null || return 1
  fi

  sudo systemctl enable fail2ban || return 1
  sudo systemctl restart fail2ban || return 1

  if systemctl is-active --quiet fail2ban; then
    log_success "Fail2ban installed and running with default configuration."
    echo "📊 Active jails:"
    sudo fail2ban-client status
  else
    log_error "Fail2ban failed to start."
    sudo journalctl -xeu fail2ban.service --no-pager -n 20
    return 1
  fi
}

ask_install() {
  local component="$1"
  local response
  
  while true; do
    echo -e "\n❓ Install $component? (y/N): "
    read -r response
    
    # Default to 'n' if empty
    response=${response:-n}
    
    case "$response" in
      [yY][eE][sS]|[yY]) return 0 ;;
      [nN][oO]|[nN]) return 1 ;;
      *) echo "⚠️  Invalid input. Please enter 'y' for yes or 'n' for no." ;;
    esac
  done
}

# =============================================================================
# COMPONENT REGISTRY & INSTALLATION RUNNER
# =============================================================================

declare -A COMPONENT_REGISTRY=(
  ["apt-update"]="update_apt"
  ["basic-tools"]="install_basic_tools"
  ["ssh-security"]="configure_ssh_security"
  ["fail2ban"]="install_fail2ban"
  ["rclone"]="install_rclone"
  ["coolify"]="install_coolify"
  ["tailscale"]="install_tailscale"
  ["proxy"]="install_proxy"
)

configure_installed_component() {
  case "$1" in
    proxy)
      if [[ "$PROXY_PORT" != "$DEFAULT_PROXY_PORT" && "$PROXY_FRESH_INSTALL" != true ]]; then
        change_proxy_port "$PROXY_PORT"
      fi
      ;;
  esac
}

run_installations() {
  local stop_on_error="${1:-false}"
  local install_performed=false
  local needs_cleanup=false
  local failed=false
  local any_selected=false
  local -a installed_components=()

  for component in "${COMPONENT_ORDER[@]}"; do
    if [[ "${FLAGS[$component]:-false}" == "true" ]]; then
      any_selected=true
      break
    fi
  done

  if [[ "$any_selected" == true ]]; then
    _start_sudo_keepalive || return 1
  fi

  for component in "${COMPONENT_ORDER[@]}"; do
    if [[ "${FLAGS[$component]:-false}" == "true" ]]; then
      local func="${COMPONENT_REGISTRY[$component]}"
      if [[ -n "$func" ]]; then
        log_info "Running: $component"
        if "$func" && configure_installed_component "$component"; then
          installed_components+=("${COMPONENT_DESCRIPTIONS[$component]}")
          install_performed=true
          case "$component" in
            ssh-security) ;;
            *) needs_cleanup=true ;;
          esac
        else
          failed=true
          log_error "Setup step failed: $component"
          if [[ "$stop_on_error" == "true" ]]; then
            _stop_sudo_keepalive
            return 1
          fi
        fi
      fi
    fi
  done

  if [[ "$failed" == true ]]; then
    _stop_sudo_keepalive
    log_error "VPS setup completed with failures."
    return 1
  fi

  if [[ "$install_performed" == true ]]; then
    if [[ "$needs_cleanup" == true ]]; then
      echo ""
      echo "🧹 Final Cleanup"
      cleanup || { _stop_sudo_keepalive; log_error "Final cleanup failed."; return 1; }
    fi
    _stop_sudo_keepalive
    echo ""
    echo "🎉 Installation completed successfully!"
    echo "📋 Summary of what was installed:"
    for component in "${installed_components[@]}"; do
      echo "  • $component"
    done
    echo ""
  else
    _stop_sudo_keepalive
    log_info "No installation performed."
    echo ""
    show_help
  fi
}

new_vps_setup() {
  echo "🚀 Starting interactive VPS setup..."
  echo "Please answer all questions first, then installation will begin."
  echo ""

  declare -A COMPONENT_PROMPTS=(
    ["apt-update"]="system package upgrades"
    ["basic-tools"]="basic tools (git, tmux, wget, curl, htop)"
    ["ssh-security"]="SSH Security (key-only, no password)"
    ["fail2ban"]="Fail2ban (intrusion prevention)"
    ["rclone"]="Rclone (cloud storage sync)"
    ["coolify"]="Coolify (self-hosted PaaS, installs Docker)"
    ["tailscale"]="Tailscale (mesh VPN)"
    ["proxy"]="Squid Proxy (port ${DEFAULT_PROXY_PORT})"
  )

  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo "  CONFIGURATION QUESTIONS"
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

  local any_yes=false
  local component
  for component in "${COMPONENT_ORDER[@]}"; do
    case "$component" in
      apt-update)   echo -e "\n📦 Step 1/4: System Updates & Essential Packages" ;;
      ssh-security) echo -e "\n🔒 Step 2/4: Security Configuration" ;;
      rclone)       echo -e "\n☁️ Step 3/4: Cloud & File Management" ;;
      proxy)        echo -e "\n🌐 Step 4/4: Proxy & Networking" ;;
    esac
    if ask_install "${COMPONENT_PROMPTS[$component]}"; then
      FLAGS["$component"]=true
      any_yes=true
    fi
  done

  if [[ "$any_yes" == false ]]; then
    echo ""
    echo "No changes made."
    return 0
  fi

  if [[ "${FLAGS[proxy]}" == true ]]; then
    validate_proxy_credentials || return 1
  fi
  if [[ "${FLAGS[ssh-security]}" == true ]]; then
    validate_ssh_keys || return 1
  fi

  echo ""
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo "  STARTING INSTALLATION"
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo ""

  run_installations true || return 1

  echo ""
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo "✅ Interactive VPS setup completed!"
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo ""
}

# Check if no parameters passed - run interactive VPS setup by default
if [ $# -eq 0 ]; then
    new_vps_setup && exit 0
    log_error "Interactive VPS setup failed."
    exit 1
fi

# --- Run Installs ---
run_installations


