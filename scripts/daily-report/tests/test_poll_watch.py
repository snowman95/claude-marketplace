"""poll.py 의 감시 계층 통합 — `--force`, parked 입력, watch 상태.

`tests/test_poll.py` 의 Rig 를 쓰지 않고 최소한의 장비를 따로 세운다. 감시가
필요한 입력(릴리즈 표·parked fixVersion·오래된 updated)이 폴링 본체 테스트와
겹치지 않고, 같은 파일을 양쪽에서 고치지 않으려는 것이다.

실제 API·실제 vault 는 건드리지 않는다.
"""

import json
from datetime import date, timedelta

import pytest

import poll
from github import PullRequest
from reviews import ReviewPR

FRIDAY = "2026-09-04"
SATURDAY = "2026-09-05"

RELEASES = """\
| 프로젝트 | 버전 | QA 시작 | prod 배포 | 비고 |
|---|---|---|---|---|
| shop | 3.2.0 | 2026-08-10 | 2026-09-03 | QA중 |
| shop | 3.3.0 | 2026-09-14 | 2026-10-07 | 개발중 |
"""

MD_BODY = """
# {key}

## 문의·Blocked

- 없음
"""

STALE = "2026-08-10T18:22:00.000+0900"   # FRIDAY 기준 25일 전
FRESH = "2026-09-03T18:22:00.000+0900"


def issue(key, status="진행 중", category="진행 중", updated=FRESH, fix_versions=()):
    fields = {
        "summary": f"{key} 요약",
        "status": {"name": status, "statusCategory": {"name": category}},
        "updated": updated,
    }
    if fix_versions:
        fields["fixVersions"] = [{"name": name} for name in fix_versions]
    return {"key": key, "fields": fields}


class FakeJira:
    def __init__(self):
        self.constructed = 0
        self.active = []
        self.parked = []

    def __call__(self, site, email, token):
        self.constructed += 1
        return self

    def search(self, jql, fields, max_results=100):
        if "project IN" in jql:
            return []
        if "statusCategory" in jql:
            return list(self.active)
        return list(self.parked)


class FakeConfluence:
    def __call__(self, site, email, token):
        return self

    def page_versions(self, ids):
        return {}


class FakeGithub:
    """`gh` 를 부르지 않는 대역. 폴링이 넘긴 슬러그를 기록한다."""

    def __init__(self):
        self.slugs = None
        self.today = None
        self.prs = []
        self.error = None
        self.remotes = {}
        self.asked = []

    def list_open_prs(self, slugs, today):
        self.slugs = list(slugs)
        self.today = today
        if self.error is not None:
            raise self.error
        return list(self.prs)

    def repo_slug(self, path):
        self.asked.append(str(path))
        return self.remotes.get(str(path))


