# daily-report 모듈 계약

스펙: `~/Library/Mobile Documents/com~apple~CloudDocs/Documents/projects/personal/tasks/daily-report/daily-report_design.md`

공통 규칙
- **stdlib만.** 외부 의존성 금지 (urllib, json, tomllib, dataclasses, pathlib). 테스트만 pytest.
- Python 3.13. `from __future__ import annotations` 불필요.
- 토큰·비밀값을 **절대 print/log 하지 않는다.**
- 테스트는 fixture 기반. 실제 API를 호출하지 않는다.
- KST = `timezone(timedelta(hours=9))`.
- 참고 컨벤션: `~/.claude/skills/docs-pull-all/scripts/pull.py` (Basic auth, urllib, --dry-run)

## config.py

```python
@dataclass(frozen=True)
class Config:
    vault: Path              # projects/ 루트
    site: str                # "your-site.atlassian.net" (스킴 없음)
    email: str
    parked_statuses: list[str]
    qa_projects: list[str]
    qa_lookback_days: int
    repos: list[Path]
    @property
    def daily_dir(self) -> Path: ...      # vault / "daily"

def load_config(path: Path | None = None) -> Config
    # 기본 경로: <이 파일 옆>/config.toml. tomllib 사용. ~ 확장.

def load_token(email: str) -> str
    # 순서: $ATLASSIAN_API_TOKEN -> ~/.config/atlassian/daily-track.env -> ~/.config/atlassian/config
    # env 파일은 KEY=value 한 줄씩. 없으면 RuntimeError.

def load_figma_token() -> str | None
    # ~/.claude.json 의 mcpServers["figma-console"].env.FIGMA_ACCESS_TOKEN. 없으면 None.
```

## atlassian.py

```python
class JiraClient:
    def __init__(self, site: str, email: str, token: str)
    def search(self, jql: str, fields: list[str], max_results: int = 100) -> list[dict]
        # GET https://{site}/rest/api/3/search/jql
        # 파라미터: jql, maxResults, fields(콤마조인)
        # 반환: 응답의 issues 리스트 그대로

class ConfluenceClient:
    def __init__(self, site: str, email: str, token: str)
    def page_versions(self, ids: list[str]) -> dict[str, int]
        # GET https://{site}/wiki/api/v2/pages?id=...&limit=250  (배치 250)
        # 반환: {page_id: version.number}. 없는 id는 결과에서 빠짐.
```

두 클라이언트 모두 HTTP 에러 시 `ApiError(status:int, path:str, body:str)` 를 raise.
`ApiError`는 atlassian.py에 정의하고 figma.py도 재사용한다.

## figma.py

```python
class FigmaClient:
    def __init__(self, token: str)
    def last_modified(self, file_key: str) -> str | None
        # GET https://api.figma.com/v1/files/{key}?depth=1
        # 헤더: X-Figma-Token
        # 반환: lastModified (ISO8601). 403/404 는 None (권한 없는 파일은 흔함).
        # 그 외 에러는 ApiError raise.
```

## state.py

```python
SCHEMA = 1

@dataclass
class Event:
    ticket: str
    kind: str        # "status" | "confluence" | "figma" | "qa_candidate" | "new"
    text: str        # 히스토리 한 줄 본문 (타임스탬프·불릿 제외)
    attention: bool  # True면 ⚠️ 접두

def load(path: Path) -> dict
    # 없으면 {"schema":1,"polled_at":None,"consecutive_errors":0,"last_error":None,
    #          "tickets":{},"qa_candidates":{}}
    # JSON 파싱 실패 시 <path>.bak 시도, 그것도 실패하면 빈 상태 반환 (예외 안 냄)

def save(path: Path, data: dict) -> None
    # 원자적: 같은 디렉토리에 temp 쓰고 os.replace. 쓰기 전 기존 파일을 <path>.bak 으로 복사.

def diff_ticket(old: dict | None, new: dict) -> list[Event]
    # old is None            -> [Event(kind="new", text=f'**추적 시작** {status}', attention=False)]
    # status 변경            -> Event("status", f'**status** {old} → {new}', False)
    # links.confluence[id] 증가 -> Event("confluence", f'**Confluence** `{id}` v{old} → v{new}', True)
    # links.figma[key] 변경   -> Event("figma", f'**Figma** `{key}` {old[:10]} → {new[:10]}', True)
    # 변경 없으면 []
    # new 에만 있는 링크(최초 등록)는 이벤트를 만들지 않는다.
```

