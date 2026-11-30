# Jira 설명 틀 (Phase 3.5 · 5.5)

## 쓰는 법

- 섹션 이름·순서 고정. 채울 게 없으면 섹션을 지우지 말고 `없음`.
- 칸 표기: `작업 후 채움`(Phase 5.5에서 채울 칸), `확인`(출처 있음) / `추정`(근거만 있음).
- 미리보기는 아래 마크다운 틀로 보여주고, Jira에는 **HTML**로 쓴다 (`editJiraIssue` + `contentFormat: "html"`). → § HTML 요령
- **ASCII 다이어그램 금지.** 구조·흐름은 PNG 그림 + 리포트 링크. → § 그림 넣기
- 기존 설명에서 옮길 곳이 없는 내용은 `기타`에 원문 그대로. 버리지 않는다.

## 틀

```markdown
## 한눈에

| 항목 | FE 작업 | 비고 |
|------|---------|------|
| {작업 단위} | {FE가 하는 일 한 줄} | {BE 의존·일정·주의} |

## 요구사항

| R | 요구사항 | 출처 | 확인·추정 |
|---|----------|------|-----------|
| R1 | {요구사항} | {기획서 위치(페이지·절) 또는 티켓 문구 인용} | 확인 |
| R2 | {요구사항} | {추정 근거} | 추정 |

## 영향 범위

[그림: 구조 지도 — 화면 → 컴포넌트 → API 필드 — /abs/path/{JIRA-KEY}-structure-map.png]
[그림: 데이터 흐름 — /abs/path/{JIRA-KEY}-data-flow.png]
자세히는 링크의 3파트 리포트.

## 바뀌는 점

| 영역 | develop(지금) | 작업 후 |
|------|---------------|---------|
| {화면·동작·API} | {지금 동작} | 작업 후 채움 |

## 구현 주의

### {사람 판단 필요 항목}
- 상황: {언제, 무엇이 갈리는지}
- 선택지별 결과:
  - A. {선택지} → {결과}
  - B. {선택지} → {결과}
- 의견: {FE 의견과 이유}
- 확인 상태: 미확인 | 문의 중({담당}) | 확정({결정})

## 확인 필요

- [ ] {내용} · 담당: 기획 | BE | FE · 상태: 미확인 | 문의 중 | 확인됨({답})

## QA 시나리오

| 분류 | 시나리오 | 기대 결과 | 결과 |
|------|----------|-----------|------|
| 정상 | {주 흐름} | {보여야 할 것} | 작업 후 채움 |
| 실패 | {API 에러·권한 없음 등} | … | 작업 후 채움 |
| 진행 중 재조작 | {요청 중 다시 누름·뒤로 가기 등} | … | 작업 후 채움 |
| 경계 데이터 | {0개·최대치·긴 텍스트·빈 응답 등} | … | 작업 후 채움 |
| 키보드 (UI일 때) | {탭 이동·Enter·Esc} | … | 작업 후 채움 |

## 링크

- 기획서: {링크}
- 상위·관련 티켓: {JIRA-KEY} …
- 3파트 리포트: {링크} — 비공개 리포트. 팀이 열려면 작성자가 Share로 공유해야 한다

## 기타

{기존 설명 중 위 섹션에 맞지 않는 내용 — 원문 그대로}
```

- `바뀌는 점`의 `develop`은 base 브랜치 이름. base가 다르면 그 이름으로.
- `구현 주의`는 리포트의 `사람 판단 필요` 항목마다 1블록. 의견·확인 상태는 Phase 3 결과에서.
- `확인 필요`는 리포트의 확인 필요 + `추정` R. 확인되면 체크하고 답을 적는다.

## HTML 요령

모양을 모르면 `getContentFormatGuide`(`toolName: "editJiraIssue"`)로 확인한다.

| 쓰임 | HTML |
|------|------|
| 섹션 제목 | `<h2>한눈에</h2>` |
| 표 | `<table><thead><tr><th>…</th></tr></thead><tbody><tr><td>…</td></tr></tbody></table>` |
| 확인 필요 | `<ul data-type="task-list"><li data-type="task-item"><input type="checkbox"> 내용 · 담당 · 상태</li></ul>` (확인되면 `checked`) |
| 구현 주의 1블록 | `<div data-type="panel-note"><p><strong>{항목}</strong></p><ul><li>상황: …</li>…</ul></div>` — 패널 안에 표 불가 |
| 확인 상태 | `<span data-type="status" data-color="yellow">미확인</span>` — 문의 중 `blue`, 확정·확인됨 `green` |
| 작업 후 채움 | `<span style="color: #97a0af">작업 후 채움</span>` |
| 기획서·티켓 링크 | `<a href="URL" data-card-appearance="inline"></a>` |
| 리포트 링크 | `<a href="URL">3파트 리포트</a>` — 비공개라 카드가 안 그려질 수 있어 일반 링크 |

- 컬럼 레이아웃(`<section data-type="layout-*">`) 금지 — Jira에선 설명이 빈 값으로 저장된다.
- 기존 설명의 노드(특히 미디어)는 받은 HTML 그대로 옮긴다.

## 그림 넣기

`영향 범위`에 리포트의 구조 지도·데이터 흐름을 PNG로 넣는다. 미리보기 승인 전에는 업로드하지 않는다.

1. **캡처**: 리포트 페이지에서 해당 섹션만 요소 단위로 캡처한다 (로그인된 브라우저 자동화 도구의 요소 스크린샷 등). 글자가 읽히는 폭(가로 1200px 안팎). 파일명 `{JIRA-KEY}-structure-map.png`, `{JIRA-KEY}-data-flow.png`, 절대경로로 저장.
2. **업로드 (1단계만)**: Atlassian MCP v2
   ```
   executeWrite({ name: "uploadAttachmentToJiraIssue", cloudId,
                  inputs: { issueIdOrKey: "{JIRA-KEY}", filePath: "/abs/path/{JIRA-KEY}-structure-map.png" } })
   ```
   응답의 `uploadCommand`를 셸에서 실행 → `fileId`·collection을 받는다.
   **`fileId`를 넣어 다시 호출하는 2단계는 하지 않는다** — 인라인 삽입과 겹쳐 첨부가 중복된다.
3. **삽입**: 설명 HTML의 `영향 범위` 자리에 media 노드를 넣어 `editJiraIssue`(`contentFormat: "html"`)로 쓴다.
   ```html
   <figure data-type="media-single" data-layout="center" data-width="80" data-width-type="percentage">
     <div data-type="media" data-media-type="file" data-id="{fileId}" data-collection="{collection}" data-alt="{JIRA-KEY}-structure-map.png"></div>
     <figcaption>구조 지도 — 화면 → 컴포넌트 → API 필드</figcaption>
   </figure>
   ```
   - `data-width-type="percentage"`를 빼면 픽셀로 읽혀 그림이 아주 작게 나온다.
   - 대안: `inlineFileId: ["{fileId}"]` + `inlineFileCollection: ["{collection}"]` — 설명 **끝**에 붙으므로 위치가 중요하면 쓰지 않는다.
4. **확인**: `getJiraIssue`(`responseContentFormat: "html"`)로 다시 읽어 `data-id`가 있는지 본다. Jira는 저장 시 collection·파일명을 지운다 — 정상.
5. **실패 시**: 그림 자리에 `그림 업로드 실패 — 3파트 리포트 참고` + 리포트 링크만 두고, 실패를 사용자에게 알린다.
