"""reviews.py — QA 를 앞둔 버전의 타인 PR 중 내 리뷰가 없는 것.

**실제 `gh` 를 부르지 않는다.** `subprocess.run` 을 갈아끼우고 고정 JSON 을 쓴다.
계약은 github.py 와 같다 — "실패해도 조용히 빈 리스트". 리뷰 TODO 가 폴링을 죽이면
감시 계층까지 같이 죽는다.
"""

import json
import subprocess
from datetime import date
from types import SimpleNamespace

import pytest

import reviews
from releases import Release
from reviews import ReviewPR

TODAY = date(2026, 9, 22)
SLUG = "weverse/myproject"
TARGET = ("shop", "3.3.0", "release/3.3.0")


# ---------------------------------------------------------------------------
# 조립 도우미
# ---------------------------------------------------------------------------

class Completed:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


class FakeRun:
    """argv 를 기록하고 미리 정한 결과를 돌려준다. 규칙은 위에서부터 먼저 맞는 것."""

    def __init__(self):
        self.calls = []
        self.rules = []
        self.fallback = Completed()

    def on(self, needle, result):
        self.rules.append((needle, result))
        return self

    def __call__(self, argv, **kwargs):
        self.calls.append({"argv": [str(a) for a in argv], "kwargs": kwargs})
        joined = " ".join(str(a) for a in argv)
        for needle, result in self.rules:
            if needle in joined:
                return self._value(result)
        return self._value(self.fallback)

    @staticmethod
    def _value(result):
        if isinstance(result, BaseException):
            raise result
        return result

    @property
    def argvs(self):
        return [call["argv"] for call in self.calls]

    def argv(self, index=0):
        return self.calls[index]["argv"]

    def kwargs(self, index=0):
        return self.calls[index]["kwargs"]


@pytest.fixture
def run(monkeypatch):
    fake = FakeRun()
    monkeypatch.setattr(subprocess, "run", fake)  # github._run 을 빌려 쓰므로 공유 모듈을 갈아끼운다
    monkeypatch.setattr(reviews.shutil, "which", lambda name: f"/opt/bin/{name}")
    return fake


def cfg(**review):
    return SimpleNamespace(review=dict(review))


def release(project="shop", version="3.3.0", qa_start=date(2026, 9, 29),
            prod_deploy=date(2026, 10, 20), note=""):
    return Release(project=project, version=version, qa_start=qa_start,
                   prod_deploy=prod_deploy, note=note)


def row(number=3765, title="fix(계좌환불): [CWEB-1600] 기존 수기 환불 폼 구조 리팩토링",
        author="epark_wev", base="release/3.3.0", branch="fix/CWEB-1600",
        created="2026-09-16T02:00:00Z", review="", requests=(),
        url="https://github.com/weverse/myproject/pull/3765"):
    return {
        "number": number,
        "title": title,
        "author": {"login": author},
        "baseRefName": base,
        "headRefName": branch,
        "createdAt": created,
        "reviewDecision": review,
        "reviewRequests": [{"login": name} for name in requests],
        "url": url,
    }


def listing(*rows):
    return Completed(stdout=json.dumps(list(rows)))


def pull(**over):
    fields = {
        "repo": SLUG,
        "number": 3765,
        "title": "제목",
        "author": "epark_wev",
        "base": "release/3.3.0",
        "branch": "fix/CWEB-1600",
        "created": date(2026, 9, 16),
        "review": "",
        "requested": False,
        "url": "https://github.com/weverse/myproject/pull/3765",
        "project": "shop",
        "version": "3.3.0",
    }
    fields.update(over)
    return ReviewPR(**fields)


# ---------------------------------------------------------------------------
# ReviewPR 계약
# ---------------------------------------------------------------------------

def test_review_pr_is_frozen():
    with pytest.raises(Exception):
        pull().number = 7


def test_review_pr_subject_is_repo_and_number():
    assert pull().subject == "weverse/myproject#3765"


