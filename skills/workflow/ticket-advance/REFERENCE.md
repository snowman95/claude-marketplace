# ticket-advance — Slack 보고 포맷

## 프로젝트·버전 표기

**모든 티켓 언급에 프로젝트와 버전을 붙인다.** 어느 릴리즈에 실리는 일인지가 우선순위를 가른다.

```
[shop 3.3.0] [CWEB-1547](https://…/browse/CWEB-1547) 배송비 쿠폰
[shop-admin 3.3.0] [CWEB-1548](https://…/browse/CWEB-1548) 배송비 쿠폰 어드민
[oms 1.15.0] [CWEB-1601](https://…/browse/CWEB-1601) …
```

판정 순서:
1. Jira `fixVersions` 가 `shop3.3.0` / `oms1.14.0` 형식 → 접두사가 프로젝트, 나머지가 버전
2. `fixVersions` 가 비었으면 티켓 md 의 `fix_version` frontmatter
3. `shop` vs `shop-admin` 은 **버전으로 구분되지 않는다.** summary 접두사 `[shop admin]` 또는
   티켓 md 경로(`myproject_admin/`)로 판정
4. 아무것도 없으면 `[shop ?]` 로 두고 버전 미정임을 드러낸다. 추측해서 채우지 마라

## 릴리즈 일정 푸터 (모든 브리핑 하단 고정)

`{vault}/daily/releases.md` 의 표를 읽는다. **이 파일은 사람이 관리한다. 절대 덮어쓰지 마라.**

보고에 등장한 프로젝트·버전만 추린다. 전체를 붙이지 마라.

```
━━━
*릴리즈 일정*
shop 3.3.0 · QA 모름 · 배포 모름
shop 3.2.0 · QA 모름 · 배포 2026-09-03 (완료)
```

- 표의 칸이 비어 있으면 **`모름`** 이라고 쓴다. Jira에서 추측해 채우지 마라
- `모름` 이 하나라도 있으면 마지막에 한 줄 덧붙인다:
  `→ 일정 비어있음: [releases.md](obsidian://open?vault=projects&file=daily/releases) 에 채워주세요`

## 링크 규칙 (모든 메시지 공통)

**링크는 전부 마크다운 링크 `[라벨](url)` 로 쓴다.** daily-brief 의 「표기 규칙」과 같은 규칙이다.
Slack 형식 `<url|text>` 는 **쓰지 마라** — 이 보고는 daily 파일·티켓 md 에도 옮겨 적히는데,
Obsidian 이 `|` 를 `%7C` 로 인코딩해 `…/CWEB-1547%7CCWEB-1547` 같은 깨진 링크가 된다.
Slack mrkdwn 으로의 변환은 발송 스크립트(`send_brief.py` → `notify.to_mrkdwn`)가 **자동으로** 한다.

**티켓 키는 항상 링크로 쓴다.** 맨 텍스트로 쓰지 마라.

```
[CWEB-1547](https://your-site.atlassian.net/browse/CWEB-1547)
```

**내가 봐야 할 문서는 로컬 Obsidian 링크로 준다.** 클릭하면 바로 열린다 (검증됨).

```
[CWEB-1547.md](obsidian://open?vault=projects&file=myproject/tasks/shop3.3.0/CWEB-1547)
```

- vault 이름은 `projects` 고정
- `file=` 값은 vault 루트 기준 상대경로, **확장자 `.md` 를 뺀다**
- 공백·한글은 URL 인코딩한다 (`%20` 등). 인코딩 안 하면 Slack이 링크를 중간에서 끊는다
- 라벨은 파일명 그대로 (`CWEB-1547.md`)

원격 문서(Confluence·Figma)는 원래 URL로 링크한다.

문서를 언급할 때는 **이름과 링크를 같이** 준다. 경로만 던지지 마라.

```
📄 [CWEB-1547.md](obsidian://…) · [배송비쿠폰 상세기획 v44](https://…/pages/5919834330) · [샵_장바구니](https://figma…)
```

## 구현 완료 보고

```
✅ **[shop 3.3.0]** [CWEB-1547](https://…/browse/CWEB-1547) 배송비 쿠폰 — 구현 완료, 검토 요청
`features/CWEB-1547` · `a1b2c3d` · 3 files · 워크트리 `.claude/worktrees/features+CWEB-1547`

*무엇이 바뀌어서*
기획서 v41에서 쿠폰 중복 적용이 허용으로 바뀜 (v26 → v44 중 코드 영향은 이 1건)

*무엇을 했나*
• 견적 요청에서 쿠폰 1개 제한 제거 — `useCartCouponQuote.ts`
• 중복 적용 시 배송비 행 분리 표시 — `DeliveryCartForm.tsx`

*자체 리뷰*
• 타입체크 통과 · 린트 통과
• ⚠️ E9 응답의 `groupKey` 에코백이 D-01 결정과 다르게 동작할 수 있음 — 실호출 검증 못 함

*네가 할 일*
1. 코드 리뷰 후 푸시
2. 백엔드 OOO에게 `groupKey` 에코백 확인

📄 [CWEB-1547.md](obsidian://…) · [기획서 v44](https://…)

━━━
*릴리즈 일정*
shop 3.3.0 · QA 모름 · 배포 모름
→ 일정 비어있음: [releases.md](obsidian://…) 에 채워주세요
```

## 중단 보고

```
⏸ **[shop 3.3.0]** [CWEB-1547](https://…/browse/CWEB-1547) 배송비 쿠폰 — 논의 필요로 중단

*🔴 내 작업이 막힌 지점*
쿠폰 중복 적용 시 배송비 산출 기준이 기획서 v44에 없음 — 이게 정해져야 견적 요청 분기를 짤 수 있음

*선택지*
A) 최대 할인 우선 — 기존 상품 쿠폰 로직과 일관
B) 순차 적용 — v41 문구를 문자 그대로 해석
→ 내 추천 A (기존 패턴 일치, 예외 분기 불필요)

*물어볼 사람*
기획 OOO — "중복 시 배송비 산출 기준 A/B"

*결정되면*
`useCartCouponQuote.ts` 분기 1곳 수정으로 끝남. 30분

*🟡 알아둘 것 (내 작업엔 영향 없음)*
• 정산 주기가 월 2회로 변경 (v43) — 백오피스 영역
• 쿠폰 발급 한도 정책 신설 (v42) — 어드민에서 처리

📄 [CWEB-1547.md](obsidian://…) · [기획서 v44 「쿠폰 정책」](https://…)
```

## 영향 없음 보고

브리핑 본문에 한 줄로만 넣는다. 별도 메시지를 보내지 마라.

```
• [CWEB-1547](https://…/browse/CWEB-1547) 기획서 v26 → v44 · 코드 영향 없음 (서식·문구 변경)
```

## 문구 규칙

- **"확인 바랍니다", "검토해주세요" 같은 빈 문장을 쓰지 마라.** 무엇을 어떻게 할지 번호로 적는다
- 내가 한 일과 사람이 할 일을 섞지 마라. 섹션을 나눈다
- 확신 없는 지점은 `⚠️` 로 표시하고 **왜 확신이 없는지** 한 줄 적는다. 숨기면 리뷰가 무의미해진다
- 실패한 것도 적는다. 타입체크가 깨졌으면 깨졌다고 쓴다
