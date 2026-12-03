#!/bin/zsh
# v4 brief §5: re-record every scene from its own clean checkpoint (--reset, seed_demo.py --until <checkpoint>,
# record_scenes.py --scene <name>). Needs the stack up (backend :8000, TEA :8002, PF :8001) and the film bundle on
# :4173 (launch.json frontend-film). Scene names and checkpoints: SCENES_V4 in record_scenes.py.
set -u
cd "$(dirname "$0")/../../../backend" || exit 1
set -a; . ./.env; set +a; export DATABASE_URL ALEMBIC_DATABASE_URL
pairs=(${=$(./venv/bin/python ../demo/india_h2_meoh/record/record_scenes.py --scene checkpoint 2>/dev/null | tail -1)})
for pair in $pairs; do
  s=${pair%%:*}; c=${pair##*:}
  if (( $# )) && [[ ! " $* " == *" $s "* ]]; then continue; fi
  echo "=== $s (checkpoint $c) $(date +%H:%M:%S)"
  ./venv/bin/python ../demo/india_h2_meoh/seed_demo.py --reset > /dev/null 2>&1
  seeded=$(./venv/bin/python ../demo/india_h2_meoh/seed_demo.py --until $c 2>&1)
  if ! print -r -- "$seeded" | grep -q "checkpoint $c: ready"; then   # never record on a half-seeded world
    print -r -- "$seeded" | tail -6; echo "$s: NOT RECORDED (seed did not reach $c)"; continue
  fi
  echo "checkpoint $c: ready"
  ./venv/bin/python ../demo/india_h2_meoh/record/record_scenes.py --scene $s 2>&1 | grep -v SECRET_KEY | grep -E "^$s:|Error|error" | tail -4
done
echo "=== done $(date +%H:%M:%S)"