class Rig:
    def __init__(self, tmp_path, monkeypatch):
        self.vault = tmp_path / "projects"
        self.daily = self.vault / "daily"
        self.daily.mkdir(parents=True)
        self.tmp = tmp_path
        self.monkeypatch = monkeypatch
        self.jira = FakeJira()
        self.notifications = []
        self.config_lines = [
            f'vault = "{self.vault}"',
            'site = "example.atlassian.net"',
            'email = "me@example.com"',
            'parked_statuses = ["Ready to Deploy"]',
            "qa_projects = []",
            "qa_lookback_days = 7",
            "repos = []",
        ]

        self.github = FakeGithub()

        monkeypatch.setattr(poll, "JiraClient", self.jira)
        monkeypatch.setattr(poll.github_mod, "list_open_prs", self.github.list_open_prs)
        monkeypatch.setattr(poll.github_mod, "repo_slug", self.github.repo_slug)
        monkeypatch.setattr(poll, "ConfluenceClient", FakeConfluence())
        monkeypatch.setattr(poll, "load_token", lambda email: "atl-token")
        monkeypatch.setattr(poll, "load_figma_token", lambda: None)
        monkeypatch.setattr(
            poll.subprocess, "run", lambda *a, **k: self.notifications.append(a[0])
        )

    # --- 입력 -------------------------------------------------------------
    def releases(self, body=RELEASES):
        (self.daily / "releases.md").write_text(body, encoding="utf-8")

    def md(self, key, frontmatter=()):
        path = self.vault / "myproject" / "tasks" / "shop3.3.0" / f"{key}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        head = [f"jira_key: {key}", *frontmatter]
        path.write_text(
            "---\n" + "\n".join(head) + "\n---\n" + MD_BODY.format(key=key),
            encoding="utf-8",
        )
        return path

    def parked_release(self, count, version="shop3.2.0", first=9000):
        self.jira.parked = [
            issue(
                f"WPQ-{first + i}",
                status="Ready to Deploy",
                fix_versions=(version,),
            )
            for i in range(count)
        ]

    def with_repos(self, *paths):
        self.config_lines = [
            line for line in self.config_lines if not line.startswith("repos =")
        ]
        joined = ", ".join(f'"{path}"' for path in paths)
        self.config_lines.append(f"repos = [{joined}]")

    # --- 실행 -------------------------------------------------------------
    @property
    def config(self):
        path = self.tmp / "config.toml"
        path.write_text("\n".join(self.config_lines) + "\n", encoding="utf-8")
        return path

    def run(self, date=FRIDAY, dry_run=False, force=False):
        argv = ["--config", str(self.config), "--date", date]
        if dry_run:
            argv.append("--dry-run")
        if force:
            argv.append("--force")
        return poll.main(argv)

    # --- 산출물 -----------------------------------------------------------
    @property
    def state_path(self):
        return self.daily / "_state.json"

    def state(self):
        return json.loads(self.state_path.read_text(encoding="utf-8"))


@pytest.fixture
def rig(tmp_path, monkeypatch):
    return Rig(tmp_path, monkeypatch)


# ---------------------------------------------------------------------------
# --force
# ---------------------------------------------------------------------------

def test_force_runs_on_a_weekend(rig):
    """주간 회고가 토요일에 `--force` 로 돌린다. 끝까지 돌아야 한다.

    주말 가드 자체는 이후 다른 작업에서 제거됐다. 여기서 지키는 계약은
    "`--force` 로 부르면 주말에도 폴링이 완주한다" 하나다.
    """
    rig.jira.active = [issue("CWEB-1547")]

    assert rig.run(date=SATURDAY, force=True) == 0

    assert rig.jira.constructed == 1
    assert rig.state_path.exists()
    assert set(rig.state()["tickets"]) == {"CWEB-1547"}


def test_force_is_accepted_without_error(rig):
    rig.jira.active = [issue("CWEB-1547")]
    assert rig.run(date=SATURDAY, force=True) == 0
    assert rig.run(date=FRIDAY, force=True) == 0


def test_force_on_a_weekday_changes_nothing(rig):
    rig.jira.active = [issue("CWEB-1547")]
    assert rig.run(force=True) == 0
    assert rig.jira.constructed == 1


# ---------------------------------------------------------------------------
# parked 입력
# ---------------------------------------------------------------------------

def test_parked_tickets_stay_out_of_state(rig):
    """수백 건이라 state 를 부풀린다. 감시 입력으로만 쓴다."""
    rig.releases()
    rig.jira.active = [issue("CWEB-1547")]
    rig.parked_release(27)

    rig.run()

    assert set(rig.state()["tickets"]) == {"CWEB-1547"}


def test_parked_release_becomes_one_aggregated_alert(rig, capsys):
    """이전 구현이 티켓별로 만들어 릴리즈 하나를 27줄로 도배했다."""
    rig.releases()
    rig.jira.active = [issue("CWEB-1547")]
    rig.parked_release(27)

    rig.run()
    out = capsys.readouterr().out

    w1 = [line for line in out.splitlines() if "W1" in line]
    assert len(w1) == 1
    assert "[shop 3.2.0]" in w1[0]
    assert "27건" in w1[0]
    assert "WPQ-9000 외 26건" in w1[0]
    assert "1일 경과" in w1[0]


