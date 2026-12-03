#!/bin/bash

# =============================================================================
# VPS Setup Script - Comprehensive VPS Configuration and Tool Installation
# =============================================================================
#
# Docs: docs/vps-setup.md
#
# Quick Start: ./setup.sh (interactive) or ./setup.sh --help
#
# =============================================================================

set -uo pipefail  # Exit on undefined vars, pipe failures (not -e for interactive mode)

export DEBIAN_FRONTEND=noninteractive

# =============================================================================
# CONSTANTS AND CONFIGURATION
# =============================================================================

# Default ports
readonly DEFAULT_PROXY_PORT="3128"
readonly DEFAULT_SSH_PORT="22"
readonly DEFAULT_XRDP_PORT="3389"

# Squid credentials must be supplied when proxy setup is selected.
readonly PROXY_USER="${PROXY_USER:-}"
readonly PROXY_PASS="${PROXY_PASS:-}"

# User password (load from environment variable)
readonly USER_PASSWORD="${USER_PASSWORD:-}"

# Script directory
readonly SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
readonly CONFIG_DIR="$SCRIPT_DIR/fail2ban-configs"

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

# Error handler (disabled by default for interactive mode compatibility)
# Uncomment the trap below if you want strict error handling
# error_handler() {
#     local line_num=$1
#     log_error "Error occurred in script at line: $line_num"
#     log_error "Last command exit code: $?"
# }
# trap 'error_handler ${LINENO}' ERR

# =============================================================================
# FLAG AND VALUE MANAGEMENT
# =============================================================================

# Every step, in the order it runs. Help, validation and the runner all read this list.
readonly COMPONENT_ORDER=(
  apt-update basic-tools set-password firewall ssh-security fail2ban
  fnm python uv rclone coolify tailscale proxy zsh zimfw bash-it zoxide eza fastfetch
  xrdp verify-xrdp
)

declare -A COMPONENT_DESCRIPTIONS=(
  ["apt-update"]="System updates"
  ["basic-tools"]="Basic tools (git, tmux, wget, curl, etc.)"
  ["set-password"]="Password change"
  ["firewall"]="UFW Firewall"
  ["ssh-security"]="SSH Security (key-only)"
  ["fail2ban"]="Fail2ban intrusion prevention"
  ["fnm"]="Node.js (FNM - Fast Node Manager)"
  ["python"]="Python"
  ["uv"]="UV Python package manager"
  ["rclone"]="Rclone cloud storage sync"
  ["coolify"]="Coolify (self-hosted PaaS + Docker)"
  ["tailscale"]="Tailscale mesh VPN"
  ["proxy"]="Squid proxy server"
  ["zsh"]="Zsh shell"
  ["zimfw"]="Zim framework"
  ["bash-it"]="Bash-it framework"
  ["zoxide"]="Zoxide (smart cd)"
  ["eza"]="Eza (ls replacement)"
  ["fastfetch"]="Fastfetch system info"
  ["xrdp"]="XRDP remote desktop"
  ["verify-xrdp"]="XRDP verification"
)

declare -A FLAGS=()
for component in "${COMPONENT_ORDER[@]}"; do FLAGS["$component"]=false; done

