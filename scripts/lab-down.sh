#!/bin/bash
# Remove the LAB stack and its database volume. Only ever the project named "lab".
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
cd "$(dirname "$0")/.."

LAB=lab
LAB_ENV=.env.lab
[ -f "$LAB_ENV" ] || { echo "No $LAB_ENV: the lab was never started here."; exit 0; }

echo "This deletes the lab containers and the volume ${LAB}_pgdata. The live site is not touched."
read -r -p "Type lab to continue: " ANSWER
[ "$ANSWER" = "lab" ] || { echo "Cancelled."; exit 1; }

docker compose --env-file "$LAB_ENV" -p "$LAB" down -v
rm -f "$LAB_ENV"
echo "Lab removed."
