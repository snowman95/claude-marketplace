#!/usr/bin/env bash
# 브리핑 실행 가드 — 10분마다 불려도 안전하다.
#
# 왜 필요한가:
#   이 맥은 24시간 서버가 아니다. 08:03 에 자고 있거나 꺼져 있으면 그 기회를 놓친다.
#   그래서 창(window) 안에서 10분마다 시도하고, 이미 나왔으면 즉시 빠진다.
#   브리핑 1회가 30분 가까이 걸리므로 겹쳐 뜨는 것도 막아야 한다.
#
# 종료코드는 항상 0 이다 — launchd 가 재시도 폭주를 하지 않게.
set -uo pipefail

MODE="${1:-brief}"                     # brief | weekly
RUNTIME="$HOME/.local/share/daily-report"
LOG="$HOME/.local/log/daily-report"
mkdir -p "$LOG"

say() { echo "[$(date '+%H:%M:%S')] $*"; }

# python3 를 PATH 에 맡기지 않는다. launchd 기본 PATH 는 /usr/bin/python3(3.9)를 준다.
# 3.9 에는 tomllib 이 없어 설정 파싱이 실패하고, 2026-09-12·13 주간 회고가 그렇게 조용히 죽었다.
PYBIN=""
for c in /Library/Frameworks/Python.framework/Versions/3.13/bin/python3 \
         /opt/homebrew/bin/python3 /usr/local/bin/python3 "$(command -v python3 || true)"; do
  [ -x "$c" ] || continue
  "$c" -c 'import tomllib' 2>/dev/null && { PYBIN="$c"; break; }
done

# 사람이 손대야 하는 실패는 조용히 넘기지 않는다 — Slack DM 으로 알린다.
# 10분마다 불리므로 같은 사유(key)는 하루 한 번만 보낸다.
# [notify] channel 을 꺼도(2026-12-01~) 이 경고는 간다. 브리핑 본문 발송과 별개다.
alert() {  # alert <key> <message>
  say "$2"
  local mark="$LOG/alert-$1-$(date +%Y-%m-%d)"
  [ -e "$mark" ] && return 0
  local env_file="$HOME/.config/atlassian/daily-track.env"
  if [ -f "$env_file" ] && [ -n "${PYBIN:-}" ]; then
    ( set -a; . "$env_file"; set +a
      "$PYBIN" - "$2" <<'PYX' 2>/dev/null
import json, os, sys, urllib.request
tok = os.environ.get("SLACK_BOT_TOKEN"); tgt = os.environ.get("SLACK_TARGET")
if not (tok and tgt):
    sys.exit(1)
body = json.dumps({"channel": tgt, "text": f"🔴 daily-report — {sys.argv[1]}"}).encode()
r = urllib.request.Request("https://slack.com/api/chat.postMessage", data=body,
    headers={"Authorization": f"Bearer {tok}", "Content-type": "application/json; charset=utf-8"})
sys.exit(0 if json.load(urllib.request.urlopen(r, timeout=15)).get("ok") else 1)
PYX
    ) && touch "$mark" && say "Slack 경고 보냄 ($1)"
  fi
  find "$LOG" -name 'alert-*' -mtime +7 -delete 2>/dev/null
  return 0
}
fatal() { alert guard "가드 중단 — $1"; exit 0; }
[ -z "$PYBIN" ] && { say "tomllib 있는 python3 없음 — 중단"; exit 0; }

cfg() {  # cfg <table> <key> <default>
  "$PYBIN" - "$1" "$2" "$3" <<'PY'
import sys, tomllib, pathlib, os
p = pathlib.Path(os.environ.get("DAILY_REPORT_CONFIG", "~/.config/atlassian/daily-report.toml")).expanduser()
try: raw = tomllib.loads(p.read_text())
except Exception: raw = {}
print(str((raw.get(sys.argv[1]) or {}).get(sys.argv[2], sys.argv[3])))
PY
}

VAULT="$(cfg '' vault '' 2>/dev/null)"
[ -z "$VAULT" ] && VAULT="$("$PYBIN" -c "
import tomllib,pathlib
p=pathlib.Path('~/.config/atlassian/daily-report.toml').expanduser()
print(tomllib.loads(p.read_text()).get('vault',''))" 2>/dev/null)"
VAULT="${VAULT/#\~/$HOME}"
[ -z "$VAULT" ] && fatal "vault 설정을 읽지 못함 (config 파싱 실패)"

FROM="$(cfg brief retry_from 08:03)"
UNTIL="$(cfg brief retry_until 12:00)"
LOCK_MIN="$(cfg brief lock_minutes 45)"