def test_watch_state_records_the_release_subject(rig):
    rig.releases()
    rig.jira.active = [issue("CWEB-1547")]
    rig.parked_release(3)

    rig.run()

    assert rig.state()["watch"]["shop3.2.0"] == {"W1": "2026-09-04"}


def test_no_releases_file_means_no_release_alerts(rig, capsys):
    rig.jira.active = [issue("CWEB-1547")]
    rig.parked_release(27)

    assert rig.run() == 0

    out = capsys.readouterr().out
    assert "W1" not in out
    assert rig.state()["watch"] == {}
    assert rig.state()["consecutive_errors"] == 0


def test_release_absent_from_the_table_is_silent(rig, capsys):
    rig.releases()
    rig.jira.active = [issue("CWEB-1547")]
    rig.parked_release(5, version="shop9.9.9")

    rig.run()

    assert "W1" not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# fix_version · blocked_since
# ---------------------------------------------------------------------------

def test_fix_version_comes_from_jira(rig):
    rig.jira.active = [issue("CWEB-1547", fix_versions=("shop3.3.0",))]
    rig.run()
    assert rig.state()["tickets"]["CWEB-1547"]["fix_version"] == "shop3.3.0"


def test_fix_version_falls_back_to_the_md(rig):
    """Jira fixVersions 가 비어 있는 티켓이 흔하다. md 선언이 durable 이다."""
    rig.md("CWEB-1547", frontmatter=['fix_version: "shop3.3.0"'])
    rig.jira.active = [issue("CWEB-1547")]

    rig.run()

    assert rig.state()["tickets"]["CWEB-1547"]["fix_version"] == "shop3.3.0"


def test_fix_version_prefers_a_parseable_jira_value(rig):
    rig.jira.active = [issue("CWEB-1547", fix_versions=("26.10 (v.3.20.0)", "shop3.3.0"))]
    rig.run()
    assert rig.state()["tickets"]["CWEB-1547"]["fix_version"] == "shop3.3.0"


def test_fix_version_is_empty_when_nothing_declares_it(rig):
    rig.jira.active = [issue("CWEB-1547")]
    rig.run()
    assert rig.state()["tickets"]["CWEB-1547"]["fix_version"] == ""


def test_blocked_since_is_recorded_when_blocked_turns_on(rig):
    rig.md("CWEB-1547", frontmatter=["blocked: true"])
    rig.jira.active = [issue("CWEB-1547")]

    rig.run()

    assert rig.state()["tickets"]["CWEB-1547"]["blocked_since"] == "2026-09-04"


def test_blocked_since_keeps_the_original_day(rig):
    rig.md("CWEB-1547", frontmatter=["blocked: true"])
    rig.jira.active = [issue("CWEB-1547")]
    rig.run(date="2026-09-01")

    rig.run(date=FRIDAY)

    assert rig.state()["tickets"]["CWEB-1547"]["blocked_since"] == "2026-09-01"


def test_blocked_since_is_dropped_when_blocked_turns_off(rig):
    rig.md("CWEB-1547", frontmatter=["blocked: true"])
    rig.jira.active = [issue("CWEB-1547")]
    rig.run()
    assert "blocked_since" in rig.state()["tickets"]["CWEB-1547"]

    rig.md("CWEB-1547", frontmatter=["blocked: false"])
    rig.run()

    assert "blocked_since" not in rig.state()["tickets"]["CWEB-1547"]


def test_unblocked_ticket_never_gets_the_key(rig):
    rig.md("CWEB-1547", frontmatter=["blocked: false"])
    rig.jira.active = [issue("CWEB-1547")]
    rig.run()
    assert "blocked_since" not in rig.state()["tickets"]["CWEB-1547"]


# ---------------------------------------------------------------------------
# 반복 억제 · 출력
# ---------------------------------------------------------------------------

