#!/usr/bin/env bash
set -euo pipefail
# Use Blood Browser 0.1.14 against your local running server, with no session.
origin="http://127.0.0.1:${RELAY_HTTP_PORT:-8080}"
page="$(blood-browser text "$origin/" --allow-origin "$origin" --timeout-ms 15000)"
for expected in 'Relay' 'Sign in' 'Email or admin' 'Workspace' 'Password'; do
    grep -Fq "$expected" <<<"$page"
done
printf 'Blood Browser rendered the Relay sign-in form.\n'