`new` 딕셔너리 형태 (`_state.json["tickets"][KEY]`):
```json
{"status":"진행 중","status_category":"진행 중","updated":"2026-09-02T18:22:00+09:00",
 "summary":"...","blocked":false,"md":["myproject/tasks/shop3.3.0/CWEB-1547.md"],
 "links":{"confluence":{"5919834330":13},"figma":{"AbC123":"2026-08-20T04:11:00Z"}}}
```

## vault.py

```python
HISTORY_HEADER = "## 변경 히스토리"
BLOCKED_HEADER = "## 문의·Blocked"

def scan(vault: Path) -> dict[str, list[Path]]
    # vault.glob("*/tasks/**/*.md") 순회.
    # 키 판정: frontmatter의 jira_key: 우선, 없으면 파일 stem 앞부분 정규식 ^([A-Z][A-Z0-9]+-\d+)
    # 읽기 실패(iCloud 미동기화 등)는 조용히 skip.
    # 반환값 경로는 vault 기준 상대경로가 아니라 절대 Path.

def primary_mds(key: str, paths: list[Path]) -> list[Path]
    # stem 이 key 와 정확히 일치하는 것만. (CWEB-1548.md O, WPQ-17415-share.md X)

def read_frontmatter(md: Path) -> dict
    # --- ... --- 블록을 파싱. 중첩 없는 단순 YAML 부분집합 + links: 블록 지원.
    # 외부 yaml 라이브러리 금지. 필요한 키만 확실히 파싱: jira_key, jira_status, blocked, fix_version, url, links

def read_links(md: Path) -> dict
    # {"confluence":[{"id":str,"url":str,"title":str,"version":int,"local":str}],
    #  "figma":[{"file_key":str,"node_id":str,"name":str,"last_modified":str}]}
    # links: 블록이 없으면 {"confluence":[], "figma":[]}

def append_history(md: Path, lines: list[str], dry_run: bool = False) -> bool
    # lines 는 이미 완성된 한 줄들 (예: "- `09-04 14:07` **status** 개발 준비 → 진행 중")
    # HISTORY_HEADER 섹션이 있으면 그 섹션 끝에 append.
    # 없으면 BLOCKED_HEADER 바로 앞에 섹션을 새로 만들어 삽입.
    # BLOCKED_HEADER 도 없으면 파일 끝에 섹션 추가.
    # dry_run 이면 파일을 쓰지 않고 True 만 반환.
    # 섹션 신규 생성 시 헤더 아래 안내 blockquote 2줄 포함:
    #   > `poll.py`가 자동 append. 항목을 삭제하지 않는다.
    #   > `⚠️`는 판단이 필요하다는 뜻이며, 처리하면 줄 끝에 결과를 덧붙인다.
```

---

## poll.py (통합 — 다른 모듈이 전부 끝난 뒤 구현)

```
python3 poll.py [--dry-run] [--config PATH] [--date YYYY-MM-DD]
```

`--dry-run`: 파일을 일절 쓰지 않고 무엇을 쓸지 stdout에 출력.
`--date`: daily 파일명 기준일 (테스트용, 기본 오늘).

### 다른 모듈 담당자가 남긴 통합 계약