def test_yellow_alert_folds_on_the_second_run(rig, capsys):
    rig.md("CWEB-1547")
    rig.jira.active = [issue("CWEB-1547", updated=STALE)]

    rig.run()
    first = capsys.readouterr().out
    assert "W7 [CWEB-1547]" in first
    assert "신규 1" in first

    rig.run()
    second = capsys.readouterr().out
    assert "W7 [CWEB-1547]" not in second
    assert "W7 계속 1건" in second
    assert "이어짐 1" in second


def test_red_alert_never_folds(rig, capsys):
    rig.releases()
    rig.jira.active = [issue("CWEB-1547")]
    rig.parked_release(3)

    rig.run()
    capsys.readouterr()
    rig.run()

    assert "W1 [shop 3.2.0]" in capsys.readouterr().out


def test_resolved_alert_leaves_the_seen_map(rig):
    rig.md("CWEB-1547")
    rig.jira.active = [issue("CWEB-1547", updated=STALE)]
    rig.run()
    assert "CWEB-1547" in rig.state()["watch"]

    rig.jira.active = [issue("CWEB-1547", updated=FRESH)]
    rig.run()

    assert rig.state()["watch"] == {}


def test_watch_ignore_silences_the_ticket(rig, capsys):
    rig.md("CWEB-1547", frontmatter=["watch_ignore: BE 일정 대기"])
    rig.jira.active = [issue("CWEB-1547", updated=STALE)]

    rig.run()

    assert "W7" not in capsys.readouterr().out
    assert rig.state()["watch"] == {}


def test_quiet_run_prints_no_watch_block(rig, capsys):
    rig.md("CWEB-1547")
    rig.jira.active = [issue("CWEB-1547")]

    rig.run()

    assert "감시 경보:" not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# 설정 · dry-run
# ---------------------------------------------------------------------------

def test_watch_table_raises_the_threshold(rig, capsys):
    rig.md("CWEB-1547")
    rig.jira.active = [issue("CWEB-1547", updated=STALE)]
    rig.config_lines += ["[watch]", "ticket_stale_days = 30"]

    rig.run()

    assert "W7" not in capsys.readouterr().out


def test_watch_table_lowers_the_threshold(rig, capsys):
    rig.md("CWEB-1547")
    rig.jira.active = [issue("CWEB-1547", updated=STALE)]
    rig.config_lines += ["[watch]", "ticket_stale_days = 5"]

    rig.run()

    assert "W7 [CWEB-1547]" in capsys.readouterr().out


def test_dry_run_computes_without_writing(rig, capsys):
    rig.releases()
    rig.md("CWEB-1547")
    rig.jira.active = [issue("CWEB-1547", updated=STALE)]
    rig.parked_release(4)

    assert rig.run(dry_run=True) == 0

    out = capsys.readouterr().out
    assert "W1 [shop 3.2.0]" in out
    assert "W7 [CWEB-1547]" in out
    assert not rig.state_path.exists()


def test_dry_run_does_not_touch_the_releases_file(rig):
    rig.releases()
    path = rig.daily / "releases.md"
    before = path.read_bytes()

    rig.jira.active = [issue("CWEB-1547")]
    rig.parked_release(4)
    rig.run(dry_run=True)
    rig.run()

    assert path.read_bytes() == before


def test_broken_releases_table_does_not_fail_the_poll(rig):
    rig.releases("| 이상한 | 표 |\n|---|---|\n| a | b |\n")
    rig.jira.active = [issue("CWEB-1547")]
    rig.parked_release(4)

    assert rig.run() == 0
    assert rig.state()["consecutive_errors"] == 0


def test_watch_failure_does_not_count_as_an_api_error(rig, monkeypatch, capsys):
    """감시는 로컬 계산이다. 버그로 '폴링 연속 실패' 알림이 울려선 안 된다."""
    rig.jira.active = [issue("CWEB-1547")]
    monkeypatch.setattr(
        poll.watch_mod, "evaluate", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    )

    assert rig.run() == 0

    assert rig.state()["consecutive_errors"] == 0
    assert "감시 평가 실패" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# PR 조회 배선 (W9)
# ---------------------------------------------------------------------------

