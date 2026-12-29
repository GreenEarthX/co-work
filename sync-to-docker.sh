#!/usr/bin/env bash
# ── Sync GEX projects to local docker folder ────────────────────────────

set -euo pipefail

# Resolve the workspace root from this script's own location, so the script
# works both in the dev workspace and in a fresh clone of the repository.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

EXCLUDES=(
  --exclude='node_modules'
  --exclude='__pycache__'
  --exclude='*.pyc'
  --exclude='.git'
  --exclude='dist'
  --exclude='*.db'
  --exclude='*.db-wal'
  --exclude='*.db-shm'
  --exclude='.env'
  --exclude='micro_service'
  --exclude='venv'
  --exclude='.venv'
  --exclude='.pytest_cache'
  --exclude='.DS_Store'
  --exclude='~$*'
  --exclude='db_backups'
  --exclude='tests'
  # 2026-11-04: retired SQLite run-log files kept beside the engine after migration 082
  --exclude='*.migrated-*'
  # 2026-11-04 (JML): real client contact data stays out of git — and out of the images
  --exclude='fortaverde_client_accounts.json'
  # 2026-12-10 (JML): a client's confidential material stays out of the images
  --exclude='clients'
  # 2026-12-29: real data that git ignores; never stage it
  --exclude='fortaverde_knowledge_v2.json'
  --exclude='canvas_blobs'
  --exclude='package_docs'
)

echo "▶ Syncing gex-platform-enhanced..."
rsync -a --delete "${EXCLUDES[@]}" \
  "$ROOT/gex-platform-enhanced/" \
  "$ROOT/docker/gex-platform-enhanced/"

echo "▶ Syncing gex_pf_engine..."
rsync -a --delete "${EXCLUDES[@]}" \
  "$ROOT/gex_pf_engine/" \
  "$ROOT/docker/gex_pf_engine/"

# Shared data files that live outside either project but are needed at runtime
echo "▶ Syncing shared data files..."
rsync -a "$ROOT/gex_fuel_catalog.json" "$ROOT/docker/gex_fuel_catalog.json"

echo "✓ Done"