- `state.diff_ticket()` 이 만든 `Event.ticket` 은 **비어 있을 수 있다.** poll.py 가 순회하면서 티켓 키로 채운다.
- `kind="qa_candidate"` 이벤트는 `diff_ticket` 이 만들지 않는다. **poll.py 가 직접 생성한다.**
- `state.load()` 는 예외를 던지지 않는다. 손상 시 빈 상태가 오지만, 그때도 poll.py 가 md 선언값으로 베이스라인을 복구하므로 전 티켓이 `kind="new"` 가 되지는 않는다.
- **md 가 durable 베이스라인이고 `_state.json` 은 캐시다.** `diff_ticket` 에 넘길 `old` 는 poll.py 가 고른다 — state 엔트리가 있으면 그것, 없으면 md 의 `jira_status`·`links[].version`·`links[].last_modified`, 그것도 없을 때만 `None`(→ `kind="new"`).

### 흐름

1. **주말에도 끝까지 돈다.** 주말(`weekday() >= 5`)이면 `주말 — 이벤트 알림 억제` 를 한 줄 남기고,
   티켓 이벤트로 인한 **Slack 스레드 답글만 억제**한다. 감시·자기감시·state 갱신은 그대로 수행하고
   🔴 등급 알림(자기감시·연속 실패)은 주말에도 보낸다. (예전엔 즉시 exit 0 이라 주간 회고 미발행이
   프로덕션에서 한 번도 발송되지 않았다.) `--force` 는 하위 호환용 no-op 이다.
2. config·토큰 로드. `_state.json` 로드.
3. JQL 2회 — 활성 / parked.
   ```
   활성   assignee = currentUser() AND statusCategory != Done AND status NOT IN (<parked>) ORDER BY updated DESC
   parked assignee = currentUser() AND status IN (<parked>)
   ```
   fields: `summary,status,updated,fixVersions,issuetype,parent`
4. `vault.scan()` → key → md 배열. 활성 티켓마다 `vault.primary_mds()` 로 append 대상 결정.
5. 활성 티켓마다 `new` dict 조립:
   - Jira 응답에서 status / status_category / updated / summary
   - `vault.read_frontmatter()` 에서 `blocked`
   - `vault.read_links()` → Confluence id 목록·Figma key 목록을 모아 **배치로** 조회
     (`ConfluenceClient.page_versions(전체 id)` 1회, Figma는 key마다 1회)
   - `links` = `{"confluence": {id: version}, "figma": {key: last_modified}}`
6. 베이스라인 결정 → `state.diff_ticket(baseline, new)` → 이벤트. `Event.ticket` 을 키로 채운다.
   `baseline` = state 엔트리 > md 선언값(`jira_status`/`links`) > `None`.
   md 의 `version` 이 없거나 0 이면 그 링크는 베이스라인에서 뺀다 (최초 등록으로 본다).
7. QA 후보: `project IN (<qa_projects>) AND created >= -<N>d` 조회 →
   summary + description 에서 `\b(CWEB|WPQ|WV2Q|WWSP)-\d+\b` 를 찾아 활성 키와 교차.
   `_state.json["qa_candidates"]` 에 이미 있으면 **건너뛴다** (state 무관하게 재제안 금지).
   새 후보만 `state="proposed"` 로 등록하고 `kind="qa_candidate"` 이벤트 생성.
8. 이벤트를 히스토리 줄로 렌더:
   ```
   - `MM-DD HH:MM` {⚠️ 접두 if attention}{event.text}
   ```
   `vault.append_history()` 로 primary md 전부에 append.
9. 이벤트를 `_pending.jsonl` 에 append (JSON 한 줄씩, `ticket`/`kind`/`text`/`attention`/`at` 포함).
10. `state.save()`.
11. 오늘자 daily 파일이 **있으면** `## 변경 로그` 섹션에 같은 줄을 append. 없으면 건너뛴다 (브리핑이 만든다).

### 에러

- 어떤 API 실패든 **exit 0**. `_state.json` 의 `last_error` 에 메시지, `consecutive_errors` 증가.
- 성공하면 `consecutive_errors = 0`, `last_error = None`.
- `consecutive_errors >= 3` 이면 `osascript -e 'display notification ...'` 호출.
- Figma `403 Invalid token` 은 흔하다 (PAT 만료). Figma만 건너뛰고 나머지는 정상 진행한다. **전체를 실패시키지 마라.**
- 부분 실패해도 성공한 부분의 diff·저장은 수행한다.

