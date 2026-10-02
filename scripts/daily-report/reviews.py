"""리뷰 TODO — QA 를 앞둔 버전의 타인 PR 중 내가 아직 리뷰하지 않은 것.

감시(W1~W10)는 전부 "내가 놓친 것"을 센다. 그런데 QA 직전에 실제로 밀리는 것은
내 티켓이 아니라 **남의 PR 리뷰**다 — 그 버전 브랜치로 열린 PR 이 승인 없이 쌓이면
QA 가 시작돼도 머지가 안 되고, 그건 리뷰어인 내 할 일이다. 이 모듈은 그 목록을
「네가 할 일 › 리뷰」 에 올릴 형태로 뽑는다.

설계에서 정한 것들:

- **감시 규칙이 아니다.** 놓친 것이 아니라 할 일이므로 등급·접힘·seen 이 없다.
  매일 전체 목록을 다시 계산해 `_state.json["review_todo"]` 에 통째로 넣는다.
- **창은 QA D-`lead_days` 부터 prod 배포일까지.** 그 전은 아직 PR 이 없고, 그 뒤는
  릴리즈가 끝난 것이다. `비고` 가 배포완료인 버전도 뺀다.
- **base 는 `release/{버전}` 하나다.** 프로젝트별 브랜치 규칙을 설정으로 받지 않는다 —
  실측 리포가 전부 이 규칙이고, 설정 키가 늘면 한쪽이 낡는다.
- **`gh` 의 `@me` 를 쓴다.** 내 로그인을 설정에 적지 않는다. `-reviewed-by:@me` 는 내가
  **코멘트만 남긴 PR 도 뺀다** — 그건 "리뷰를 시작했다"는 뜻이니 TODO 에서 빠져도
  된다고 보고 받아들인 트레이드오프다.
- **어떤 실패도 빈 리스트 + stderr 한 줄이다.** 폴링을 죽이지 않는다. `github.py` 와
  같은 이유고, `_run`·`_warn`·날짜 파서를 그대로 빌려 쓴다.
- **`today` 는 주입받는다.** 시계를 읽지 않는다.
"""

import json
import shutil
import sys
from dataclasses import dataclass
from datetime import date, timedelta

from github import GH, LIMIT, _day, _int, _run, _text, _warn

DEFAULT_LEAD_DAYS = 7
BASE_TEMPLATE = "release/{version}"

# 내 PR 과 내가 이미 리뷰한 PR, 드래프트를 서버 쪽에서 거른다. 클라이언트에서 거르면
# 내 로그인을 알아야 하고, 그러면 설정 키가 하나 는다.
SEARCH = "-author:@me -reviewed-by:@me draft:false"

# `commits`·`reviews` 를 넣지 마라 — `--limit 100` 과 곱해지면 GraphQL 노드 한도를
# 넘어 목록 전체가 실패한다 (github.py 실측). `reviewRequests` 는 가볍다.
LIST_FIELDS = (
    "number",
    "title",
    "author",
    "baseRefName",
    "headRefName",
    "createdAt",
    "reviewDecision",
    "reviewRequests",
    "url",
)

APPROVED = "APPROVED"
TITLE_LIMIT = 60


@dataclass(frozen=True)
class ReviewPR:
    repo: str          # "owner/name"
    number: int
    title: str
    author: str        # 로그인
    base: str          # "release/3.3.0"
    branch: str        # head
    created: date
    review: str        # "APPROVED" | "CHANGES_REQUESTED" | "REVIEW_REQUIRED" | ""
    requested: bool    # 리뷰 요청이 걸려 있는지 (누구에게든)
    url: str
    project: str = ""  # 브리핑 라벨 `[shop 3.3.0]` 용
    version: str = ""

    @property
    def subject(self) -> str:
        return f"{self.repo}#{self.number}"

    @property
    def approved(self) -> bool:
        """다른 사람이 이미 승인했는지. `-reviewed-by:@me` 라 내 승인일 수는 없다."""
        return self.review == APPROVED


# ---------------------------------------------------------------------------
# 대상 버전
# ---------------------------------------------------------------------------

def review_targets(releases, today, cfg) -> list[tuple[str, str, str]]:
    """QA 창에 든 릴리즈 → [(project, version, base_branch)]. 중복 없이, 표 순서대로."""
    lead = lead_days(cfg)
    found: list[tuple[str, str, str]] = []
    for release in releases or []:
        if not _in_window(release, today, lead):
            continue
        target = (release.project, release.version, BASE_TEMPLATE.format(version=release.version))
        if target not in found:
            found.append(target)
    return found


def _in_window(release, today, lead) -> bool:
    qa_start = getattr(release, "qa_start", None)
    if not isinstance(qa_start, date):
        return False  # QA 일정을 모르는 버전은 "앞두고 있다"고 말할 수 없다
    if getattr(release, "released", False):
        return False
    if today < qa_start - timedelta(days=lead):
        return False
    prod = getattr(release, "prod_deploy", None)
    if isinstance(prod, date) and today > prod:
        return False
    return True


def lead_days(cfg) -> int:
    value = _settings(cfg).get("lead_days", DEFAULT_LEAD_DAYS)
    try:
        days = int(value)
    except (TypeError, ValueError):
        return DEFAULT_LEAD_DAYS
    return days if days >= 0 else DEFAULT_LEAD_DAYS


def include_approved(cfg) -> bool:
    """타인이 승인한 PR 도 남길지. 기본 True — 승인 1 이어도 내 리뷰가 없으면 내 할 일이다."""
    value = _settings(cfg).get("include_approved", True)
    if isinstance(value, str):
        return value.strip().lower() not in ("false", "no", "0", "off", "")
    return bool(value)