TODAY="$(date +%Y-%m-%d)"
NOW="$(date +%H:%M)"
DOW="$(date +%u)"                      # 1=월 … 7=일

if [ "$MODE" = "weekly" ]; then
  WEEK="$(date +%G-W%V)"
  TARGET="$VAULT/weekly/$WEEK.md"
  [ "$DOW" -lt 6 ] && { say "평일 — weekly 건너뜀"; exit 0; }
  SKILL="/weekly-review"
else
  TARGET="$VAULT/daily/$TODAY.md"
  [ "$DOW" -ge 6 ] && { say "주말 — brief 건너뜀"; exit 0; }
  SKILL="/daily-brief"
fi

# 1. 이미 있으면 끝
[ -s "$TARGET" ] && { say "이미 있음: $(basename "$TARGET") — 종료"; exit 0; }

# 2. 창 밖이면 끝
[[ "$NOW" < "$FROM" || "$NOW" > "$UNTIL" ]] && { say "창 밖 ($NOW, 창 $FROM~$UNTIL) — 종료"; exit 0; }

# 3. 네트워크 확인 — 막 깨어나 네트워크가 없으면 claude 가 ENOTFOUND 로 4~45분 버티다 죽는다.
#    5초 안에 응답이 없으면 이번 회차는 넘기고 10분 뒤 회차에 맡긴다. HTTP 상태는 보지 않는다(닿기만 하면 된다).
if ! NETERR="$(curl -sS -o /dev/null --max-time 5 https://api.anthropic.com 2>&1)"; then
  say "네트워크 없음 — 다음 회차로 (${NETERR:0:120})"
  exit 0
fi

# 4. 겹침 방지
LOCKFILE="$LOG/$MODE.lock"
if [ -f "$LOCKFILE" ]; then
  PID="$(head -1 "$LOCKFILE" 2>/dev/null)"
  AGE=$(( ($(date +%s) - $(stat -f %m "$LOCKFILE" 2>/dev/null || echo 0)) / 60 ))
  if [ "$AGE" -lt "$LOCK_MIN" ] && kill -0 "$PID" 2>/dev/null; then
    say "실행 중 (pid $PID, ${AGE}분) — 종료"; exit 0
  fi
  say "낡은 락 제거 (${AGE}분)"; rm -f "$LOCKFILE"
fi
echo $$ > "$LOCKFILE"
trap 'rm -f "$LOCKFILE"' EXIT

# 5. 실행 — caffeinate 로 도중 절전을 막는다 (09-11 에 08:33 절전으로 끊겼다)
CLAUDE="$(command -v claude || echo "$HOME/.local/bin/claude")"
[ -x "$CLAUDE" ] || { say "claude 없음: $CLAUDE"; exit 0; }

ALLOW="Read,Glob,Grep,Write,Edit"
for ROOT in "$RUNTIME" "~/.local/share/daily-report"; do
  ALLOW="$ALLOW,Bash(python3 $ROOT/poll.py*),Bash(python3 $ROOT/send_brief.py*),Bash(bash $ROOT/collect.sh*)"
done
ALLOW="$ALLOW,Bash(curl -sS*),Bash(gh pr list*),Bash(gh pr view*),Bash(gh api*)"
ALLOW="$ALLOW,mcp__atlassian__getJiraIssue,mcp__atlassian__searchJiraIssuesUsingJql"
ALLOW="$ALLOW,mcp__atlassian__getConfluencePage,mcp__atlassian__getAccessibleAtlassianResources"
ALLOW="$ALLOW,mcp__atlassian__getJiraIssueRemoteIssueLinks,mcp__atlassian__search"
DENY="Bash(git push*),Bash(git reset*),Bash(git commit*),Bash(git rebase*)"
DENY="$DENY,Bash(gh pr merge*),Bash(gh pr create*),Bash(gh pr close*),Bash(gh release*)"
DENY="$DENY,Bash(rm*),Bash(sudo*),Bash(npm*),Bash(npx*)"
DENY="$DENY,Bash(curl -X*),Bash(curl --request*),Bash(curl -d*),Bash(curl --data*)"

# 경로를 찾아다니지 않게 미리 준다. 12-10 에 `find ~/Library/Logs` 27분, iCloud Glob 타임아웃으로
# 브리핑이 2시간 22분 걸렸다.
HINT="경로는 아래 값을 그대로 쓴다. find·Glob·Grep 으로 ~/Library 나 iCloud(Mobile Documents) 아래를 탐색하지 마라.
- vault: $VAULT
- 오늘 만들 파일: $TARGET
- 스크립트: $RUNTIME
- 가드 로그: $LOG/$MODE.log
- 설정: $HOME/.config/atlassian/daily-report.toml"

