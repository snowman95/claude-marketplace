"""Jira 설명을 다시 쓸 때 옛 설명의 내용이 새 설명에 빠짐없이 옮겨졌는지 기계로 대조한다 (ticket-workflow 3.5 · 5.5).

usage: python3 desc_facts.py <old.html|old.md> <new.html|new.md> [--min-chars 6] [--reworded] [--media-changed]
       python3 desc_facts.py --self-test

비교는 화면에 보이는 글자로만 한다: 태그와 속성 값을 지우고, 엔티티(&quot; 등)를 풀고, 공백을 정리한 본문.
옛 본문에서 뽑는 것
  - 문장: 문단 · 목록 항목 · 표 칸 · 제목을 문장 단위로 (정규화 후 --min-chars 글자 미만은 건너뜀)
  - 핵심 구절: 코드 이름(camelCase · 숫자 섞인 대문자 이름, 마크다운 `…`), 파일 경로(:줄), 「인용」 · "인용", 이슈 키, URL
구조로 따로 보는 것: 링크 주소(href)와 미디어 id(data-id) — 이 두 속성만.
새 본문에서 찾는 법: 공백 · 문장부호를 지운 본문에서 그대로 찾는다.
  문장이 통째로 없으면 → 핵심 구절이 모두 있고 낱말의 80% 이상이 있으면 '고쳐 씀'(--reworded로 출력), 아니면 '빠짐'.
--media-changed: 그림을 일부러 바꾼 경우. 사라진 미디어 id를 '바뀐 미디어'로만 출력하고 실패로 세지 않는다.
편집기 검사: 새 본문에 Jira 편집기가 열지 못하는 노드(<figcaption> = caption)가 있으면 실패. 보기 화면은 그려도 편집기가 빈 채로 뜬다.
결과: 빠진 문장 · 구절 · 링크 · 미디어를 출력하고 종료 코드 1. 하나도 없으면 0.
"""
import argparse
import html
import re
import sys

EDITOR_UNSUPPORTED = {'<figcaption': 'caption(<figcaption>) — 그림 아래 <p><em>…</em></p>로'}
BLOCK_END = re.compile(r'(?i)<br\s*/?>|</(p|li|td|th|h[1-6]|tr|div|figcaption|blockquote|pre|ul|ol|table)>')
TAG = re.compile(r'<[^>]*>')
KEY = [
    re.compile(r'`([^`\n]+)`'),
    re.compile(r'[\w./@-]+\.(?:tsx?|jsx?|py|json|md|ya?ml|css|html)(?::\d+(?:-\d+)?)?'),
    re.compile(r'「([^」]+)」'),
    re.compile(r'"([^"\n]{4,})"'),
    re.compile(r'\b[A-Z][A-Z0-9]+-\d+\b'),
    re.compile(r'https?://[^\s<>"\')\]]+'),
    re.compile(r'\b[a-z]+[A-Z]\w*|\b[A-Z][a-z0-9]+[A-Z]\w*'),
    re.compile(r'\b[A-Z][A-Z0-9_]*[0-9_][A-Z0-9_]*\b'),
]


def is_html(raw):
    return bool(re.search(r'(?i)<(p|ul|ol|table|h[1-6]|div|figure)\b', raw))


def visible_text(raw):
    """보이는 글자만: 태그·속성 값 제거, 엔티티 해제, 줄마다 공백 정리."""
    if is_html(raw):
        raw = re.sub(r'(?is)<(script|style)\b.*?</\1>', ' ', raw)
        raw = TAG.sub(' ', BLOCK_END.sub('\n', raw))
        raw = html.unescape(raw)
    else:
        raw = re.sub(r'(?m)^\s{0,3}(#{1,6}|[-*+]|\d+[.)]|>)\s+', '', raw)
        raw = re.sub(r'\[([^\]]*)\]\(([^)]*)\)', r'\1 \2', raw)
        raw = raw.replace('|', '\n').replace('**', '')
    lines = (re.sub(r'[ \t ]+', ' ', x).strip() for x in raw.split('\n'))
    return '\n'.join(x for x in lines if x)


def norm(t):
    return re.sub(r'[\W_]+', '', t.lower())