declare -A VALUES=(
  ["proxy-port"]="$DEFAULT_PROXY_PORT"
  ["ssh-port"]="$DEFAULT_SSH_PORT"
  ["xrdp-port"]="$DEFAULT_XRDP_PORT"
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
  -ssh-port=PORT    Extra SSH port opened in UFW (sshd stays on 22)
  -xrdp-port=PORT   XRDP port (default 33899)
  -h, --help        Show this help

Environment:
  USER_PASSWORD             Required by -set-password
  PROXY_USER, PROXY_PASS    Required by -proxy

Example: ./setup.sh -apt-update -basic-tools -firewall -ssh-security -fail2ban
Docs:    docs/vps-setup.md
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
  elif [[ "$flag" == docker ]]; then
    log_warning "-docker was removed; use -coolify (its installer also installs Docker)."
  elif [[ "$flag" == qbittorrent || "$flag" == firefox ]]; then
    log_warning "-$flag was removed and will be ignored."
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

# Convert flags to variables for backwards compatibility
INSTALL_FNM=${FLAGS["fnm"]}
INSTALL_RCLONE=${FLAGS["rclone"]}
INSTALL_COOLIFY=${FLAGS["coolify"]}
INSTALL_XRDP=${FLAGS["xrdp"]}
INSTALL_PROXY=${FLAGS["proxy"]}
INSTALL_PYTHON=${FLAGS["python"]}
INSTALL_ZSH=${FLAGS["zsh"]}
INSTALL_ZIMFW=${FLAGS["zimfw"]}
INSTALL_BASH_IT=${FLAGS["bash-it"]}
UPDATE_APT=${FLAGS["apt-update"]}
INSTALL_BASIC_TOOLS=${FLAGS["basic-tools"]}
INSTALL_UV=${FLAGS["uv"]}
INSTALL_EZA=${FLAGS["eza"]}
INSTALL_ZOXIDE=${FLAGS["zoxide"]}
INSTALL_FASTFETCH=${FLAGS["fastfetch"]}
SET_PASSWORD=${FLAGS["set-password"]}
VERIFY_XRDP=${FLAGS["verify-xrdp"]}
INSTALL_FIREWALL=${FLAGS["firewall"]}
PROXY_PORT=${VALUES["proxy-port"]}
SSH_PORT=${VALUES["ssh-port"]}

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

# Function to change user password
change_password() {
    if [[ -z "$USER_PASSWORD" ]]; then
        log_error "USER_PASSWORD environment variable is not set"
        log_error "Please set USER_PASSWORD before running this script"
        return 1
    fi
    
    log_info "Changing user password..."
    printf '%s:%s\n' "$USER" "$USER_PASSWORD" | sudo chpasswd || return 1
    log_success "Password changed successfully"
}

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

# Reject bad input before changing the host.
validate_port "${VALUES[proxy-port]}" "proxy" || exit 1
validate_port "${VALUES[ssh-port]}" "SSH" || exit 1
validate_port "${VALUES[xrdp-port]}" "XRDP" || exit 1
if [[ "$INSTALL_PROXY" == true ]]; then
  validate_proxy_credentials || exit 1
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

update_apt() {
  log_info "Updating and upgrading apt packages..."
  sudo apt -y update || return 1
  sudo apt -y upgrade || return 1
  sudo apt -y full-upgrade || return 1
  sudo apt --fix-broken install -y || return 1
  sudo apt -y autoremove || return 1
  sudo apt -y autoclean || return 1
  log_success "System packages updated successfully."
}

install_xrdp() {
  log_info "Installing XRDP (Remote Desktop)..."
  
  # Check if XRDP is already installed
  if systemctl is-active --quiet xrdp; then
    log_success "XRDP is already installed and running. Skipping..."
    return 0
  fi
  
  # Install XRDP and XFCE4
  sudo DEBIAN_FRONTEND=noninteractive apt -y install xfce4 || return 1
  sudo apt install -y xfce4-session || return 1
  sudo apt -y install xrdp || return 1
  
  # Enable and start XRDP service
  sudo systemctl enable xrdp || return 1
  sudo systemctl start xrdp || return 1
  
  # Configure XFCE4 as default session
  echo xfce4-session >~/.xsession || return 1
  
  # Verify installation
  if systemctl is-active --quiet xrdp; then
    log_success "XRDP installed and started successfully."
  else
    log_error "XRDP installation failed."
    return 1
  fi
}

change_xrdp_port() {
  local new_port=$1
  
  # Validate port number
  if ! validate_port "$new_port" "XRDP"; then
    return 1
  fi
  
  log_info "Changing XRDP port to $new_port..."
  
  # Check if XRDP is installed
  if ! systemctl is-active --quiet xrdp; then
    log_error "XRDP is not installed or not running. Please install XRDP first."
    return 1
  fi
  
  # Backup original config
  sudo cp /etc/xrdp/xrdp.ini /etc/xrdp/xrdp.ini.backup || return 1
  
  # Change port in configuration
  if sudo sed -i "s/^port=.*/port=$new_port/" /etc/xrdp/xrdp.ini &&
    sudo grep -qx "port=$new_port" /etc/xrdp/xrdp.ini &&
    sudo systemctl restart xrdp; then
    log_success "XRDP port changed to $new_port successfully."
  else
    log_error "Failed to change XRDP port. Restoring backup..."
    sudo cp /etc/xrdp/xrdp.ini.backup /etc/xrdp/xrdp.ini
    sudo systemctl restart xrdp
    return 1
  fi
}

verify_xrdp_setup() {
  echo "🔍 Verifying XRDP setup..."
  
  # Check if XRDP service is running
  if systemctl is-active --quiet xrdp; then
    echo "✅ XRDP service is running"
  else
    echo "❌ XRDP service is not running"
    return 1
  fi
  
  # Check if XRDP is enabled
  if systemctl is-enabled --quiet xrdp; then
    echo "✅ XRDP service is enabled (starts on boot)"
  else
    echo "❌ XRDP service is not enabled"
  fi
  
  # Check XRDP port
  local xrdp_port=$(grep "^port=" /etc/xrdp/xrdp.ini | cut -d'=' -f2)
  echo "✅ XRDP is configured on port: $xrdp_port"
  
  # Check if port is listening
  if netstat -tlnp | grep -q ":$xrdp_port "; then
    echo "✅ XRDP is listening on port $xrdp_port"
  else
    echo "❌ XRDP is not listening on port $xrdp_port"
    return 1
  fi
  
  # Check firewall status
  if command -v ufw >/dev/null 2>&1; then
    if ufw status | grep -q "$xrdp_port"; then
      echo "✅ Firewall allows XRDP port $xrdp_port"
    else
      echo "⚠️  Firewall may block XRDP port $xrdp_port"
    fi
  fi
  
  # Check XFCE4 session configuration
  if [ -f ~/.xsession ] && grep -q "xfce4-session" ~/.xsession; then
    echo "✅ XFCE4 session is configured"
  else
    echo "❌ XFCE4 session is not configured"
  fi
  
  echo ""
  echo "🎯 XRDP Connection Information:"
  echo "  • Server IP: $(curl -s ifconfig.me 2>/dev/null || echo 'Check your VPS IP')"
  echo "  • Port: $xrdp_port"
  echo "  • Username: $USER"
  echo "  • Password: Set via USER_PASSWORD environment variable (if you used -set-password flag)"
  echo ""
  echo "📱 To connect:"
  echo "  1. Use Windows Remote Desktop Connection"
  echo "  2. Use macOS Screen Sharing"
  echo "  3. Use Linux: rdesktop or Remmina"
  echo "  4. Use mobile: Microsoft RDP app"
}

install_zsh() {
  local zsh_bin
  if ! zsh_bin=$(command -v zsh); then
    log_info "Installing Zsh..."
    sudo apt update -y || return 1
    sudo apt install -y git zsh || return 1
    zsh_bin=$(command -v zsh) || return 1
  fi

  if [[ "${SHELL:-}" != "$zsh_bin" ]]; then
    chsh -s "$zsh_bin" || return 1
    log_success "Zsh set as default shell. Log out and back in for the change to take effect."
  else
    log_info "Zsh is already your default shell."
  fi
}

install_zimfw() {
  log_info "Installing zimfw (Zim Framework for Zsh)..."
  
  # Check if zsh is installed
  if ! command -v zsh >/dev/null 2>&1; then
    log_info "Zsh is required for zimfw. Installing zsh first..."
    install_zsh || return 1
  fi
  
  # Install zimfw
  curl -fsSL https://raw.githubusercontent.com/zimfw/install/master/install.zsh | zsh || return 1

  # Ensure skip_global_compinit=1 is added to ~/.zshenv
  if ! grep -q "skip_global_compinit=1" ~/.zshenv 2>/dev/null; then
    echo "skip_global_compinit=1" >> ~/.zshenv
  fi

  # Verify installation
  if [ -f "${ZDOTDIR:-${HOME}}/.zimrc" ]; then
    log_success "zimfw installed successfully."
  else
    log_error "zimfw installation failed."
    return 1
  fi
}

install_bash_it() {
  log_info "Installing bash-it (community bash framework)..."
  
  # Check if bash-it is already installed
  if [ -d ~/.bash_it ]; then
    log_warning "bash-it is already installed at ~/.bash_it"
    log_info "Skipping bash-it installation."
    return 0
  fi
  
  # Clone bash-it repository
  log_info "Cloning bash-it repository..."
  if git clone --depth=1 https://github.com/Bash-it/bash-it.git ~/.bash_it; then
    log_success "bash-it repository cloned successfully."
  else
    log_error "Failed to clone bash-it repository."
    return 1
  fi
  
  # Run installation script
  log_info "Running bash-it installation script..."
  if bash ~/.bash_it/install.sh --no-modify-config; then
    log_success "bash-it installed successfully."
    log_info "To enable bash-it, add the following to your ~/.bashrc:"
    log_info "  export BASH_IT=\"\$HOME/.bash_it\""
    log_info "  source \"\$BASH_IT/bash_it.sh\""
  else
    log_error "bash-it installation script failed."
    return 1
  fi
}

install_zoxide() {
  log_info "Installing zoxide (a smarter cd command)..."
  
  # Install required dependencies
  sudo apt update -y
  sudo apt install -y curl

  # Install zoxide using the official installation script
  curl -sSfL https://raw.githubusercontent.com/ajeetdsouza/zoxide/main/install.sh | sh

  # Add zoxide initialization to shell configuration
  if [[ -f "$HOME/.zshrc" ]]; then
    # Check if zoxide init is already in .zshrc
    if ! grep -q "zoxide init" "$HOME/.zshrc"; then
      echo "# Initialize zoxide" >> "$HOME/.zshrc"
      echo 'eval "$(zoxide init zsh)"' >> "$HOME/.zshrc"
    fi
  fi
  
  if [[ -f "$HOME/.bashrc" ]]; then
    # Check if zoxide init is already in .bashrc
    if ! grep -q "zoxide init" "$HOME/.bashrc"; then
      echo "# Initialize zoxide" >> "$HOME/.bashrc"
      echo 'eval "$(zoxide init bash)"' >> "$HOME/.bashrc"
    fi
  fi
  
  sudo mv ~/.local/bin/zoxide /usr/local/bin/ 2>/dev/null || true

  # Verify installation
  if command -v zoxide >/dev/null 2>&1; then
    log_success "zoxide installed successfully: $(zoxide --version)"
  else
    log_error "zoxide installation failed."
    return 1
  fi
}

install_eza() {
  log_info "Installing eza (a replacement for ls)..."
  sudo apt update -y
  sudo apt install -y gpg
  sudo mkdir -p /etc/apt/keyrings
  wget -qO- https://raw.githubusercontent.com/eza-community/eza/main/deb.asc | sudo gpg --dearmor -o /etc/apt/keyrings/gierens.gpg
  echo "deb [signed-by=/etc/apt/keyrings/gierens.gpg] http://deb.gierens.de stable main" | sudo tee /etc/apt/sources.list.d/gierens.list
  sudo chmod 644 /etc/apt/keyrings/gierens.gpg /etc/apt/sources.list.d/gierens.list
  sudo apt update -y
  sudo apt install -y eza
  
  # Verify installation
  if command -v eza >/dev/null 2>&1; then
    log_success "eza installed successfully: $(eza --version)"
  else
    log_error "eza installation failed."
    return 1
  fi
}

install_fastfetch() {
  log_info "Installing fastfetch (a fast system information tool)..."

  # Check if already installed
  if command -v fastfetch >/dev/null 2>&1; then
    log_success "fastfetch is already installed: $(fastfetch --version)"
    return 0
  fi

  # Try installing from PPA first (for Ubuntu 22.04 and earlier)
  if sudo add-apt-repository ppa:zhangsongcui3371/fastfetch -y 2>/dev/null; then
    sudo apt update -y
    if sudo apt install -y fastfetch 2>/dev/null; then
      log_success "fastfetch installed from PPA"
      return 0
    fi
  fi

  # If PPA fails, install from GitHub releases
  log_info "Installing fastfetch from GitHub releases..."
  
  # Detect architecture
  ARCH=$(uname -m)
  case $ARCH in
    x86_64)
      FASTFETCH_ARCH="amd64"
      ;;
    aarch64|arm64)
      FASTFETCH_ARCH="aarch64"
      ;;
    *)
      log_error "Unsupported architecture: $ARCH"
      return 1
      ;;
  esac

  # Download and install latest release
  FASTFETCH_VERSION=$(curl -s https://api.github.com/repos/fastfetch-cli/fastfetch/releases/latest | grep '"tag_name"' | sed -E 's/.*"([^"]+)".*/\1/')
  
  if [ -z "$FASTFETCH_VERSION" ]; then
    log_error "Failed to get fastfetch version"
    return 1
  fi

  FASTFETCH_URL="https://github.com/fastfetch-cli/fastfetch/releases/download/${FASTFETCH_VERSION}/fastfetch-linux-${FASTFETCH_ARCH}.deb"
  
  wget -q "$FASTFETCH_URL" -O /tmp/fastfetch.deb
  
  if [ -f /tmp/fastfetch.deb ]; then
    sudo dpkg -i /tmp/fastfetch.deb
    sudo apt install -f -y  # Fix any dependency issues
    rm /tmp/fastfetch.deb
  else
    log_error "Failed to download fastfetch"
    return 1
  fi

  # Verify installation
  if command -v fastfetch >/dev/null 2>&1; then
    log_success "fastfetch installed successfully: $(fastfetch --version)"
  else
    log_error "fastfetch installation failed."
    return 1
  fi
}