### 출력

stdout에 사람이 읽을 요약. 토큰·비밀값을 절대 찍지 마라.
```
[2026-09-04 14:07] 활성 5 · parked 37 · 이벤트 3
  CWEB-1547  status 개발 준비 → 진행 중
  CWEB-1547  ⚠️ Confluence `5919834330` v43 → v44
  WV2Q-53784 추적 시작 접수
  md 없음: CWEB-1549, CWEB-1550, WV2Q-53784
```


---

## 재클론으로 소실됐던 모듈 (2026-09-09 복구)

플러그인 자동갱신이 마켓플레이스를 재클론하면서 미푸시 작업이 날아갔다.
**실행본은 이제 `~/.local/share/daily-report/` 에 있고, 이 리포가 정본이다.**
`sync.sh` 로 정본 → 실행본 동기화. `config.toml` 은 `~/.config/atlassian/daily-report.toml`.

> **`sync.sh` 는 `rsync -a --delete` 다.** 실행본에만 있는 작업을 지운다.
> 실행본에서 먼저 고쳤다면 **역방향 복사를 끝낸 뒤에** 돌려라. 한 번 이 순서를
> 어겨서 W9·W10 작업 전체가 날아갔다(867 → 722).

### releases.py
`{vault}/daily/releases.md` 마크다운 표 파서. **읽기 전용 — 사람이 관리하는 파일이다.**
`Release(project, version, qa_start, prod_deploy, note, released)`.
`released` 는 `note` 에서 파생되며 생성 인자로 넘길 수 없다.

### watch.py
W1~W10 감시. `Alert(rule, subject, level, text, days, tickets)`.
`subject` 가 dedup 키 — 티켓 규칙은 티켓 키, 릴리즈 규칙은 `"shop3.2.0"`, PR 규칙은 `"owner/repo#123"`.
해소 마커는 **`✅`**. `→` 를 쓰면 이벤트 본문(`v26 → v44`)과 충돌해 W4 가 영원히 0건이 된다.
`evaluate(tickets, releases, today, cfg, mds, prs=())` — `prs` 는 기본값이 있다(PR 없이도 돈다).

W9(PR 적체)는 하위 규칙 4개이고 **한 PR 에 한 줄만** 낸다 (🔴 > 🟡, 같은 등급이면 b > c > a > d):
`W9b` 충돌(🔴) · `W9c` 변경요청 방치(🟡) · `W9a` 정체(🟡) · `W9d` 티켓 키 없음(🟡).
`pr_abandon_days`(기본 100)를 넘긴 PR 은 **등급 강하가 아니라 완전 제외** — 충돌이어도 나오지 않는다.

W10(QA 시작 임박, 🔴)은 W3(QA 시작 경과)와 **상호배타**다. 경계는 `qa_start < today` —
QA 가 오늘 시작하면 W10 이고, 어제 시작했으면 W3 다. W1 이 뜬 릴리즈에서는 만들지 않는다.

규칙 정렬은 `_natural(rule)` 자연순이다. 문자열 정렬이면 `W10` 이 `W2` 앞에 온다.

### github.py
`gh` CLI 로 내 열린 PR 을 읽는다. **새 토큰을 만들지 않는다.**
`PullRequest(repo, number, title, branch, created, draft, mergeable, review, last_commit, review_at)`.
`repo_slug(path)` 는 로컬 리포의 `origin` 에서 `"owner/name"` 을 뽑는다 — 슬러그용 설정 키는 없다.
**어떤 실패도 빈 리스트 + stderr 한 줄이다.** PR 조회가 죽어도 W1~W8 은 계산돼야 한다.
`poll._pull_requests()` 가 이 호출을 **별도 try** 로 감싼다 — `_watch` 의 try 안에 넣으면
예외 하나로 감시 계층 전체가 조용해진다.

