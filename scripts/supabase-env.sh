#!/usr/bin/env bash
# Print `export` lines for the LOCAL Supabase stack, for use with: eval "$(scripts/supabase-env.sh)"
# Values come from `supabase status` at run time; nothing is written to disk.
set -euo pipefail

status=$(supabase status -o env 2>/dev/null) || { echo "echo 'supabase is not running: run make supabase' >&2; false"; exit 0; }
get() { printf '%s\n' "$status" | sed -n "s/^$1=\"\{0,1\}\([^\"]*\)\"\{0,1\}$/\1/p"; }

api_url=$(get API_URL)
db_url=$(get DB_URL)
cat <<EOF
export SUPABASE_URL='${api_url}'
export SUPABASE_JWT_ISSUER='${api_url}/auth/v1'
export SUPABASE_SERVICE_ROLE_KEY='$(get SERVICE_ROLE_KEY)'
export NEXT_PUBLIC_SUPABASE_URL='${api_url}'
export NEXT_PUBLIC_SUPABASE_ANON_KEY='$(get ANON_KEY)'
export DATABASE_URL='${db_url/postgresql:\/\//postgresql+psycopg://}'
EOF