def test_review_pr_approved_only_for_approved():
    assert pull(review="APPROVED").approved is True
    assert pull(review="REVIEW_REQUIRED").approved is False
    assert pull(review="").approved is False


# ---------------------------------------------------------------------------
# review_targets — QA 창
# ---------------------------------------------------------------------------

def test_target_appears_at_d_minus_seven():
    qa = TODAY.fromordinal(TODAY.toordinal() + 7)
    assert reviews.review_targets([release(qa_start=qa)], TODAY, cfg()) == [TARGET]


def test_target_hidden_at_d_minus_eight():
    qa = TODAY.fromordinal(TODAY.toordinal() + 8)
    assert reviews.review_targets([release(qa_start=qa)], TODAY, cfg()) == []


def test_target_on_qa_start_day():
    assert reviews.review_targets([release(qa_start=TODAY)], TODAY, cfg()) == [TARGET]


def test_target_during_qa():
    rel = release(qa_start=date(2026, 9, 14), prod_deploy=date(2026, 10, 7))
    assert reviews.review_targets([rel], TODAY, cfg()) == [TARGET]


def test_target_on_prod_deploy_day_still_counts():
    rel = release(qa_start=date(2026, 9, 14), prod_deploy=TODAY)
    assert reviews.review_targets([rel], TODAY, cfg()) == [TARGET]


def test_target_dropped_after_prod_deploy():
    rel = release(qa_start=date(2026, 8, 14), prod_deploy=date(2026, 9, 21))
    assert reviews.review_targets([rel], TODAY, cfg()) == []


def test_target_dropped_when_released():
    rel = release(qa_start=date(2026, 9, 14), prod_deploy=None, note="배포완료")
    assert reviews.review_targets([rel], TODAY, cfg()) == []


def test_target_without_prod_deploy_stays_open():
    rel = release(qa_start=date(2026, 9, 14), prod_deploy=None)
    assert reviews.review_targets([rel], TODAY, cfg()) == [TARGET]


def test_target_without_qa_start_is_skipped():
    rel = release(qa_start=None, prod_deploy=date(2026, 10, 7))
    assert reviews.review_targets([rel], TODAY, cfg()) == []


def test_lead_days_comes_from_config():
    qa = TODAY.fromordinal(TODAY.toordinal() + 10)
    assert reviews.review_targets([release(qa_start=qa)], TODAY, cfg(lead_days=14)) == [TARGET]
    assert reviews.review_targets([release(qa_start=qa)], TODAY, cfg(lead_days=7)) == []


def test_lead_days_garbage_falls_back_to_default():
    assert reviews.lead_days(cfg(lead_days="많이")) == reviews.DEFAULT_LEAD_DAYS
    assert reviews.lead_days(cfg(lead_days=-3)) == reviews.DEFAULT_LEAD_DAYS
    assert reviews.lead_days(SimpleNamespace()) == reviews.DEFAULT_LEAD_DAYS


def test_targets_are_deduped():
    rels = [release(), release()]
    assert reviews.review_targets(rels, TODAY, cfg()) == [TARGET]


def test_targets_keep_table_order():
    rels = [release(version="3.3.1", qa_start=date(2026, 9, 18)), release()]
    assert [t[1] for t in reviews.review_targets(rels, TODAY, cfg())] == ["3.3.1", "3.3.0"]


def test_base_branch_is_release_slash_version():
    assert reviews.review_targets([release(version="1.14.0")], TODAY, cfg())[0][2] == "release/1.14.0"


def test_include_approved_defaults_true():
    assert reviews.include_approved(cfg()) is True
    assert reviews.include_approved(SimpleNamespace()) is True


@pytest.mark.parametrize("value", [False, "false", "no", "0"])
def test_include_approved_off(value):
    assert reviews.include_approved(cfg(include_approved=value)) is False


# ---------------------------------------------------------------------------
# list_review_todo — 정상 경로
# ---------------------------------------------------------------------------

