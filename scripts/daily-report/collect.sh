#!/usr/bin/env bash
# 브리핑용 git 정보 수집 — 읽기 전용.
#
# 왜 래퍼인가:
#   launchd 브리핑에 `Bash(git -C:*)` 를 열면 push·reset 까지 열린다.
#   이 스크립트 하나만 허용하면 읽기만 가능하다.
#
# 사용: collect.sh commits [since]   커밋 목록
#       collect.sh status            브랜치·미커밋 현황
set -uo pipefail
CONFIG="${DAILY_REPORT_CONFIG:-$HOME/.config/atlassian/daily-report.toml}"
MODE="${1:-commits}"
SINCE="${2:-1 day ago}"

repos() {
  python3 - "$CONFIG" <<'PY'
import sys, tomllib, pathlib
try:
    raw = tomllib.loads(pathlib.Path(sys.argv[1]).read_text())
except Exception:
    sys.exit(0)
for r in raw.get("repos") or []:
    p = pathlib.Path(r).expanduser()
    if (p / ".git").exists():
        print(p)
PY
}

email() {
  python3 - <<'PY'
import os, pathlib
for f in ("~/.config/atlassian/daily-track.env", "~/.config/atlassian/config"):
    p = pathlib.Path(f).expanduser()
    if not p.is_file(): continue
    for line in p.read_text().splitlines():
        line = line.strip()
        if line.startswith("ATLASSIAN_EMAIL="):
            print(line.split("=", 1)[1].strip()); raise SystemExit
PY
}

ME="$(email)"
while IFS= read -r r; do
  [ -z "$r" ] && continue
  name="$(basename "$r")"
  case "$MODE" in
    commits)
      echo "### $name ($(git -C "$r" branch --show-current 2>/dev/null))"
      git -C "$r" log --author="$ME" --since="$SINCE" --all \
        --format='%ad %h %s' --date=format:'%m-%d %H:%M' 2>/dev/null \
        | grep -vE "^[0-9-]+ [0-9:]+ [0-9a-f]+ (index on|On [a-zA-Z])" || echo "(없음)"
      ;;
    status)
      echo "### $name"
      echo "branch: $(git -C "$r" branch --show-current 2>/dev/null)"
      git -C "$r" status --porcelain 2>/dev/null | head -20
      ;;
    *) echo "unknown mode: $MODE" >&2; exit 2 ;;
  esac
  echo
done < <(repos)
