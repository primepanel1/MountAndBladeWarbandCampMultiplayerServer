#!/bin/bash
# Makes the panel's first admin; the password is typed here and goes nowhere else.
set -uo pipefail
D=${WOR_D:-docker}
echo; echo "Choose the password of the panel's admin. The user name is: admin"
while :; do
  read -rsp "Password (10 characters or more; upper and lower case letters and a digit): " a || exit 1; echo
  if [ ${#a} -lt 10 ] || ! [[ $a =~ [A-Z] && $a =~ [a-z] && $a =~ [0-9] ]]; then echo "Too weak, not taken."; continue; fi
  read -rsp "Again: " b || exit 1; echo
  [ "$a" = "$b" ] || { echo "They differ."; continue; }
  if printf '%s\n' "$a" | $D exec -i wor-panel php artisan p:user:make --admin=1 --email=admin@example.invalid --username=admin --name-first=WoR --name-last=Admin >/dev/null 2>&1; then echo "The admin is made."; exit 0; fi
  echo "That did not work:"; $D logs --tail 5 wor-panel; exit 1
done