def test_list_parses_a_row(run):
    run.fallback = listing(row(requests=("me",)))

    prs = reviews.list_review_todo([SLUG], [TARGET], TODAY)

    assert len(prs) == 1
    pr = prs[0]
    assert pr.repo == SLUG
    assert pr.number == 3765
    assert pr.title.startswith("fix(계좌환불)")
    assert pr.author == "epark_wev"
    assert pr.base == "release/3.3.0"
    assert pr.branch == "fix/CWEB-1600"
    assert pr.created == date(2026, 9, 16)
    assert pr.review == ""
    assert pr.requested is True
    assert pr.url.endswith("/pull/3765")
    assert pr.project == "shop"
    assert pr.version == "3.3.0"


def test_list_builds_the_expected_command(run):
    run.fallback = listing(row())
    reviews.list_review_todo([SLUG], [TARGET], TODAY)

    argv = run.argv()
    assert argv[:3] == ["gh", "pr", "list"]
    assert argv[argv.index("--repo") + 1] == SLUG
    assert argv[argv.index("--base") + 1] == "release/3.3.0"
    assert argv[argv.index("--state") + 1] == "open"
    assert argv[argv.index("--limit") + 1] == "100"
    assert argv[argv.index("--search") + 1] == "-author:@me -reviewed-by:@me draft:false"
    fields = argv[argv.index("--json") + 1].split(",")
    for name in ("number", "title", "author", "baseRefName", "headRefName",
                 "createdAt", "reviewDecision", "reviewRequests", "url"):
        assert name in fields
    assert "--author" not in argv


def test_list_never_asks_for_commits_or_reviews(run):
    run.fallback = listing(row())
    reviews.list_review_todo([SLUG], [TARGET], TODAY)
    fields = run.argv()[run.argv().index("--json") + 1].split(",")
    assert "commits" not in fields
    assert "reviews" not in fields


def test_list_passes_a_timeout(run):
    run.fallback = listing(row())
    reviews.list_review_todo([SLUG], [TARGET], TODAY)
    kwargs = run.kwargs()
    assert kwargs["capture_output"] is True
    assert kwargs["timeout"] > 0


def test_list_covers_every_slug_and_target(run):
    run.fallback = listing()
    other = ("shop", "3.3.1", "release/3.3.1")
    reviews.list_review_todo(["a/b", "c/d"], [TARGET, other], TODAY)

    pairs = {(a[a.index("--repo") + 1], a[a.index("--base") + 1]) for a in run.argvs}
    assert pairs == {
        ("a/b", "release/3.3.0"), ("a/b", "release/3.3.1"),
        ("c/d", "release/3.3.0"), ("c/d", "release/3.3.1"),
    }


def test_list_labels_each_pr_with_its_target(run):
    run.on("release/3.3.1", listing(row(number=1))).on("release/3.3.0", listing(row(number=2)))
    prs = reviews.list_review_todo([SLUG], [TARGET, ("shop", "3.3.1", "release/3.3.1")], TODAY)
    by_number = {pr.number: pr.version for pr in prs}
    assert by_number == {1: "3.3.1", 2: "3.3.0"}


def test_list_without_slugs_or_targets_does_not_touch_gh(run):
    assert reviews.list_review_todo([], [TARGET], TODAY) == []
    assert reviews.list_review_todo([SLUG], [], TODAY) == []
    assert reviews.list_review_todo(None, None, TODAY) == []
    assert run.calls == []


def test_list_dedups_slugs(run):
    run.fallback = listing(row())
    prs = reviews.list_review_todo([SLUG, SLUG, "", None], [TARGET], TODAY)
    assert len(prs) == 1
    assert len(run.calls) == 1


def test_list_converts_timestamps_to_kst(run):
    run.fallback = listing(row(created="2026-09-15T16:30:00Z"))  # KST 09-16 01:30
    assert reviews.list_review_todo([SLUG], [TARGET], TODAY)[0].created == date(2026, 9, 16)


def test_list_clamps_a_future_created_date(run):
    run.fallback = listing(row(created="2027-01-01T00:00:00Z"))
    assert reviews.list_review_todo([SLUG], [TARGET], TODAY)[0].created == TODAY


