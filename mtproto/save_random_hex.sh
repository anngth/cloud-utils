#!/bin/bash

# Keep the generated values out of shell traces and make the replacement private.
set +x
set -euo pipefail
umask 077

env_file=.env
if [ -L "$env_file" ] || { [ -e "$env_file" ] && [ ! -f "$env_file" ]; }; then
    printf 'Expected a regular file at %s\n' "$env_file" >&2
    exit 1
fi

fake_tls_domain="${MTPROTO_FAKE_TLS_DOMAIN:-cloudflare.com}"
fake_tls_domain_hex=$(printf '%s' "$fake_tls_domain" | od -An -tx1 | tr -d ' \n')
mtg_random_hex=$(od -An -tx1 -N16 /dev/urandom | tr -d ' \n')
telegram_random_hex=$(od -An -tx1 -N16 /dev/urandom | tr -d ' \n')
mtg_assignment="MTPROTO_MTG_SECRET=ee${mtg_random_hex}${fake_tls_domain_hex}"
telegram_assignment="MTPROTO_TELEGRAM_SECRET=${telegram_random_hex}"

# Build both assignments in the same directory before replacing the live file.
temp_file=$(mktemp "${env_file}.XXXXXX")
trap 'rm -f "$temp_file"' EXIT
trap 'exit 1' HUP INT TERM

{
    if [ -f "$env_file" ]; then
        # Preserve existing assignment order for settings that reference the keys.
        printf '%s\n' "$mtg_assignment" "$telegram_assignment" | LC_ALL=C awk '
            NR == 1 { mtg = $0; next }
            NR == 2 { telegram = $0; next }
            /^[[:blank:]]*(export[[:blank:]]+)?MTPROTO_MTG_SECRET[[:blank:]]*[=:]/ {
                if (!mtg_written++) print mtg
                next
            }
            /^[[:blank:]]*(export[[:blank:]]+)?MTPROTO_TELEGRAM_SECRET[[:blank:]]*[=:]/ {
                if (!telegram_written++) print telegram
                next
            }
            { print }
            END {
                if (!mtg_written) print mtg
                if (!telegram_written) print telegram
            }
        ' - "$env_file"
    else
        timestamp=$(date '+%Y-%m-%d %H:%M:%S')
        printf '# MTProto Proxy Configuration\n# Generated on: %s\n\n' "$timestamp"
        printf '%s\n' "$mtg_assignment" "$telegram_assignment"
    fi
} > "$temp_file"

mv -f "$temp_file" "$env_file"
printf 'MTProto secrets saved to %s\n' "$env_file"
