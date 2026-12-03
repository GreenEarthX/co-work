#!/bin/zsh
# Re-record every scene from its own clean checkpoint: --reset, seed_demo.py --until S<n>, record_scenes.py --scene S<n>.
# Needs the stack up (backend :8000, TEA :8002, PF :8001) and the film bundle served on :4173 (launch.json frontend-film).
set -u
cd "$(dirname "$0")/../../../backend" || exit 1
set -a; . ./.env; set +a; export DATABASE_URL ALEMBIC_DATABASE_URL
scenes=("$@")
(( ${#scenes} )) || scenes=(S1 S2 S3 S4 S5 S6 S7)
for s in $scenes; do
  echo "=== $s $(date +%H:%M:%S)"
  ./venv/bin/python ../demo/india_h2_meoh/seed_demo.py --reset > /dev/null 2>&1
  ./venv/bin/python ../demo/india_h2_meoh/seed_demo.py --until $s 2>&1 | grep -E 'STOPPED|ready'
  ./venv/bin/python ../demo/india_h2_meoh/record/record_scenes.py --scene $s 2>&1 | grep -v SECRET_KEY | grep -E "^$s:|Error" | tail -3
done
echo "=== done $(date +%H:%M:%S)"