def test_list_missing_fields_fall_back_to_blanks(run):
    run.fallback = listing({"number": 7})
    pr = reviews.list_review_todo([SLUG], [TARGET], TODAY)[0]
    assert pr.title == "" and pr.author == "" and pr.url == ""
    assert pr.review == "" and pr.requested is False
    assert pr.created == TODAY


def test_list_author_as_plain_string_is_kept(run):
    run.fallback = listing({"number": 7, "author": "someone"})
    assert reviews.list_review_todo([SLUG], [TARGET], TODAY)[0].author == "someone"


def test_list_skips_rows_without_a_number(run):
    run.fallback = listing({"title": "번호 없음"}, "문자열", 3, row(number=9))
    prs = reviews.list_review_todo([SLUG], [TARGET], TODAY)
    assert [pr.number for pr in prs] == [9]


def test_list_review_decision_is_uppercased(run):
    run.fallback = listing(row(review="approved"))
    assert reviews.list_review_todo([SLUG], [TARGET], TODAY)[0].approved is True


# ---------------------------------------------------------------------------
# 정렬 · 승인 필터
# ---------------------------------------------------------------------------

def test_list_sorts_unapproved_first_then_oldest(run):
    run.fallback = listing(
        row(number=1, created="2026-09-10T00:00:00Z", review="APPROVED"),
        row(number=2, created="2026-09-18T00:00:00Z"),
        row(number=3, created="2026-09-12T00:00:00Z"),
        row(number=4, created="2026-09-05T00:00:00Z", review="APPROVED"),
    )
    prs = reviews.list_review_todo([SLUG], [TARGET], TODAY)
    assert [pr.number for pr in prs] == [3, 2, 4, 1]


def test_list_ties_break_on_repo_then_number(run):
    run.fallback = listing(row(number=20), row(number=10))
    prs = reviews.list_review_todo(["b/b", "a/a"], [TARGET], TODAY)
    assert [(pr.repo, pr.number) for pr in prs] == [("a/a", 10), ("a/a", 20), ("b/b", 10), ("b/b", 20)]


def test_include_approved_false_drops_approved(run):
    run.fallback = listing(row(number=1, review="APPROVED"), row(number=2))
    prs = reviews.list_review_todo([SLUG], [TARGET], TODAY, include_approved=False)
    assert [pr.number for pr in prs] == [2]


def test_include_approved_true_keeps_approved(run):
    run.fallback = listing(row(number=1, review="APPROVED"), row(number=2))
    prs = reviews.list_review_todo([SLUG], [TARGET], TODAY, include_approved=True)
    assert [pr.number for pr in prs] == [2, 1]


# ---------------------------------------------------------------------------
# list_review_todo — 실패는 전부 빈 리스트
# ---------------------------------------------------------------------------

def test_list_without_gh_is_empty(run, monkeypatch, capsys):
    monkeypatch.setattr(reviews.shutil, "which", lambda name: None)
    assert reviews.list_review_todo([SLUG], [TARGET], TODAY) == []
    assert run.calls == []
    err = capsys.readouterr().err
    assert "gh" in err and err.count("\n") == 1


def test_list_timeout_is_empty(run, capsys):
    run.fallback = subprocess.TimeoutExpired(cmd="gh", timeout=20)
    assert reviews.list_review_todo([SLUG], [TARGET], TODAY) == []
    assert "TimeoutExpired" in capsys.readouterr().err


def test_list_bad_json_is_empty(run, capsys):
    run.fallback = Completed(stdout="{not json")
    assert reviews.list_review_todo([SLUG], [TARGET], TODAY) == []
    assert "실패" in capsys.readouterr().err


def test_list_non_list_json_is_empty(run):
    run.fallback = Completed(stdout=json.dumps({"number": 1}))
    assert reviews.list_review_todo([SLUG], [TARGET], TODAY) == []