def pull_request(number=101, repo="weverse/myproject", age=35, **over):
    fields = {
        "repo": repo,
        "number": number,
        "title": "CWEB-1547 쿠폰 할인 표시",
        "branch": "features/CWEB-1547",
        "created": date(2026, 9, 4) - timedelta(days=age),
        "draft": False,
        "mergeable": "MERGEABLE",
        "review": "REVIEW_REQUIRED",
        "last_commit": None,
    }
    fields.update(over)
    return PullRequest(**fields)


def test_pull_requests_reach_the_watch_layer(rig, capsys):
    """조회가 배선되지 않으면 W9 는 코드에만 있고 브리핑에는 없다."""
    rig.jira.active = [issue("CWEB-1547")]
    rig.github.prs = [pull_request()]

    assert rig.run() == 0

    w9 = [line for line in capsys.readouterr().out.splitlines() if "W9" in line]
    assert len(w9) == 1
    assert "[weverse/myproject#101]" in w9[0]
    assert "35일" in w9[0]


def test_pr_alerts_are_recorded_in_the_watch_state(rig):
    rig.jira.active = [issue("CWEB-1547")]
    rig.github.prs = [pull_request()]

    rig.run()

    assert rig.state()["watch"]["weverse/myproject#101"] == {"W9a": FRIDAY}


def test_pr_query_gets_the_polling_date(rig):
    rig.jira.active = [issue("CWEB-1547")]
    rig.run()
    assert rig.github.today == date(2026, 9, 4)


def test_slugs_come_from_the_configured_repos(rig):
    """설정 키를 새로 만들지 않는다 — `repos` 에서 origin 을 읽어 유도한다."""
    rig.with_repos("/repos/shop", "/repos/admin")
    rig.github.remotes = {
        "/repos/shop": "weverse/myproject",
        "/repos/admin": "weverse/admin",
    }
    rig.jira.active = [issue("CWEB-1547")]

    rig.run()

    assert rig.github.slugs == ["weverse/myproject", "weverse/admin"]


def test_repos_without_an_origin_are_skipped(rig):
    rig.with_repos("/repos/shop", "/repos/local-only")
    rig.github.remotes = {"/repos/shop": "weverse/myproject"}
    rig.jira.active = [issue("CWEB-1547")]

    rig.run()

    assert rig.github.slugs == ["weverse/myproject"]


def test_duplicate_slugs_are_queried_once(rig):
    """워크트리 두 개가 같은 origin 을 가리킨다. 같은 PR 을 두 줄로 내지 않는다."""
    rig.with_repos("/repos/shop", "/repos/shop-worktree")
    rig.github.remotes = {
        "/repos/shop": "weverse/myproject",
        "/repos/shop-worktree": "weverse/myproject",
    }
    rig.jira.active = [issue("CWEB-1547")]

    rig.run()

    assert rig.github.slugs == ["weverse/myproject"]


def test_no_repos_means_no_slugs(rig):
    rig.jira.active = [issue("CWEB-1547")]
    rig.run()
    assert rig.github.slugs == []
    assert rig.github.asked == []


def test_a_pr_query_failure_does_not_stop_polling(rig, capsys):
    """PR 조회 실패로 감시 8개가 같이 죽으면 남은 것이 없다."""
    rig.releases()
    rig.jira.active = [issue("CWEB-1547", updated=STALE, fix_versions=("shop3.2.0",))]
    rig.github.error = RuntimeError("gh 가 사라졌다")

    assert rig.run() == 0

    captured = capsys.readouterr()
    assert set(rig.state()["tickets"]) == {"CWEB-1547"}
    assert rig.state()["consecutive_errors"] == 0
    assert "W1" in captured.out
    assert "PR 조회 실패" in captured.err


def test_pr_alerts_fold_on_the_second_run(rig, capsys):
    """🟡 는 이미 아는 것이 되면 접힌다. PR 도 예외가 아니다."""
    rig.jira.active = [issue("CWEB-1547")]
    rig.github.prs = [pull_request()]

    rig.run()
    capsys.readouterr()
    rig.run()

    lines = [line for line in capsys.readouterr().out.splitlines() if "W9a" in line]
    assert len(lines) == 1
    assert "계속 1건" in lines[0]