def sentences(text, min_chars):
    out = []
    for line in text.split('\n'):
        for s in re.split(r'(?<=[.!?。])\s+(?=\S)', line):
            s = s.strip(' -*·•\t')
            if len(norm(s)) >= min_chars:
                out.append(s)
    return list(dict.fromkeys(out))


def keys_of(text):
    found = []
    for rx in KEY:
        for m in rx.finditer(text):
            k = (m.group(1) if m.groups() else m.group(0)).strip()
            if len(norm(k)) >= 3:
                found.append(k)
    return list(dict.fromkeys(found))


def compare(old_raw, new_raw, min_chars=6, media_changed=False):
    old_text, new_text = visible_text(old_raw), visible_text(new_raw)
    new_n = norm(new_text + '\n' + '\n'.join(re.findall(r'href="([^"]+)"', new_raw)))

    def has_word(w):  # 조사·어미가 붙거나 빠져도 찾는다(데이터 / 데이터는)
        return norm(w) in new_n or (len(w) >= 3 and norm(w[:-1]) in new_n)
    old_sents = sentences(old_text, min_chars)
    missing, reworded = [], []
    for s in old_sents:
        if norm(s) in new_n:
            continue
        ks = [k for k in keys_of(s) if norm(k) not in new_n]
        words = re.findall(r'\w{2,}', s.lower())
        cover = sum(has_word(w) for w in words) / len(words) if words else 0
        (reworded if not ks and cover >= 0.8 else missing).append((s, ks, cover))
    lost_keys = [k for k in keys_of(old_text) if norm(k) not in new_n and not any(k in s for s, _, _ in missing)]
    new_hrefs = set(re.findall(r'href="([^"]+)"', new_raw))
    lost_links = [u for u in dict.fromkeys(re.findall(r'href="([^"]+)"', old_raw)) if u not in new_hrefs]
    new_media = set(re.findall(r'data-id="([^"]+)"', new_raw))
    lost_media = [m for m in dict.fromkeys(re.findall(r'data-id="([^"]+)"', old_raw)) if m not in new_media]
    bad_nodes = [msg for tag, msg in EDITOR_UNSUPPORTED.items() if tag in new_raw.lower()]
    failures = len(missing) + len(lost_keys) + len(lost_links) + (0 if media_changed else len(lost_media)) + len(bad_nodes)
    return {'sentences': len(old_sents), 'missing': missing, 'reworded': reworded, 'lost_keys': lost_keys,
            'lost_links': lost_links, 'lost_media': lost_media, 'media_changed': media_changed, 'bad_nodes': bad_nodes,
            'failures': failures}


def report(r, show_reworded=False):
    for s, ks, cover in r['missing']:
        print(f'빠짐: {s}' + (f'  [없는 구절: {", ".join(ks)}]' if ks else f'  [낱말 {cover:.0%}]'))
    for k in r['lost_keys']:
        print(f'빠진 구절: {k}')
    for u in r['lost_links']:
        print(f'빠진 링크: {u}')
    for m in r['lost_media']:
        print(f'{"바뀐 미디어(의도한 교체)" if r["media_changed"] else "빠진 미디어"}: {m}')
    for b in r['bad_nodes']:
        print(f'편집기가 못 여는 노드: {b}')
    if show_reworded:
        for s, _, cover in r['reworded']:
            print(f'고쳐 씀(확인): {s}  [낱말 {cover:.0%}]')
    print(f'== 옛 문장 {r["sentences"]} · 빠짐 {len(r["missing"])} · 고쳐 씀 {len(r["reworded"])} · '
          f'빠진 구절 {len(r["lost_keys"])} · 링크 {len(r["lost_links"])} · 미디어 {len(r["lost_media"])}'
          f'{"(의도한 교체)" if r["media_changed"] and r["lost_media"] else ""} · 편집기 불가 노드 {len(r["bad_nodes"])} · 실패 {r["failures"]}')