install_basic_tools() {
  log_info "Installing basic tools..."
  sudo apt -y update || return 1
  
  # Install essential tools (required)
  sudo apt -y install git tmux wget build-essential zip unzip net-tools curl htop || return 1
  
  # Install optional tools (may not be available in all repos)
  sudo apt -y install bat || log_warning "bat not available (may need manual installation)"
  sudo apt -y install uget || log_warning "uget not available (may need PPA on Ubuntu)"
  
  log_success "Basic tools installed successfully."
  log_info "Note: 'bat' executable is named 'batcat' on Ubuntu/Debian systems"
}

install_uv() {
  log_info "Installing uv..."
  curl -LsSf https://astral.sh/uv/install.sh | sh || return 1
  log_success "uv installed successfully."
}

install_rclone() {
  log_info "Installing Rclone..."
  curl -fsSL https://rclone.org/install.sh | sudo bash || return 1
  rclone config file || return 1
  log_success "Rclone installed successfully."
}

install_fnm() {
  # Check if fnm is already installed
  if command -v fnm >/dev/null 2>&1; then
    log_success "FNM is already installed: $(fnm --version)"
    return 0
  fi
  
  log_info "Installing FNM (Fast Node Manager)..."
  
  # Ensure curl and unzip are installed
  if ! command -v curl >/dev/null 2>&1; then
    log_info "curl is required for FNM. Installing curl..."
    sudo apt update -y
    sudo apt install -y curl
  fi
  
  if ! command -v unzip >/dev/null 2>&1; then
    log_info "unzip is required for FNM. Installing unzip..."
    sudo apt update -y
    sudo apt install -y unzip
  fi
  
  # Install FNM using the official installation script
  if curl -fsSL https://fnm.vercel.app/install | bash; then
    log_success "FNM installation script completed."
    
    # Source FNM in current shell session
    export PATH="$HOME/.local/share/fnm:$PATH"
    eval "$(fnm env --use-on-cd)"
    
    # Add FNM initialization to shell configuration files
    if [[ -f "$HOME/.bashrc" ]]; then
      if ! grep -q "fnm env" "$HOME/.bashrc"; then
        echo "" >> "$HOME/.bashrc"
        echo "# Initialize FNM (Fast Node Manager)" >> "$HOME/.bashrc"
        echo 'export PATH="$HOME/.local/share/fnm:$PATH"' >> "$HOME/.bashrc"
        echo 'eval "$(fnm env --use-on-cd)"' >> "$HOME/.bashrc"
      fi
    fi
    
    if [[ -f "$HOME/.zshrc" ]]; then
      if ! grep -q "fnm env" "$HOME/.zshrc"; then
        echo "" >> "$HOME/.zshrc"
        echo "# Initialize FNM (Fast Node Manager)" >> "$HOME/.zshrc"
        echo 'export PATH="$HOME/.local/share/fnm:$PATH"' >> "$HOME/.zshrc"
        echo 'eval "$(fnm env --use-on-cd)"' >> "$HOME/.zshrc"
      fi
    fi
    
    # Verify installation
    if command -v fnm >/dev/null 2>&1; then
      log_success "FNM installed successfully: $(fnm --version)"
      log_info "To use FNM, restart your shell or run: source ~/.bashrc (or ~/.zshrc)"
      log_info "Then install Node.js with: fnm install --lts"
    else
      log_warning "FNM installed but not available in current shell. Please restart your shell."
      log_info "After restart, install Node.js with: fnm install --lts"
    fi
  else
    log_error "FNM installation failed."
    return 1
  fi
}