def test_a_conflicting_pr_stays_visible(rig, capsys):
    rig.jira.active = [issue("CWEB-1547")]
    rig.github.prs = [pull_request(age=2, mergeable="CONFLICTING")]

    rig.run()
    capsys.readouterr()
    rig.run()

    lines = [line for line in capsys.readouterr().out.splitlines() if "W9b" in line]
    assert len(lines) == 1
    assert "계속" not in lines[0]
    assert "🔴" in lines[0]


def test_an_abandoned_pr_never_shows_up(rig, capsys):
    """실측의 449·384일 PR. 진행 중단된 것은 감시 대상이 아니다."""
    rig.jira.active = [issue("CWEB-1547")]
    rig.github.prs = [
        pull_request(number=2974, age=384),
        pull_request(number=1025, age=449, mergeable="CONFLICTING"),
    ]

    rig.run()

    assert "W9" not in capsys.readouterr().out
    assert rig.state()["watch"] == {}


# ---------------------------------------------------------------------------
# 리뷰 TODO 배선
# ---------------------------------------------------------------------------

REVIEW_RELEASES = """\
| 프로젝트 | 버전 | QA 시작 | prod 배포 | 비고 |
|---|---|---|---|---|
| shop | 3.3.0 | 2026-09-07 | 2026-10-07 | 개발중 |
"""


def review_pr(number=3765, **over):
    fields = {
        "repo": "weverse/myproject",
        "number": number,
        "title": "fix(계좌환불): [CWEB-1600] 환불 폼 리팩토링",
        "author": "epark_wev",
        "base": "release/3.3.0",
        "branch": "fix/CWEB-1600",
        "created": date(2026, 8, 29),
        "review": "",
        "requested": True,
        "url": f"https://github.com/weverse/myproject/pull/{number}",
        "project": "shop",
        "version": "3.3.0",
    }
    fields.update(over)
    return ReviewPR(**fields)


class FakeReviews:
    def __init__(self):
        self.calls = []
        self.prs = []
        self.error = None

    def __call__(self, slugs, targets, today, include_approved=True):
        self.calls.append({"slugs": list(slugs), "targets": list(targets),
                           "today": today, "include_approved": include_approved})
        if self.error is not None:
            raise self.error
        return list(self.prs)


@pytest.fixture
def fake_reviews(monkeypatch):
    fake = FakeReviews()
    monkeypatch.setattr(poll.reviews_mod, "list_review_todo", fake)
    return fake


def test_review_todo_key_is_written_even_when_nothing_qualifies(rig):
    rig.jira.active = [issue("CWEB-1547")]
    rig.run()
    assert rig.state()["review_todo"] == {"date": FRIDAY, "items": []}


def test_review_todo_skips_gh_without_targets(rig, fake_reviews):
    rig.releases()  # shop 3.3.0 QA 09-14 → FRIDAY 기준 D-10, 창 밖
    rig.with_repos("/repos/shop")
    rig.github.remotes = {"/repos/shop": "weverse/myproject"}
    rig.jira.active = [issue("CWEB-1547")]

    rig.run()

    assert fake_reviews.calls == []
    assert rig.state()["review_todo"]["items"] == []


def test_review_todo_skips_gh_without_repos(rig, fake_reviews):
    rig.releases(REVIEW_RELEASES)
    rig.jira.active = [issue("CWEB-1547")]

    rig.run()

    assert fake_reviews.calls == []
    assert rig.state()["review_todo"] == {"date": FRIDAY, "items": []}