# 무인 실행용 장기 토큰(claude setup-token). 로그인 세션은 만료일이 고정이라 11-19 하루를 통째로 잃었다.
# 파일이 있으면 claude 실행 동안만 환경변수로 넘긴다(인자로 넘기면 ps 에 보인다). 600 이 아니면 쓰지 않는다.
TOKEN_FILE="$HOME/.config/atlassian/claude-oauth-token"
AUTH="로그인 세션"
if [ -s "$TOKEN_FILE" ]; then
  if [ "$(stat -f %Lp "$TOKEN_FILE")" = "600" ]; then
    export CLAUDE_CODE_OAUTH_TOKEN="$(tr -d '[:space:]' < "$TOKEN_FILE")"
    AUTH="setup-token"
  else
    alert token-perm "토큰 파일 권한이 600 이 아니라 무시함 — chmod 600 $TOKEN_FILE"
  fi
fi

# 벽시계 상한 — launchd 는 같은 잡이 살아 있으면 다음 주기를 띄우지 않는다.
#   10-09 7시간 · 10-22 3시간 · 10-23 1시간 53분 동안 재시도 0회였다. 세션 안 poll 이 멈춘 것이고,
#   같은 poll 을 다시 돌리면 2분에 끝났다.
#   넘기면 프로세스 트리째 죽이고 빠진다 → 다음 10분 주기가 1번(이미 있음)·2번(창) 검사부터 다시 돈다.
MAX_DEFAULT=40; [ "$MODE" = "weekly" ] && MAX_DEFAULT=120
MAX_MIN="$(cfg "$MODE" max_minutes "$MAX_DEFAULT")"

kill_tree() {  # kill_tree <pid> <signal> — caffeinate 를 죽여도 그 아래 claude 는 남으므로 자식부터
  local c
  for c in $(pgrep -P "$1" 2>/dev/null); do kill_tree "$c" "$2"; done
  kill "-$2" "$1" 2>/dev/null
}

# -s: AC 전원일 때 시스템 절전도 막는다. -i 만으로는 12-10 실행 중 60분 잠들었다. 덮개 닫힘은 못 막는다.
say "시작: $SKILL (인증: $AUTH · 상한 ${MAX_MIN}분)"
RUNOUT="$LOG/$MODE.last-run"
(
  caffeinate -is "$CLAUDE" -p "$SKILL" --append-system-prompt "$HINT" \
    --allowedTools "$ALLOW" --disallowedTools "$DENY" 2>&1 | tee "$RUNOUT"
  exit "${PIPESTATUS[0]}"
) &
CPID=$!
unset CLAUDE_CODE_OAUTH_TOKEN
DEADLINE=$(( $(date +%s) + MAX_MIN * 60 ))
TIMED_OUT=0
while kill -0 "$CPID" 2>/dev/null; do
  if [ "$(date +%s)" -ge "$DEADLINE" ]; then
    say "${MAX_MIN}분 초과 — 강제 종료 (다음 주기에 재시도)"
    TIMED_OUT=1
    kill_tree "$CPID" TERM
    sleep 10
    kill -0 "$CPID" 2>/dev/null && kill_tree "$CPID" KILL
    break
  fi
  sleep "${GUARD_POLL_SEC:-30}"
done
wait "$CPID"; RC=$?
say "종료 rc=$RC · 파일 $([ -s "$TARGET" ] && echo 생성됨 || echo 없음)"

# 실패 분류 — 어떤 실패가 재시도를 부르는지 로그에 남긴다. 인증 실패는 재시도로 안 풀리니 알린다.
if [ ! -s "$TARGET" ]; then
  if [ "$TIMED_OUT" = 1 ]; then
    say "실패 분류: timeout"
  elif grep -qiE 'failed to authenticate|oauth session expired|not logged in|invalid api key|please run /login' "$RUNOUT"; then
    say "실패 분류: auth"
    alert auth "Claude 인증 실패($AUTH)로 $SKILL 실행 불가. \`claude setup-token\` 으로 새 토큰을 $TOKEN_FILE 에 넣거나 \`claude auth login\`"
  elif grep -qiE 'ENOTFOUND|could not connect|can.t reach' "$RUNOUT"; then
    say "실패 분류: network"
  elif grep -qiE 'went to sleep' "$RUNOUT"; then
    say "실패 분류: sleep"
  else
    say "실패 분류: other"
  fi
fi
exit 0