install_proxy() {
  log_info "Installing Proxy..."

  if sudo netstat -lntp 2>/dev/null | grep -q squid; then
    log_info "Squid is already running. Applying the supplied account."
  else
    sudo apt -y update || return 1
    sudo apt install -y curl net-tools || return 1
    local installer status
    installer=$(mktemp) || return 1
    curl -fsSL https://raw.githubusercontent.com/serverok/squid-proxy-installer/master/squid3-install.sh -o "$installer" &&
      sudo bash "$installer" -y
    status=$?
    rm -f -- "$installer"
    if (( status != 0 )); then
      log_error "Could not download or run the Squid installer."
      return 1
    fi
  fi

  local password_file=/etc/squid/passwd
  local -a auth_args=(-i)
  if ! sudo test -f "$password_file"; then
    auth_args+=(-c)
  fi
  printf '%s\n' "$PROXY_PASS" | sudo /usr/bin/htpasswd "${auth_args[@]}" "$password_file" "$PROXY_USER" || return 1
  sudo systemctl reload squid || return 1
  log_success "Squid proxy account configured successfully."
}

change_proxy_port() {
  local new_port=$1
  
  if ! validate_port "$new_port" "Proxy"; then
    return 1
  fi
  
  log_info "Configuring proxy port to $new_port..."
  sudo sed -i "s/^http_port .*/http_port $new_port/" /etc/squid/squid.conf || return 1
  sudo systemctl reload squid || return 1
  sudo netstat -lntp 2>/dev/null || true
  log_success "Proxy port configured to $new_port."
}

