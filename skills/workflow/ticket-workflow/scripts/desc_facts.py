"""Jira 설명을 다시 쓸 때 옛 설명의 내용이 새 설명에 빠짐없이 옮겨졌는지 기계로 대조한다 (ticket-workflow 3.5 · 5.5).

usage: python3 desc_facts.py <old.html|old.md> <new.html|new.md> [--min-chars 6] [--reworded]

옛 설명에서 뽑는 것
  - 문장: 문단 · 목록 항목 · 표 칸 · 제목을 문장 단위로 (정규화 후 --min-chars 글자 미만은 건너뜀)
  - 핵심 구절: 코드(`…`, <code>, camelCase · 숫자 섞인 대문자 이름), 파일 경로(:줄), 「인용」 · "인용", 이슈 키, URL
  - 링크 주소(href)와 미디어 id(data-id)
새 설명에서 찾는 법: 태그 · 공백 · 문장부호를 지운 본문에서 그대로 찾는다.
  문장이 통째로 없으면 → 핵심 구절이 모두 있고 낱말의 80% 이상이 있으면 '고쳐 씀'(--reworded로 출력), 아니면 '빠짐'.
결과: 빠진 문장 · 구절 · 링크 · 미디어를 출력하고 종료 코드 1. 하나도 없으면 0.
"""
import argparse
import html
import re
import sys

BLOCK_END = re.compile(r'(?i)<br\s*/?>|</(p|li|td|th|h[1-6]|tr|div|figcaption|blockquote|pre)>')
TAG = re.compile(r'<[^>]+>')
KEY = [
    re.compile(r'`([^`\n]+)`'),
    re.compile(r'(?is)<code>(.*?)</code>'),
    re.compile(r'[\w./@-]+\.(?:tsx?|jsx?|py|json|md|ya?ml|css|html)(?::\d+(?:-\d+)?)?'),
    re.compile(r'「([^」]+)」'),
    re.compile(r'"([^"\n]{4,})"'),
    re.compile(r'\b[A-Z][A-Z0-9]+-\d+\b'),
    re.compile(r'https?://[^\s<>"\')\]]+'),
    re.compile(r'\b[a-z]+[A-Z]\w*|\b[A-Z][a-z0-9]+[A-Z]\w*'),
    re.compile(r'\b[A-Z][A-Z0-9_]*[0-9_][A-Z0-9_]*\b'),
]


def to_text(raw):
    if re.search(r'(?i)<(p|ul|table|h[1-6]|div)\b', raw):
        raw = TAG.sub(' ', BLOCK_END.sub('\n', raw))
        return html.unescape(raw)
    raw = re.sub(r'(?m)^\s{0,3}(#{1,6}|[-*+]|\d+[.)]|>)\s+', '', raw)
    raw = re.sub(r'\[([^\]]*)\]\(([^)]*)\)', r'\1 \2', raw)
    return raw.replace('|', '\n').replace('**', '')


def norm(t):
    return re.sub(r'[\W_]+', '', t.lower())


def sentences(text, min_chars):
    out = []
    for line in text.split('\n'):
        for s in re.split(r'(?<=[.!?。])\s+(?=\S)', line.strip()):
            s = s.strip(' -*·•\t')
            if len(norm(s)) >= min_chars:
                out.append(s)
    return list(dict.fromkeys(out))


def keys_of(raw):
    found = []
    for rx in KEY:
        for m in rx.finditer(raw):
            k = (m.group(1) if m.groups() else m.group(0)).strip()
            if len(norm(k)) >= 3:
                found.append(k)
    return list(dict.fromkeys(found))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('old')
    ap.add_argument('new')
    ap.add_argument('--min-chars', type=int, default=6)
    ap.add_argument('--reworded', action='store_true', help='고쳐 쓴 문장도 출력')
    a = ap.parse_args()
    old_raw, new_raw = open(a.old, encoding='utf-8').read(), open(a.new, encoding='utf-8').read()
    new_text = to_text(new_raw) + '\n' + '\n'.join(re.findall(r'href="([^"]+)"', new_raw))
    new_n = norm(new_text)

    def has_word(w):  # 조사·어미가 붙거나 빠져도 찾는다(데이터 / 데이터는)
        return norm(w) in new_n or (len(w) >= 3 and norm(w[:-1]) in new_n)
    missing, reworded = [], []
    for s in sentences(to_text(old_raw), a.min_chars):
        if norm(s) in new_n:
            continue
        ks = [k for k in keys_of(s) if norm(k) not in new_n]
        words = re.findall(r'\w{2,}', s.lower())
        cover = sum(has_word(w) for w in words) / len(words) if words else 0
        (reworded if not ks and cover >= 0.8 else missing).append((s, ks, cover))
    lost_keys = [k for k in keys_of(old_raw) if norm(k) not in new_n and not any(k in s for s, _, _ in missing)]
    lost_links = [u for u in re.findall(r'href="([^"]+)"', old_raw) if u not in new_raw]
    lost_media = [m for m in re.findall(r'data-id="([^"]+)"', old_raw) if m not in new_raw]
    for s, ks, cover in missing:
        print(f'빠짐: {s}' + (f'  [없는 구절: {", ".join(ks)}]' if ks else f'  [낱말 {cover:.0%}]'))
    for k in lost_keys:
        print(f'빠진 구절: {k}')
    for u in lost_links:
        print(f'빠진 링크: {u}')
    for m in lost_media:
        print(f'빠진 미디어: {m}')
    if a.reworded:
        for s, _, cover in reworded:
            print(f'고쳐 씀(확인): {s}  [낱말 {cover:.0%}]')
    n = len(missing) + len(lost_keys) + len(lost_links) + len(lost_media)
    print(f'== 옛 문장 {len(sentences(to_text(old_raw), a.min_chars))} · 빠짐 {len(missing)} · 고쳐 씀 {len(reworded)} · '
          f'빠진 구절 {len(lost_keys)} · 링크 {len(lost_links)} · 미디어 {len(lost_media)}')
    sys.exit(1 if n else 0)


if __name__ == '__main__':
    main()