def test_list_empty_stdout_is_empty(run):
    run.fallback = Completed(stdout="")
    assert reviews.list_review_todo([SLUG], [TARGET], TODAY) == []


def test_list_auth_failure_is_empty_and_quiet(run, capsys):
    run.fallback = Completed(stderr="gh: To get started with GitHub CLI, please run: gh auth login", returncode=4)
    assert reviews.list_review_todo([SLUG], [TARGET], TODAY) == []
    assert "gh auth login" in capsys.readouterr().err


def test_list_one_bad_target_does_not_sink_the_rest(run):
    run.on("release/3.3.1", RuntimeError("boom")).on("release/3.3.0", listing(row()))
    prs = reviews.list_review_todo([SLUG], [TARGET, ("shop", "3.3.1", "release/3.3.1")], TODAY)
    assert [pr.number for pr in prs] == [3765]


def test_list_unexpected_exception_is_swallowed(run, capsys):
    run.fallback = ValueError("이상한 것")
    assert reviews.list_review_todo([SLUG], [TARGET], TODAY) == []
    assert "이상한 것" in capsys.readouterr().err


def test_list_garbage_timestamp_does_not_raise(run):
    run.fallback = listing(row(created="언젠가"))
    assert reviews.list_review_todo([SLUG], [TARGET], TODAY)[0].created == TODAY


def test_list_malformed_targets_are_ignored(run):
    run.fallback = listing(row())
    assert reviews.list_review_todo([SLUG], ["release/3.3.0", ("a", "b"), ("shop", "3.3.0", "")], TODAY) == []
    assert run.calls == []


# ---------------------------------------------------------------------------
# to_state · summary_lines
# ---------------------------------------------------------------------------

def test_to_state_is_json_serialisable():
    state = reviews.to_state([pull(), pull(number=1, review="APPROVED", requested=True)], TODAY)
    text = json.dumps(state, ensure_ascii=False)
    back = json.loads(text)
    assert back["date"] == "2026-09-22"
    assert len(back["items"]) == 2
    item = back["items"][0]
    assert item == {
        "repo": SLUG, "number": 3765, "title": "제목", "author": "epark_wev",
        "base": "release/3.3.0", "branch": "fix/CWEB-1600", "created": "2026-09-16",
        "review": "", "requested": False,
        "url": "https://github.com/weverse/myproject/pull/3765",
        "project": "shop", "version": "3.3.0",
    }


def test_to_state_empty_keeps_the_date():
    assert reviews.to_state([], TODAY) == {"date": "2026-09-22", "items": []}


def test_summary_lines_empty_is_silent():
    assert reviews.summary_lines([], TODAY) == []


def test_summary_lines_header_and_rows():
    prs = [
        pull(title="fix(계좌환불): [CWEB-1600] 기존 수기 환불 폼 구조 리팩토링"),
        pull(number=3761, author="jkang_wev", created=date(2026, 9, 14), review="APPROVED"),
    ]
    lines = reviews.summary_lines(prs, TODAY)
    assert lines[0] == "  리뷰 대기: 2건 (승인 0: 1 · 타인 승인: 1)"
    assert lines[1] == (
        "    [shop 3.3.0] #3765 epark_wev · 6일째 · 승인 0 · "
        "fix(계좌환불): [CWEB-1600] 기존 수기 환불 폼 구조 리팩토링"
    )
    assert lines[2].startswith("    [shop 3.3.0] #3761 jkang_wev · 8일째 · 타인 승인 · ")


def test_summary_lines_truncate_long_titles():
    lines = reviews.summary_lines([pull(title="가" * 80)], TODAY)
    tail = lines[1].split(" · ")[-1]
    assert len(tail) == 60 and tail.endswith("…")


def test_summary_lines_never_show_negative_age():
    lines = reviews.summary_lines([pull(created=date(2026, 9, 30))], TODAY)
    assert "0일째" in lines[1]


def test_module_never_reads_the_clock():
    import inspect
    source = inspect.getsource(reviews)
    assert "date.today()" not in source
    assert "datetime.now(" not in source