install_coolify() {
  if sudo docker ps --format '{{.Names}}' 2>/dev/null | grep -qx 'coolify'; then
    log_success "Coolify is already running. Skipping..."
    return 0
  fi
  if ! command -v curl >/dev/null 2>&1; then
    sudo apt update -y && sudo apt install -y curl || return 1
  fi
  # The official installer also installs Docker, so no separate Docker step is needed.
  log_info "Installing Coolify (installs Docker if missing)..."
  local installer
  installer="$(mktemp)" || return 1
  if ! curl -fsSL https://cdn.coollabs.io/coolify/install.sh -o "$installer"; then
    rm -f "$installer"
    log_error "Could not download the Coolify installer."
    return 1
  fi
  sudo bash "$installer"
  local rc=$?
  rm -f "$installer"
  [ $rc -eq 0 ] || return 1
  # Let a non-root user run docker without sudo (needed for the docker compose stack).
  if [ "$(id -u)" -ne 0 ] && getent group docker >/dev/null; then
    sudo usermod -aG docker "$USER" || return 1
    log_info "Added $USER to the 'docker' group. Open a new SSH session before using docker without sudo."
  fi
  log_success "Coolify installed. Open http://<server-ip>:8000 and create the admin account right away."
  log_warning "Docker-published ports bypass UFW, and port 8000 is open to the internet until you restrict it (Tailscale or an IP allow list)."
  log_info "Ports used: 8000 (dashboard), 80/443 (proxy), 6001/6002 (realtime/terminal)."
}

install_tailscale() {
  if ! command -v curl >/dev/null 2>&1; then
    log_info "curl not found; installing curl..."
    sudo apt update -y
    sudo apt install -y curl
  fi
  if ! command -v curl >/dev/null 2>&1; then
    log_error "curl is required but could not be installed."
    return 1
  fi
  # Tailscale docs: curl -fsSL https://tailscale.com/install.sh | sh (here: sudo sh when not root)
  log_info "Installing Tailscale: curl -fsSL https://tailscale.com/install.sh | sh"
  curl -fsSL https://tailscale.com/install.sh | sudo sh || return 1
  if ! command -v tailscale >/dev/null 2>&1; then
    log_error "tailscale not found in PATH after install."
    return 1
  fi
  log_success "Tailscale install finished. Next: sudo tailscale up"
}

install_python() {
  log_info "Installing Python..."
  sudo apt -y update || return 1
  sudo apt -y install python3 python3-pip || return 1

  # config python
  sudo update-alternatives --install /usr/bin/python python /usr/bin/python3 1 || return 1
  sudo update-alternatives --config python || return 1
  python -V || return 1
  log_success "Python installed successfully."
}

cleanup() {
  log_info "Removing unused packages and cleaning apt cache..."
  sudo apt autoremove -y || return 1
  sudo apt autoclean || return 1
  sudo apt clean || return 1
  log_success "Cleanup completed successfully."
}

_choice_yes() {
  local key="$1"
  if ! declare -p CHOICES >/dev/null 2>&1; then
    return 1
  fi
  [[ "${CHOICES[$key]:-no}" == "yes" ]]
}

_ufw_allow_port() {
  local port="$1"
  local name="$2"
  if ! validate_port "$port" "$name"; then
    return 1
  fi
  sudo ufw allow "${port}/tcp"
}

