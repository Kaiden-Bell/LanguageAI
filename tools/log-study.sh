#!/usr/bin/env bash
# Saves the study session you copied from ChatGPT. See docs/DAILY_CHECK.md.
#   log-study.sh           save what is on the clipboard (or piped in)
#   log-study.sh --setup   set the app's address and your API key
set -euo pipefail

dir="${XDG_CONFIG_HOME:-$HOME/.config}/spanishranked"
fail() { echo "$1" >&2; exit 1; }
for tool in curl jq; do command -v "$tool" >/dev/null || fail "Install $tool first."; done

if [ "${1:-}" = --setup ] || [ ! -s "$dir/url" ] || [ ! -s "$dir/auth" ]; then
  read -rp "Address you open the app at (https://...): " url </dev/tty
  read -rsp "API key (Settings > API keys): " key </dev/tty; echo
  [[ "$url" =~ ^(https://|http://(127\.0\.0\.1|localhost)(:[0-9]+)?(/|$)) ]] ||
    fail "Use the https:// address, so the key isn't sent in the clear."
  [ -n "$key" ] || fail "No key given."
  (umask 077; mkdir -p "$dir"; printf '%s\n' "${url%/}" >"$dir/url"; printf 'Authorization: Bearer %s\n' "$key" >"$dir/auth")
  chmod 600 "$dir/url" "$dir/auth"
  echo "Saved in $dir."
  [ "${1:-}" != --setup ] || exit 0
fi

copy=()
if [ ! -t 0 ]; then text=$(cat)
elif [ -n "${WAYLAND_DISPLAY:-}" ] && command -v wl-paste >/dev/null; then text=$(wl-paste --no-newline) copy=(wl-copy)
elif command -v xclip >/dev/null; then text=$(xclip -selection clipboard -o) copy=(xclip -selection clipboard)
else fail "Install wl-clipboard or xclip, or pipe the block in."
fi

json=$(printf '%s\n' "$text" | sed '/^[[:space:]]*```/d')
printf '%s' "$json" | jq -se 'def texts: type == "array" and length > 0 and all(.[]; type == "string");
  length == 1 and (.[0] | type == "object" and (.terms | texts) and (.sentences | texts)
    and (.meanings // {} | type == "object" and all(.[]; type == "string")))' >/dev/null 2>&1 ||
  fail "That isn't a study session. Copy the block ChatGPT wrote and try again."

printf '%s' "$json" | jq -r 'def show: tostring | gsub("[[:cntrl:]]"; " ");
  "\(.activity_type | show), \(.duration_minutes | show) min", (. as $s | .terms[]? | "  \(show)\(($s.meanings // {})[.] // "" | if . == "" then "" else " - " + show end)"), (.sentences[]? | "  \"\(show)\"")'
read -rp "Save this? [y/N] " answer </dev/tty
[[ "$answer" == [yY]* ]] || fail "Not saved."

body=$(mktemp); trap 'rm -f "$body"' EXIT
# The key is read from its file, so it never shows in the process list.
status=$(printf '%s' "$json" | curl -sS -m 30 -o "$body" -w '%{http_code}' -H @"$dir/auth" \
  -H 'Content-Type: application/json' --data-binary @- "$(cat "$dir/url")/api/v1/study-sessions") ||
  fail "No answer from the app. Is Tailscale on? Look in the Notebook before you try again: it may have been saved."
case "$status" in
  201)
    echo "Saved: +$(jq -r '.award.awarded_xp' "$body") XP."
    # So running it twice can't log the session twice.
    [ ${#copy[@]} -eq 0 ] || printf 'Saved to SpanishRanked' | "${copy[@]}" 2>/dev/null ||
      echo "The block is still on the clipboard. Don't run this again, or it is logged twice." ;;
  401) fail "The key was refused. Make a new one in Settings, then run this with --setup." ;;
  422) fail "Not saved: $(jq -r '[.detail[]? | (.loc[1:] | map(strings) | join(" ")) as $at | (if $at == "" then "" else $at + ": " end) + .msg] | join("; ")' "$body")" ;;
  *) fail "Not saved: the app answered $status." ;;
esac