`--json` 에 **`commits`·`reviews` 를 넣지 마라.** `--limit 100` 과 곱해지면 GraphQL 노드
한도(50만)를 넘어 **목록 전체가 실패한다**(실측). 두 필드는 `reviewDecision` 이
`CHANGES_REQUESTED` 인 PR 에만 `gh pr view` 로 따로 묻는다.

### reviews.py
리뷰 TODO — QA 를 앞둔 버전의 `release/{버전}` 으로 열린 **타인 PR 중 내 리뷰가 없는 것**.
**감시 규칙이 아니다** — 놓친 것이 아니라 할 일이므로 등급·접힘·seen 이 없고, 매 폴링마다
전체를 다시 계산해 `_state.json["review_todo"]` 를 **통째로 교체**한다. 브리핑은 그 키만 읽는다.

```python
@dataclass(frozen=True)
class ReviewPR:
    repo: str; number: int; title: str; author: str; base: str; branch: str
    created: date; review: str; requested: bool; url: str; project: str = ""; version: str = ""
    subject -> "owner/name#123";  approved -> review == "APPROVED"

def review_targets(releases, today, cfg) -> list[tuple[str, str, str]]
    # (project, version, "release/{version}"). 조건: qa_start 있음 · qa_start - lead_days <= today
    # · not released · (prod_deploy 없음 or today <= prod_deploy). lead_days = cfg.review["lead_days"] (기본 7).
def list_review_todo(slugs, targets, today, include_approved=True) -> list[ReviewPR]
    # slug × target 마다 gh pr list --base {base} --state open --limit 100
    #   --search "-author:@me -reviewed-by:@me draft:false" --json number,title,author,...,reviewRequests,url
    # 어떤 실패도 빈 리스트 + stderr 한 줄. 정렬: 승인 0 먼저 → created 오름차순 → repo/number.
def include_approved(cfg) -> bool         # cfg.review["include_approved"] (기본 True)
def to_state(prs, today) -> dict          # 아래 스키마
def summary_lines(prs, today) -> list[str]  # poll stdout. 0건이면 [].
```

`-reviewed-by:@me` 는 내가 **코멘트만 남긴 PR 도 뺀다.** 받아들인 트레이드오프다.
`--json` 에 `commits`·`reviews` 를 넣지 마라 (github.py 의 GraphQL 한도와 같은 이유).

`_state.json["review_todo"]`:
```json
{"date": "2026-09-22",
 "items": [{"repo": "owner/name", "number": 3765, "title": "...", "author": "epark_wev",
            "base": "release/3.3.0", "branch": "fix/CWEB-1600", "created": "2026-09-16",
            "review": "", "requested": true, "url": "https://github.com/.../pull/3765",
            "project": "shop", "version": "3.3.0"}],
 "error": "RuntimeError: ..."}
```
`error` 는 계산이 실패한 폴링에만 있고 그때 `items` 는 `[]` 다. 대상 버전이나 `repos` 가 없어
gh 를 부르지 않은 날도 키는 쓴다 — 브리핑이 "조회 안 함" 과 "0건" 을 구분해야 한다.
`poll._review_todo()` 는 `_watch` 와 별도 try 이고 `consecutive_errors` 를 올리지 않는다.

### heartbeat.py
자기감시. `brief_missing` / `brief_partial` / `brief_unsent` 3단계.
**살아 있는 쪽(폴링)이 죽은 쪽(브리핑)을 감시한다** — 폴링은 Atlassian 토큰만 쓰므로 클로드 인증과 무관하게 돈다.
알림은 `MultiNotifier([slack, osascript])` 로 2차 채널까지. Slack 하나에 의존하면 봇 토큰이 죽을 때 경고도 사라진다.

### decisions.py
브리핑 `### 결정` 의 `↳ 답:` 파서. **Slack 봇은 발신 전용이라 이 파일이 유일한 회신 경로다.**
`answer_hash`(원문) 와 `answer_key`(마커·공백 무시) 둘 중 하나만 맞아도 처리된 것으로 본다 —
`decision-apply` 가 붙이는 `✅ D-NN 기록` 마커 때문에 원문 해시가 바뀌어 한 바퀴 헛도는 것을 막는다.