configure_firewall() {
  log_info "Configuring firewall (UFW)..."

  sudo apt install -y ufw || return 1

  sudo ufw default deny incoming || return 1
  sudo ufw default allow outgoing || return 1

  # sshd is left on 22; -ssh-port only opens an extra hole and must not replace 22.
  _ufw_allow_port "$SSH_PORT" "SSH" || return 1
  if [[ "$SSH_PORT" != "22" ]]; then
    _ufw_allow_port "22" "SSH" || return 1
  fi

  if [[ "${FLAGS[proxy]:-false}" == "true" ]]; then
    _ufw_allow_port "$PROXY_PORT" "proxy" || return 1
  elif _choice_yes proxy; then
    _ufw_allow_port "31288" "proxy" || return 1
  fi

  if [[ "${FLAGS[xrdp]:-false}" == "true" ]]; then
    if [[ "${VALUES[xrdp-port]}" != "$DEFAULT_XRDP_PORT" ]]; then
      _ufw_allow_port "${VALUES[xrdp-port]}" "XRDP" || return 1
    else
      _ufw_allow_port "33899" "XRDP" || return 1
    fi
  elif _choice_yes xrdp; then
    _ufw_allow_port "33899" "XRDP" || return 1
  fi

  if [[ "${FLAGS[coolify]:-false}" == "true" ]] || _choice_yes coolify; then
    _ufw_allow_port "80" "HTTP" || return 1
    _ufw_allow_port "443" "HTTPS" || return 1
    _ufw_allow_port "8000" "Coolify dashboard" || return 1
  fi

  sudo ufw --force enable || return 1

  log_success "Firewall configured (incoming denied; SSH and selected service ports allowed)."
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
  
  # Configure SSH security settings
  # Disable root login. Coolify manages its own host over SSH as root, so keep
  # key-only root login when Coolify is selected.
  local root_login="no"
  if [[ "${FLAGS[coolify]:-false}" == "true" ]] || _choice_yes coolify; then
    root_login="prohibit-password"
    log_warning "Coolify selected: PermitRootLogin set to prohibit-password (root key login stays allowed)."
  fi

  local config=/etc/ssh/sshd_config backup restart_failed=false
  backup=$(sudo mktemp "$config.backup.XXXXXXXX") || return 1
  sudo cp -p "$config" "$backup" || return 1
  if _set_ssh_option "$config" PermitRootLogin "$root_login" &&
    _set_ssh_option "$config" PasswordAuthentication no &&
    _set_ssh_option "$config" PubkeyAuthentication yes &&
    sudo sshd -t; then
    if sudo systemctl restart "$SSH_SERVICE"; then
      log_success "SSH security configured successfully."
      log_warning "Password authentication is now DISABLED - SSH keys required!"
      return 0
    fi
    restart_failed=true
  fi

  log_error "Could not apply SSH security settings. Restoring the previous config."
  if ! sudo cp -p "$backup" "$config"; then
    log_error "Could not restore $config from $backup."
  elif [[ "$restart_failed" == true ]] && ! sudo systemctl restart "$SSH_SERVICE"; then
    log_error "Could not restart SSH with the restored configuration."
  fi
  return 1
}

