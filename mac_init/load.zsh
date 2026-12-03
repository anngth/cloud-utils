# cloud-utils shell bootstrap: PATH + mac_init/*. (skip this file)
typeset -g CLOUD_UTILS_ROOT="${CLOUD_UTILS_ROOT:-${${(%):-%x}:A:h:h}}"
export CLOUD_UTILS_ROOT
export PATH="$CLOUD_UTILS_ROOT/mac_scripts:$PATH"

# Tab completion for bud, gt, skm, dbt, 2fa and ej. Works whether this file is
# sourced before compinit (fpath is enough) or after it (register directly).
fpath=("$CLOUD_UTILS_ROOT/mac_init/completions" $fpath)
if (( $+functions[compdef] )); then
  autoload -Uz _cloud_utils_items _bud _gt _skm _dbt _2fa _ej
  for _cu_cmd in bud gt skm dbt 2fa ej; do compdef "_${_cu_cmd}" "$_cu_cmd"; done
  unset _cu_cmd
fi

for f in "$CLOUD_UTILS_ROOT/mac_init/"*(.N); do
  [ "${f:t}" = load.zsh ] && continue
  source "$f"
done