def test_review_todo_reaches_the_state(rig, fake_reviews, capsys):
    rig.releases(REVIEW_RELEASES)
    rig.with_repos("/repos/shop")
    rig.github.remotes = {"/repos/shop": "weverse/myproject"}
    rig.jira.active = [issue("CWEB-1547")]
    fake_reviews.prs = [review_pr(), review_pr(number=3761, review="APPROVED")]

    assert rig.run() == 0

    call = fake_reviews.calls[0]
    assert call["slugs"] == ["weverse/myproject"]
    assert call["targets"] == [("shop", "3.3.0", "release/3.3.0")]
    assert call["today"] == date(2026, 9, 4)
    assert call["include_approved"] is True

    todo = rig.state()["review_todo"]
    assert todo["date"] == FRIDAY
    assert [item["number"] for item in todo["items"]] == [3765, 3761]
    assert todo["items"][0]["created"] == "2026-08-29"
    assert todo["items"][0]["project"] == "shop"

    out = capsys.readouterr().out
    assert "리뷰 대기: 2건 (승인 0: 1 · 타인 승인: 1)" in out
    assert "[shop 3.3.0] #3765 epark_wev · 6일째 · 승인 0" in out


def test_review_todo_passes_include_approved_from_config(rig, fake_reviews):
    rig.releases(REVIEW_RELEASES)
    rig.with_repos("/repos/shop")
    rig.github.remotes = {"/repos/shop": "weverse/myproject"}
    rig.jira.active = [issue("CWEB-1547")]
    rig.config_lines += ["[review]", "include_approved = false"]

    rig.run()

    assert fake_reviews.calls[0]["include_approved"] is False


def test_review_todo_lead_days_widens_the_window(rig, fake_reviews):
    rig.releases()  # QA 09-14, D-10
    rig.with_repos("/repos/shop")
    rig.github.remotes = {"/repos/shop": "weverse/myproject"}
    rig.jira.active = [issue("CWEB-1547")]
    rig.config_lines += ["[review]", "lead_days = 14"]

    rig.run()

    assert fake_reviews.calls[0]["targets"] == [("shop", "3.3.0", "release/3.3.0")]


def test_review_todo_failure_writes_an_error_and_keeps_polling(rig, fake_reviews, capsys):
    rig.releases(REVIEW_RELEASES)
    rig.with_repos("/repos/shop")
    rig.github.remotes = {"/repos/shop": "weverse/myproject"}
    rig.jira.active = [issue("CWEB-1547")]
    fake_reviews.error = RuntimeError("gh 가 사라졌다")

    assert rig.run() == 0

    state = rig.state()
    assert state["consecutive_errors"] == 0
    assert set(state["tickets"]) == {"CWEB-1547"}
    assert state["review_todo"]["date"] == FRIDAY
    assert state["review_todo"]["items"] == []
    assert "gh 가 사라졌다" in state["review_todo"]["error"]
    assert "리뷰 TODO 계산 실패" in capsys.readouterr().err


def test_review_todo_is_replaced_not_merged(rig, fake_reviews):
    rig.releases(REVIEW_RELEASES)
    rig.with_repos("/repos/shop")
    rig.github.remotes = {"/repos/shop": "weverse/myproject"}
    rig.jira.active = [issue("CWEB-1547")]
    fake_reviews.prs = [review_pr()]
    rig.run()
    assert len(rig.state()["review_todo"]["items"]) == 1

    fake_reviews.prs = []
    rig.run()

    assert rig.state()["review_todo"]["items"] == []
    assert "error" not in rig.state()["review_todo"]


def test_review_todo_dry_run_does_not_write(rig, fake_reviews, capsys):
    rig.releases(REVIEW_RELEASES)
    rig.with_repos("/repos/shop")
    rig.github.remotes = {"/repos/shop": "weverse/myproject"}
    rig.jira.active = [issue("CWEB-1547")]
    fake_reviews.prs = [review_pr()]

    assert rig.run(dry_run=True) == 0

    assert "리뷰 대기: 1건" in capsys.readouterr().out
    assert not rig.state_path.exists()


def test_quiet_review_prints_nothing(rig, capsys):
    rig.jira.active = [issue("CWEB-1547")]
    rig.run()
    assert "리뷰 대기" not in capsys.readouterr().out