SAMPLE_HTML = (
    '<h2>Overview</h2><table><thead><tr><th><p>Item</p></th></tr></thead><tbody><tr><td><p>Remove the legacy '
    'field from the settings form.</p></td><td><p><span data-type="status" data-color="green">confirmed</span></p></td>'
    '</tr></tbody></table><h2>Impact</h2><figure data-type="media-single" data-layout="center" data-width="100" '
    'data-width-type="percentage"><div data-type="media" data-media-type="file" data-id="aaaa-1111" '
    'data-alt="map.png"></div></figure><p><em>Structure map &mdash; screen to API</em></p>'
    '<ul data-local-id="c1" data-type="task-list"><li data-local-id="c2" data-type="task-item"><input type="checkbox" '
    'checked> The server keeps &quot;existing value&quot; when the key is missing · <code>saveSettings</code> in '
    'src/settings/form.tsx:42</li></ul><p>Details: <a href="https://example.com/report">report</a></p>'
)
SAMPLE_MD = '## Overview\n\n- Remove the legacy field from the settings form.\n- Uses `saveSettings` (src/settings/form.tsx:42)\n'


def self_test():
    cases = []
    r = compare(SAMPLE_HTML, SAMPLE_HTML)
    cases.append(('HTML 자기 자신 → 실패 0', r['failures'] == 0 and not r['missing'] and not r['lost_keys']))
    r = compare(SAMPLE_MD, SAMPLE_MD)
    cases.append(('마크다운 자기 자신 → 실패 0', r['failures'] == 0))
    r = compare(SAMPLE_HTML, SAMPLE_HTML.replace('Remove the legacy field from the settings form.', ''))
    cases.append(('문장 하나를 지우면 → 빠짐 1', len(r['missing']) == 1))
    r = compare(SAMPLE_HTML, SAMPLE_HTML.replace('<code>saveSettings</code>', 'the save handler'))
    cases.append(('코드 이름을 바꾸면 → 잡힘', r['failures'] >= 1 and any('saveSettings' in str(x) for x in r['missing'] + r['lost_keys'])))
    swapped = SAMPLE_HTML.replace('aaaa-1111', 'bbbb-2222').replace('data-width="100"', 'data-width="80"')
    r = compare(SAMPLE_HTML, swapped)
    cases.append(('그림 교체 → 빠진 미디어 1(실패)', r['lost_media'] == ['aaaa-1111'] and r['failures'] == 1 and not r['lost_keys']))
    r = compare(SAMPLE_HTML, swapped, media_changed=True)
    cases.append(('그림 교체 + --media-changed → 실패 0', r['failures'] == 0))
    r = compare(SAMPLE_HTML, SAMPLE_HTML.replace('https://example.com/report', 'https://example.com/other'))
    cases.append(('링크 주소가 바뀌면 → 빠진 링크 1', r['lost_links'] == ['https://example.com/report']))
    captioned = swapped.replace('</figure>', '<figcaption>Structure map</figcaption></figure>', 1)
    r = compare(SAMPLE_HTML, captioned, media_changed=True)
    cases.append(('<figcaption>을 넣으면 → 편집기 불가 노드로 실패', r['failures'] == 1 and len(r['bad_nodes']) == 1))
    for name, ok in cases:
        print(('ok   ' if ok else 'FAIL ') + name)
    bad = sum(1 for _, ok in cases if not ok)
    print(f'== self-test {len(cases) - bad}/{len(cases)}')
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('old', nargs='?')
    ap.add_argument('new', nargs='?')
    ap.add_argument('--min-chars', type=int, default=6)
    ap.add_argument('--reworded', action='store_true', help='고쳐 쓴 문장도 출력')
    ap.add_argument('--media-changed', action='store_true', help='그림을 일부러 바꿈: 사라진 미디어 id를 실패로 세지 않음')
    ap.add_argument('--self-test', action='store_true', help='내장 예제로 동작 확인(자기 자신과 비교하면 0 등)')
    a = ap.parse_args()
    if a.self_test:
        sys.exit(self_test())
    if not (a.old and a.new):
        ap.error('old와 new 파일을 주거나 --self-test')
    old_raw, new_raw = open(a.old, encoding='utf-8').read(), open(a.new, encoding='utf-8').read()
    r = compare(old_raw, new_raw, a.min_chars, a.media_changed)
    report(r, a.reworded)
    sys.exit(1 if r['failures'] else 0)


if __name__ == '__main__':
    main()
