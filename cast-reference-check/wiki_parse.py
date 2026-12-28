"""위키백과 원문(wikitext)에서 드라마 출연 목록과 작품 정보를 읽는 함수 모음."""
import re

HEADING = re.compile(r"^(=+)\s*(.*?)\s*\1[ \t]*$", re.M)


def clean(s):
    """링크·각주·틀·태그를 걷어 내고 화면에 보이는 글자만 남긴다."""
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    s = re.sub(r"<ref[^>]*/>", "", s)
    s = re.sub(r"<ref.*?</ref>", "", s, flags=re.S)
    s = re.sub(r"<br\s*/?>", " ", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"\[\[(?:파일|File|그림):[^\]]*\]\]", "", s)
    s = re.sub(r"\[\[[^\]|]*\|([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"\[\[([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    s = s.replace("'''", "").replace("''", "").replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", s).strip()


def first_link(s):
    m = re.search(r"\[\[([^\]|#]+)", s)
    return m[1].strip() if m else ""


def sections(text):
    """(제목, 본문) 목록. 본문은 같은 수준이거나 더 높은 다음 제목 앞까지다."""
    hs = list(HEADING.finditer(text))
    out = []
    for i, h in enumerate(hs):
        end = len(text)
        for n in hs[i + 1:]:
            if len(n[1]) <= len(h[1]):
                end = n.start()
                break
        out.append((clean(h[2]), text[h.end():end]))
    return out


def parse_table(block):
    """rowspan·colspan을 풀어 표를 줄마다 {열 이름: 원문 칸}으로 돌려준다."""
    rows, cur = [], []
    for line in block.split("\n"):
        line = line.strip()
        if line.startswith("{|") or line.startswith("|+"):
            continue
        if line.startswith("|-") or line.startswith("|}"):
            if cur:
                rows.append(cur)
            cur = []
        elif line[:1] in "|!" and line:
            head = line[0] == "!"
            for part in re.split(r"\|\||!!" if head else r"\|\|", line[1:]):
                attr = ""
                # [[링크|표시]] 안의 | 는 속성 구분자가 아니다
                m = re.match(r"([^\[\]{}|]*?=[^\[\]{}|]*)\|(?!\|)(.*)$", part, re.S)
                if m:
                    attr, part = m[1], m[2]
                span = lambda k: int((re.search(k + r'\s*=\s*"?\s*(\d+)', attr) or [0, 1])[1])
                cur.append([head, part.strip(), span("rowspan"), span("colspan")])
        elif cur and line:
            cur[-1][1] += " " + line
    if cur:
        rows.append(cur)

    header, result, carry = None, [], {}
    for cells in rows:
        full, col, queue = {}, 0, list(cells)
        while queue or col in carry:
            if col in carry:
                val, left = carry[col]
                full[col] = val
                if left > 1:
                    carry[col] = (val, left - 1)
                else:
                    del carry[col]
                col += 1
                continue
            _, val, rs, cs = queue.pop(0)
            for _ in range(cs):
                full[col] = val
                if rs > 1:
                    carry[col] = (val, rs - 1)
                col += 1
        if header is None:
            if all(c[0] for c in cells) and len(cells) > 2:
                header = {i: clean(v) for i, v in full.items()}
            continue
        result.append({header.get(i, f"열{i}"): v for i, v in full.items()})
    return result


def pick(row, *keys):
    for x in keys:
        for k in row:
            if x in k:
                return row[k]
    return ""


def year_of(s):
    m = re.search(r"(19|20)\d\d", s)
    return m[0] if m else ""


def parse_dramas(text):
    """배우 문서에서 드라마 출연 목록을 뽑는다."""
    out = []
    for title, body in sections(text):
        if not re.search(r"드라마|텔레비전 시리즈|웹 ?시리즈|시트콤", title):
            continue
        tables = re.findall(r"\{\|.*?\n\|\}", body, re.S)
        for tb in tables:
            for r in parse_table(tb):
                raw = pick(r, "제목", "작품")
                name = clean(raw)
                if name:
                    out.append(dict(title=name.strip("《》"), link=first_link(raw), year=year_of(clean(pick(r, "연도", "년도", "날짜", "방영", "기간"))),
                                    channel=clean(pick(r, "방송", "채널", "플랫폼")), role=clean(pick(r, "역할", "배역")),
                                    note=" ".join(x for x in (clean(pick(r, "비고", "참고", "주석")), "방송예정" if "예정" in " ".join(r.values()) else "") if x)))
        # 표가 있으면 표 밖의 글머리는 출연 목록이 아니라 설명이다(유아인 '스페셜 방송')
        for line in [] if tables else re.findall(r"^\*+\s*(.+)$", body, re.M):
            m = re.search(r"《(.+?)》", line)
            if not m:
                continue
            before, after = clean(line[:m.start()]), clean(line[m.end():])
            role = re.sub(r"\s*역(?:\s*\(.*\))?\s*$", "", re.sub(r"^[\s.…\-–:]+", "", after))
            out.append(dict(title=clean(m[1]), link=first_link(m[1]), year=year_of(before),
                            channel=re.sub(r"^[\d년~\s]+", "", before), role=role, note="특별출연" if "특별출연" in after else ""))
    seen, uniq = set(), []
    for d in out:
        k = (d["title"], d["year"], d["role"])
        if k not in seen:
            seen.add(k)
            uniq.append(d)
    return uniq


def infobox(text, *keys):
    """정보 상자에서 여러 이름 가운데 처음 값이 있는 칸의 원문을 돌려준다."""
    for k in keys:
        m = re.search(r"^\s*\|\s*" + k + r"\s*=[ \t]*(.*(?:\n(?!\s*\||\}\}).*)*)", text, re.M)
        if m and clean(m[1]):
            return m[1]
    return ""


def names(raw):
    """'정지인, 박상훈' 같은 칸을 이름 목록으로 나눈다."""
    raw = re.sub(r"<br\s*/?>", ",", raw)
    parts = re.split(r"[,、·/\n]|\s외\b", clean(re.sub(r"\n\*?", ",", raw)))
    parts = [re.sub(r"\(.*?\)", "", p).strip() for p in parts]
    return [p for p in parts if re.fullmatch(r"[가-힣A-Za-z. ]{2,20}", p)]


def parse_cast(text):
    """드라마 문서의 등장인물 구역에서 {배우: {role, link}}를 뽑는다. link는 동명이인 구분에 쓴다."""
    out = {}
    for title, body in sections(text):
        if not re.search(r"등장 ?인물|출연진?$|출연자|캐스팅", title):
            continue
        for line in re.findall(r"^\*+\s*(.+)$", body, re.M):
            m = re.match(r"\s*('{2,3})?(\[\[[^\]]+\]\]|[가-힣]{2,4})('{2,3})?\s*(?:\([^)]*\)\s*)?(?::|：|…|\.{2,}|-|–)\s*(.+)", line)
            if not m:
                continue
            actor = clean(m[2])
            role = re.split(r"\s역\b", clean(m[4]))[0]
            if re.fullmatch(r"[가-힣A-Za-z. ]{2,20}", actor):
                out.setdefault(actor, dict(role=role[:40], link=first_link(m[2])))
    return out