def _settings(cfg) -> dict:
    table = getattr(cfg, "review", None)
    return table if isinstance(table, dict) else {}


# ---------------------------------------------------------------------------
# gh 조회
# ---------------------------------------------------------------------------

def list_review_todo(slugs, targets, today, include_approved=True) -> list[ReviewPR]:
    """slug × target 마다 `gh pr list --base release/{버전}` 을 한 번씩. **예외를 던지지 않는다.**

    `--search "-author:@me -reviewed-by:@me draft:false"` 로 내 PR·내가 리뷰한 PR·드래프트를
    서버에서 거른다. `-reviewed-by:@me` 는 내가 코멘트만 남긴 PR 도 걸러낸다 — 받아들인
    트레이드오프다 (리뷰를 시작한 PR 은 TODO 가 아니다).

    정렬: 승인 0 이 먼저, 그 안에서 오래된 순, 같으면 repo/number.
    """
    clean_slugs = _dedupe(str(slug or "").strip() for slug in slugs or [])
    clean_targets = [t for t in targets or [] if isinstance(t, tuple) and len(t) == 3 and t[2]]
    if not clean_slugs or not clean_targets:
        return []

    if not shutil.which(GH):
        print(f"  {GH} CLI 를 찾을 수 없어 리뷰 TODO 조회를 건너뜁니다.", file=sys.stderr)
        return []

    found: dict[str, ReviewPR] = {}
    for slug in clean_slugs:
        for project, version, base in clean_targets:
            try:
                for pull in _prs(slug, base, project, version, today):
                    found.setdefault(pull.subject, pull)
            except Exception as exc:  # 예측하지 못한 것까지 여기서 멈춘다
                _warn(f"pr list {slug} --base {base}", f"{type(exc).__name__}: {exc}")

    prs = list(found.values())
    if not include_approved:
        prs = [pull for pull in prs if not pull.approved]
    return sorted(prs, key=_order)


def _order(pull):
    return (pull.approved, pull.created, pull.repo, pull.number)


def _dedupe(values) -> list[str]:
    seen: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.append(value)
    return seen


def _prs(slug, base, project, version, today) -> list[ReviewPR]:
    label = f"pr list {slug} --base {base}"
    raw = _run(_list_command(slug, base), label=label)
    if raw is None or not raw.strip():
        return []

    try:
        rows = json.loads(raw)
    except (ValueError, TypeError) as exc:
        _warn(label, f"{type(exc).__name__}: {exc}")
        return []
    if not isinstance(rows, list):
        _warn(label, f"목록이 아닌 응답: {type(rows).__name__}")
        return []

    found = []
    for row in rows:
        pull = _review_pr(slug, row, project, version, today)
        if pull is not None:
            found.append(pull)
    return found


def _list_command(slug, base) -> list[str]:
    return [
        GH, "pr", "list",
        "--repo", slug,
        "--base", base,
        "--state", "open",
        "--limit", LIMIT,
        "--search", SEARCH,
        "--json", ",".join(LIST_FIELDS),
    ]


def _review_pr(slug, row, project, version, today) -> ReviewPR | None:
    if not isinstance(row, dict):
        return None
    number = _int(row.get("number"))
    if number is None:
        return None
    author = row.get("author")
    requests = row.get("reviewRequests")
    return ReviewPR(
        repo=slug,
        number=number,
        title=_text(row.get("title")),
        author=_text(author.get("login")) if isinstance(author, dict) else _text(author),
        base=_text(row.get("baseRefName")),
        branch=_text(row.get("headRefName")),
        created=_day(row.get("createdAt"), today) or today,
        review=_text(row.get("reviewDecision")).upper(),
        requested=bool(requests) if isinstance(requests, list) else False,
        url=_text(row.get("url")),
        project=_text(project),
        version=_text(version),
    )


# ---------------------------------------------------------------------------
# 출력
# ---------------------------------------------------------------------------

def to_state(prs, today) -> dict:
    """`_state.json["review_todo"]`. 브리핑은 이것만 읽는다 — gh 를 다시 부르지 않는다."""
    return {
        "date": today.isoformat(),
        "items": [_item(pull) for pull in prs or []],
    }


def _item(pull) -> dict:
    return {
        "repo": pull.repo,
        "number": pull.number,
        "title": pull.title,
        "author": pull.author,
        "base": pull.base,
        "branch": pull.branch,
        "created": pull.created.isoformat(),
        "review": pull.review,
        "requested": pull.requested,
        "url": pull.url,
        "project": pull.project,
        "version": pull.version,
    }


def summary_lines(prs, today) -> list[str]:
    """poll stdout 용. 0건이면 빈 리스트 — 매시 로그에 아무 일 없다는 줄을 늘리지 않는다."""
    prs = list(prs or [])
    if not prs:
        return []
    unapproved = sum(1 for pull in prs if not pull.approved)
    lines = [f"  리뷰 대기: {len(prs)}건 (승인 0: {unapproved} · 타인 승인: {len(prs) - unapproved})"]
    for pull in prs:
        lines.append(
            f"    [{pull.project} {pull.version}] #{pull.number} {pull.author}"
            f" · {_age(pull, today)}일째 · {_review_label(pull)} · {_short(pull.title)}"
        )
    return lines


def _review_label(pull) -> str:
    return "타인 승인" if pull.approved else "승인 0"


def _age(pull, today) -> int:
    if not isinstance(today, date) or not isinstance(pull.created, date):
        return 0
    return max((today - pull.created).days, 0)


def _short(text) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= TITLE_LIMIT else text[:TITLE_LIMIT - 1] + "…"