install_fail2ban() {
  log_info "Installing and configuring Fail2ban..."
  
  # Update package list
  sudo apt update -y
  
  # Install Fail2ban first
  log_info "Installing Fail2ban..."
  sudo apt install -y fail2ban
  
  # Check if fail2ban was installed successfully
  if ! command -v fail2ban-client >/dev/null 2>&1; then
    log_error "Failed to install Fail2ban. Please check your package manager."
    return 1
  fi
  
  log_success "Fail2ban installed successfully"
  
  # Check if config files exist
  if [ ! -f "$CONFIG_DIR/fail2ban-jail.local" ]; then
    log_warning "Warning: fail2ban-jail.local not found in $CONFIG_DIR"
    log_info "Using default Fail2ban configuration"
    
    # Enable and start with default config
    sudo systemctl enable fail2ban
    sudo systemctl start fail2ban
    
    if systemctl is-active --quiet fail2ban; then
      log_success "Fail2ban installed and running with default configuration"
      echo "📊 Active jails:"
      sudo fail2ban-client status
    else
      log_error "Fail2ban failed to start"
      return 1
    fi
    return 0
  fi
  
  # Backup existing jail.local if it exists
  if [ -f /etc/fail2ban/jail.local ]; then
    sudo cp /etc/fail2ban/jail.local /etc/fail2ban/jail.local.backup.$(date +%Y%m%d_%H%M%S)
    log_success "Existing jail.local backed up"
  fi
  
  # Copy configuration files
  log_info "Copying configuration files from fail2ban-configs/..."
  
  # Copy jail configuration
  if sudo cp "$CONFIG_DIR/fail2ban-jail.local" /etc/fail2ban/jail.local 2>/dev/null; then
    log_success "Copied jail.local"
  else
    log_error "Failed to copy jail.local"
    return 1
  fi
  
  # Start and enable Fail2ban
  sudo systemctl enable fail2ban
  sudo systemctl restart fail2ban
  
  # Wait for service to start
  sleep 2
  
  # Verify installation
  if systemctl is-active --quiet fail2ban; then
    echo ""
    log_success "Fail2ban installed and configured successfully."
    echo ""
    echo "📊 Active jails:"
    sudo fail2ban-client status
    echo ""
    
    echo "🔒 Security Configuration:"
    echo "  • SSH: 5 attempts → 1 day ban"
    echo "  • Recidive: 2 bans in 7 days → 30 day ban"
    echo ""
    echo "📁 Configuration loaded from: $CONFIG_DIR"
  else
    log_error "Fail2ban installation failed."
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

new_vps_setup() {
  echo "🚀 Starting interactive VPS setup..."
  echo "Please answer all questions first, then installation will begin."
  echo ""
  
  # Declare associative array for user choices
  declare -A CHOICES
  
  # ========== ASK ALL QUESTIONS FIRST ==========
  
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo "  CONFIGURATION QUESTIONS"
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo ""
  
  # Password
  echo "💾 Password:"
  if ask_install "Change password (requires USER_PASSWORD environment variable)"; then
    CHOICES["password"]="yes"
  else
    CHOICES["password"]="no"
  fi
  
  # System updates
  echo ""
  echo "📦 Step 1/8: System Updates & Essential Packages"
  if ask_install "system package upgrades"; then
    CHOICES["apt_update"]="yes"
  else
    CHOICES["apt_update"]="no"
  fi
  if ask_install "basic tools (git, tmux, wget, curl, htop)"; then
    CHOICES["basic_tools"]="yes"
  else
    CHOICES["basic_tools"]="no"
  fi
  
  # Security
  echo ""
  echo "🔒 Step 2/8: Security Configuration"
  if ask_install "UFW Firewall"; then
    CHOICES["firewall"]="yes"
  else
    CHOICES["firewall"]="no"
  fi
  if ask_install "SSH Security (key-only, no password)"; then
    CHOICES["ssh_security"]="yes"
  else
    CHOICES["ssh_security"]="no"
  fi
  if ask_install "Fail2ban (intrusion prevention)"; then
    CHOICES["fail2ban"]="yes"
  else
    CHOICES["fail2ban"]="no"
  fi
  
  # Development tools
  echo ""
  echo "🛠️ Step 3/8: Development Tools"
  if ask_install "FNM (Fast Node Manager)"; then
    CHOICES["fnm"]="yes"
  else
    CHOICES["fnm"]="no"
  fi
  if ask_install "Python"; then
    CHOICES["python"]="yes"
  else
    CHOICES["python"]="no"
  fi
  if ask_install "UV (Python package manager)"; then
    CHOICES["uv"]="yes"
  else
    CHOICES["uv"]="no"
  fi
  
  # Cloud and containers
  echo ""
  echo "☁️ Step 4/8: Cloud & File Management"
  if ask_install "Rclone (cloud storage sync)"; then
    CHOICES["rclone"]="yes"
  else
    CHOICES["rclone"]="no"
  fi
  if ask_install "Coolify (self-hosted PaaS, installs Docker)"; then
    CHOICES["coolify"]="yes"
  else
    CHOICES["coolify"]="no"
  fi
  if ask_install "Tailscale (mesh VPN)"; then
    CHOICES["tailscale"]="yes"
  else
    CHOICES["tailscale"]="no"
  fi
  
  # Proxy
  echo ""
  echo "🌐 Step 5/8: Proxy & Networking"
  if ask_install "Squid Proxy (port 31288)"; then
    CHOICES["proxy"]="yes"
  else
    CHOICES["proxy"]="no"
  fi
  
  # Shell improvements
  echo ""
  echo "🐚 Step 6/8: Shell & Terminal Improvements"
  if ask_install "Zsh shell"; then
    CHOICES["zsh"]="yes"
  else
    CHOICES["zsh"]="no"
  fi
  if ask_install "Zim framework (Zsh)"; then
    CHOICES["zimfw"]="yes"
  else
    CHOICES["zimfw"]="no"
  fi
  if ask_install "Bash-it framework (Bash)"; then
    CHOICES["bash-it"]="yes"
  else
    CHOICES["bash-it"]="no"
  fi
  if ask_install "Zoxide (smart cd)"; then
    CHOICES["zoxide"]="yes"
  else
    CHOICES["zoxide"]="no"
  fi
  if ask_install "Eza (modern ls)"; then
    CHOICES["eza"]="yes"
  else
    CHOICES["eza"]="no"
  fi
  if ask_install "Fastfetch (system info)"; then
    CHOICES["fastfetch"]="yes"
  else
    CHOICES["fastfetch"]="no"
  fi
  
  # Additional tools
  echo ""
  echo "📱 Step 7/8: Additional Tools"
  if ask_install "XRDP (remote desktop on port 33899)"; then
    CHOICES["xrdp"]="yes"
  else
    CHOICES["xrdp"]="no"
  fi
  
  # ========== INSTALLATION PHASE ==========

  local any_yes=false
  local choice_key
  for choice_key in "${!CHOICES[@]}"; do
    if [ "${CHOICES[$choice_key]}" = "yes" ]; then
      any_yes=true
      break
    fi
  done

  if [ "$any_yes" = false ]; then
    echo ""
    echo "No changes made."
    return 0
  fi

  if _choice_yes proxy; then
    validate_proxy_credentials || return 1
  fi

  echo ""
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo "  STARTING INSTALLATION"
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo ""
  
  # Password
  if [ "${CHOICES[password]}" = "yes" ]; then
    change_password || return 1
  fi
  
  # System updates
  if [ "${CHOICES[apt_update]}" = "yes" ]; then
    echo ""
    echo "📦 Upgrading system packages..."
    update_apt || return 1
  fi
  if [ "${CHOICES[basic_tools]}" = "yes" ]; then
    echo ""
    echo "📦 Installing basic tools..."
    install_basic_tools || return 1
  fi
  
  # Security
  if [ "${CHOICES[firewall]}" = "yes" ]; then
    echo ""
    echo "🔒 Configuring UFW Firewall..."
    configure_firewall || return 1
  fi
  if [ "${CHOICES[ssh_security]}" = "yes" ]; then
    echo ""
    echo "🔒 Configuring SSH Security..."
    configure_ssh_security || return 1
  fi
  if [ "${CHOICES[fail2ban]}" = "yes" ]; then
    echo ""
    echo "🔒 Installing Fail2ban..."
    install_fail2ban || return 1
  fi
  
  # Development tools
  if [ "${CHOICES[fnm]}" = "yes" ]; then
    echo ""
    echo "🛠️ Installing FNM (Fast Node Manager)..."
    install_fnm || return 1
  fi
  if [ "${CHOICES[python]}" = "yes" ]; then
    echo ""
    echo "🛠️ Installing Python..."
    install_python || return 1
  fi
  if [ "${CHOICES[uv]}" = "yes" ]; then
    echo ""
    echo "🛠️ Installing UV..."
    install_uv || return 1
  fi
  
  # Cloud and containers
  if [ "${CHOICES[rclone]}" = "yes" ]; then
    echo ""
    echo "☁️ Installing Rclone..."
    install_rclone || return 1
  fi
  if [ "${CHOICES[coolify]}" = "yes" ]; then
    echo ""
    echo "☁️ Installing Coolify..."
    install_coolify || return 1
  fi
  if [ "${CHOICES[tailscale]}" = "yes" ]; then
    echo ""
    echo "☁️ Installing Tailscale..."
    install_tailscale || return 1
  fi
  
  # Proxy
  if [ "${CHOICES[proxy]}" = "yes" ]; then
    echo ""
    echo "🌐 Installing Squid Proxy..."
    install_proxy && change_proxy_port "31288" || return 1
  fi
  
  # Shell improvements
  if [ "${CHOICES[zsh]}" = "yes" ]; then
    echo ""
    echo "🐚 Installing Zsh..."
    install_zsh || return 1
  fi
  if [ "${CHOICES[zimfw]}" = "yes" ]; then
    echo ""
    echo "🐚 Installing Zim framework..."
    install_zimfw || return 1
  fi
  if [ "${CHOICES[bash-it]}" = "yes" ]; then
    echo ""
    echo "🐚 Installing Bash-it framework..."
    install_bash_it || return 1
  fi
  if [ "${CHOICES[zoxide]}" = "yes" ]; then
    echo ""
    echo "🐚 Installing Zoxide..."
    install_zoxide || return 1
  fi
  if [ "${CHOICES[eza]}" = "yes" ]; then
    echo ""
    echo "🐚 Installing Eza..."
    install_eza || return 1
  fi
  if [ "${CHOICES[fastfetch]}" = "yes" ]; then
    echo ""
    echo "🐚 Installing Fastfetch..."
    install_fastfetch || return 1
  fi
  
  # Additional tools
  if [ "${CHOICES[xrdp]}" = "yes" ]; then
    echo ""
    echo "📱 Installing XRDP..."
    install_xrdp && change_xrdp_port 33899 || return 1
  fi
  
  # Cleanup only after an upgrade or a package install
  local needs_cleanup=false
  for choice_key in apt_update basic_tools firewall fail2ban fnm python uv rclone coolify tailscale proxy zsh zimfw bash-it zoxide eza fastfetch xrdp; do
    if [ "${CHOICES[$choice_key]}" = "yes" ]; then
      needs_cleanup=true
      break
    fi
  done

  if [ "$needs_cleanup" = true ]; then
    echo ""
    echo "🧹 Step 8/8: Final Cleanup"
    cleanup || return 1
  fi
  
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

# =============================================================================
# COMPONENT REGISTRY - Maps flags to installer functions
# =============================================================================

declare -A COMPONENT_REGISTRY=(
  ["apt-update"]="update_apt"
  ["basic-tools"]="install_basic_tools"
  ["set-password"]="change_password"
  ["firewall"]="configure_firewall"
  ["ssh-security"]="configure_ssh_security"
  ["fail2ban"]="install_fail2ban"
  ["fnm"]="install_fnm"
  ["python"]="install_python"
  ["uv"]="install_uv"
  ["rclone"]="install_rclone"
  ["coolify"]="install_coolify"
  ["tailscale"]="install_tailscale"
  ["proxy"]="install_proxy"
  ["zsh"]="install_zsh"
  ["zimfw"]="install_zimfw"
  ["bash-it"]="install_bash_it"
  ["zoxide"]="install_zoxide"
  ["eza"]="install_eza"
  ["fastfetch"]="install_fastfetch"
  ["xrdp"]="install_xrdp"
  ["verify-xrdp"]="verify_xrdp_setup"
)


# =============================================================================
# UNIFIED INSTALLATION RUNNER
# =============================================================================

run_installations() {
  local install_performed=false
  local needs_cleanup=false
  local failed=false
  local -a installed_components=()
  
  # Run installations in order
  for component in "${COMPONENT_ORDER[@]}"; do
    
    if [ "${FLAGS[$component]:-false}" = "true" ]; then
      local func="${COMPONENT_REGISTRY[$component]}"
      
      if [ -n "$func" ]; then
        log_info "Running: $component"
        
        # Execute the installer function
        if "$func" && configure_installed_component "$component"; then
          installed_components+=("${COMPONENT_DESCRIPTIONS[$component]}")
          install_performed=true
          case "$component" in
            set-password|ssh-security|verify-xrdp) ;;
            *) needs_cleanup=true ;;
          esac
        else
          failed=true
          log_error "Setup step failed: $component (continuing...)"
        fi
      fi
    fi
  done

  if [[ "$failed" == true ]]; then
    log_error "VPS setup completed with failures."
    return 1
  fi
  
  # Clean package cache only after an upgrade or a package install
  if [ "$install_performed" = true ]; then
    if [ "$needs_cleanup" = true ]; then
      echo ""
      cleanup || { log_error "Final cleanup failed."; return 1; }
    fi
    echo ""
    echo "🎉 Installation completed successfully!"
    echo "📋 Summary of what was installed:"
    for component in "${installed_components[@]}"; do
      echo "  • $component"
    done
    echo ""
  else
    log_info "No installation performed."
    echo ""
    show_help
  fi
}

configure_installed_component() {
  case "$1" in
    xrdp)
      if [[ "${VALUES[xrdp-port]}" == "$DEFAULT_XRDP_PORT" ]]; then
        change_xrdp_port 33899
      else
        change_xrdp_port "${VALUES[xrdp-port]}"
      fi
      ;;
    proxy)
      if [[ "$PROXY_PORT" != "$DEFAULT_PROXY_PORT" ]]; then
        change_proxy_port "$PROXY_PORT"
      fi
      ;;
  esac
}

# --- Run Installs ---
run_installations


