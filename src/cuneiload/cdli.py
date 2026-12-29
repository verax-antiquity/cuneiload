"""CDLI (cdli.earth): the public bulk copy of its transliterations and catalogue. Items: a tablet number ("P270838"), a language ("akk", "sux", ...) or "all".

CDLI writes in ASCII (sz, s, , t, , e2) and marks word-signs with _underscores_. Both are turned into the notation Oracc uses, so that one
search works on both: sz -> š, e2 -> e₂, _lugal_ -> LUGAL, {disz} before a name -> {m}. CDLI's own lines are kept, unchanged, in texts.raw.
What the reader could not make sense of is counted and listed by `not_understood`, never dropped in silence."""
import csv, hashlib, json, os, re, sys
import pandas as pd
from . import core, schema

SOURCE = NAME = "cdli"
ABOUT = "Cuneiform Digital Library Initiative: transliterations and catalogue, all periods; no dictionary words"
BASE_URL = "https://media.githubusercontent.com/media/cdli-gh/data/master/"
ATF, CAT = "cdliatf_unblocked.atf", "cdli_cat.csv"
LICENCE = "May be freely copied, aggregated and re-used according to common and fair academic practice; mention CDLI and https://cdli.earth"
NOTES = "CDLI's bulk copy on GitHub; its README gives August 2022 as the last update. Sign types follow CDLI's own _marks_; in Sumerian texts word-signs are not marked, and _underscores_ there sometimes mean Akkadian words instead."
CAT_MAP = {"designation": "designation", "language": "language", "period": "period", "genre": "genre", "subgenre": "subgenre", "provenience": "provenience", "dates_referenced": "date_of_origin"}
_TEXT, _LINE = re.compile(r"&([PQXS]\d+)\s*=?\s*(.*)"), re.compile(r"(\S+?)\.(?:\s+(.*)|$)|(\d+['’]?(?:\.[a-z]\d*)*)(?:\s*\.|\s)\s*(.*)")      # "2.b1. text"; a few lack the stop or the space
_SIGN = re.compile(r"\((?:\||[A-ZŠ])")
_CASE = re.compile(r"\)(?:[a-z]\d*(?=\s|$))?")                              # (EN~a TI)a: the letter names a sub-case, not a sign
_VALUE = re.compile(r"[^\W\d_]?[^\s\-.+:{}\[\]#?!*<>_|()⌈⌉⸢⸣˹˺=;%]*")
_NUM = re.compile(r"(?:n|N|x|\d+(?:/\d+)?)\([a-zšN][^()]*\)|\d+(?:/\d+)?(?![^\s\-.{}\[\]#?!*<>_+:])")
_LISTS = r"(?:M|ZATU|LAK|ABZ|BAU|REC|RSP|KWU|HZL|ELLES)(?=\d{2})"      # sign lists: M297 is a catalogue number, not a sign with an index
_SHIFT = {"a": "akk", "n": "akk", "s": "sux", "e": "sux", "es": "sux"}
_MARK1, _MARK2 = re.compile(r"(\d)([#?!*]+)(\([a-zN][^()\s]*\))"), re.compile(r"(\d\([a-zN][^()\s#?!*]*)([#?!*]+)\)")
_SUB = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_SIDES = {"obverse": "o", "reverse": "r", "left": "l.e.", "right": "r.e.", "top": "t.e.", "bottom": "b.e."}


def folder(cache): return os.path.join(cache, "cdli")
LANGS = {"akk": "Akkadian", "sux": "Sumerian", "qpc": "proto-cuneiform", "qeb": "Eblaite", "elx": "Elamite", "peo": "Old Persian"}      # as marked in the transliteration
def available(): return ["all"] + list(LANGS)      # and any tablet number, e.g. P270838
def cached(cache=core.DEFAULT_CACHE): return _Any() if all(os.path.exists(os.path.join(folder(cache), f)) for f in (ATF, CAT)) else []


class _Any(list):
    """The bulk copy holds every tablet: "all" is listed, and any number may be asked for."""
    def __init__(self): super().__init__(available())
    def __contains__(self, x): return x in available() or bool(re.fullmatch(r"[PQXS]\d+", x))


def fetch(item, cache=core.DEFAULT_CACHE):
    for f in (ATF, CAT):
        p = os.path.join(folder(cache), f)
        if not os.path.exists(p): core.fetch(BASE_URL + f, p)
    return folder(cache)


# ---------- one word ----------
def number(v):
    """2(asz) -> 2(aš). Names of number signs keep their digits: 1(N01)."""
    return v if "(N" in v else letters(v).replace("ʾ", "'")          # 3(geš'): the stroke belongs to the unit's name


def letters(v, upper=False):
    """CDLI's ASCII letters in Oracc's notation: szu2 -> šu₂."""
    for a, b in (("sz", "š"), ("SZ", "Š"), ("s,", "ṣ"), ("S,", "Ṣ"), ("t,", "ṭ"), ("h,", "ḫ"), ("H,", "Ḫ"), ("T,", "Ṭ"), ("s'", "ś"), ("S'", "Ś"), ("'", "ʾ")): v = v.replace(a, b)
    v = re.sub(r"\d*\(N\d+\)|" + _LISTS + r"\d+|(?<=[^\W\d_])\d+", lambda m: m[0] if not m[0].isdigit() else m[0].translate(_SUB), v)
    if v.startswith("|"): v = re.sub(r"(?<=[\w)₀-₉])x(?=[\w(])", "×", v)
    v = re.sub(r"(?<=[^\W\d_])x$", "ₓ", v) if len(v) > 1 and not v.startswith("|") else v
    return v.upper() if upper else v


def parse_line(text, main=None):
    """One line's words: [(form, damage, signs, language shift)], and the pieces not understood. signs: [(value, type, damage, flags, None)]."""
    text = re.sub(r"\(\$.*?\$\)|\(#.*?#\)", " ", text.replace("\xa0", " ").replace("…", "...").replace("\u2028", " ").replace("–", "-")); text = _MARK2.sub(r"\1)\2", _MARK1.sub(r"\1\3\2", text)); words, odd = [], ["_"] if text.count("_") % 2 else []      # an unpaired _ : which words are word-signs is then a guess
    miss = half = logo = doubt = False; det = omit = gloss = None; lang = None; i, n = 0, len(text); signs, form, sep = [], "", ""

    def close():
        nonlocal signs, form, sep
        if signs: words.append((form, _worst(signs), [tuple(x) for x in signs], lang))
        signs, form, sep = [], "", ""

    def add(v, kind):
        nonlocal form, sep
        both = sep in "-." and sep and signs and signs[-1][1] == kind == "logogram"; form += ("." if both else sep) + v; sep = ""
        signs.append([v, det if det and kind != "unknown" else kind, "missing" if miss else "damaged" if half else "none", (omit or "") + ("(" if doubt else ""), None])

    while i < n:
        c = text[i]
        if c.isspace(): close(); i += 1
        elif c == "_": logo = not logo; i += 1
        elif c == "[" and signs and text[i - 1].isalnum() and _SIGN.match(text, i + 1): i = _shut(text, i + 1); i += text[i:i + 1] == "]"      # kux[(DU)]
        elif c == "[": miss = True; i += 1
        elif c == "]": miss = False; i += 1
        elif c in "⌈⸢˹": half = True; i += 1
        elif c in "⌉⸣˺": half = False; i += 1
        elif text.startswith("<<", i): omit = "<<"; i += 2
        elif text.startswith(">>", i): omit = None; i += 2
        elif c == "<" and text[i + 1:i + 2] == "(" and signs: close(); omit = "<"; i += 1      # MIN<(gloss)>
        elif c == "<": omit = "<"; i += 1
        elif c == ">": omit = None; i += 1
        elif text.startswith("{{", i): close(); gloss = (lang,); i += 2                       # {{a gloss}}: words of its own
        elif gloss and text.startswith("}}", i): close(); lang, = gloss; gloss = None; i += 2
        elif c == "{":
            m = re.match(r"\{(\+?)", text[i:]); form += sep + "{"; sep = ""; det = "phonetic complement" if m[1] else "determinative"; i += len(m[0])
        elif c == "}": form += "}"; det = None; i += 1; sep = ""
        elif c == "#":
            if signs and signs[-1][2] == "none": signs[-1][2] = "damaged"
            i += 1
            if signs and _SIGN.match(text, i): i = _shut(text, i)
        elif c in "?!*":
            if signs: signs[-1][3] += c
            i += 1
            if c == "!" and text[i:i + 1] == "(": i = _shut(text, i)                       # sza!(TA): read ša, written TA
            elif text[i:i + 1] == "(" and signs and _SIGN.match(text, i): i = _shut(text, i)
        elif c in "-.+:" and not text.startswith("...", i): sep = c; i += 1
        elif text.startswith("...", i): i += len(re.match(r"\.+", text[i:])[0]); add("x", "unknown"); signs[-1][3] = "..." + signs[-1][3]
        elif c == "%" and (m := re.match(r"%(\w+)", text[i:])): close(); lang = _SHIFT.get(m[1], m[1]); i += len(m[0])
        elif m := _NUM.match(text, i): add("m", "determinative") if det and m[0] == "1(disz)" else add(number(m[0]), "number"); i = m.end()
        elif c == "|" and (e := text.find("|", i + 1)) > 0:
            x = text[i:e + 1]; before = miss; miss = miss or "[" in x or "]" in x; add(letters(re.sub(r"[#?!*\[\]]", "", x)), "logogram")
            if "#" in x and not miss: signs[-1][2] = "damaged"
            miss = before if x.count("[") == x.count("]") else x.rfind("[") > x.rfind("]"); i = e + 1; i = _shut(text, i) if text[i:i + 1] == "(" else i
        elif c in ",;=&/\\~^\"|": close(); i += 1                                           # dividers between entries
        elif c == "(": doubt = True; i += 1                                               # (x): a sign that may not be there
        elif c == ")": doubt = False; i += len(_CASE.match(text, i)[0])
        elif m := _VALUE.match(text, i):
            v = m[0]
            if not v: odd.append(c); i += 1; continue
            i += len(v); body = re.sub(r"[@~].*", "", v)
            if text[i:i + 1] == "(": i = _shut(text, i)                                    # ku6(HA): the sign is named in brackets
            if body in ("x", "X", "N") or body == "n" and main != "peo" or not body: add("x" if body else v, "unknown")
            elif det and body.lower() == "disz": add("m", "determinative")
            elif det and body in ("d", "f", "m"): add(v, "determinative")                      # {d} stays small inside a word-sign, as in Oracc
            elif logo or body[:1].isupper(): add(letters(v, True) if logo else letters(v), "logogram")
            else: add(letters(v), "syllabic")
    close(); return words, odd


def _shut(t, i):
    """Past the bracket that closes the one at i."""
    d = 0
    for j in range(i, len(t)):
        d += (t[j] == "(") - (t[j] == ")")
        if not d: return j + 1
    return len(t)


def _worst(signs): d = {s[2] for s in signs}; return "missing" if "missing" in d else "damaged" if "damaged" in d else "none"


# ---------- one text ----------
_LANG = re.compile(r"#atf\s*[:=]?\s*l?ang\s*=?\s*(\w+)")


def _language(lines):
    """The first language named, near the top."""
    return next((m[1] for l in lines[:6] if (m := _LANG.match(l))), None)


def parse_text(tid, lines):
    """Rows for words and signs, the text's language, and the lines not understood."""
    key = [SOURCE, SOURCE, tid]; words, signs, odd = [], [], []; lang = _language(lines); thing = side = col = ""
    for l in lines:
        l = l.strip()
        if not l or l[0] == "&": continue
        if l[0] == "#": pass
        elif l[0] == "@":
            m = re.match(r"@(\w+)\s*(.*)", l); k = m[1] if m else ""
            if k == "column": col = m[2].strip()
            elif k in _SIDES: side, col = _SIDES[k], ""
            elif k in ("tablet", "envelope", "bulla", "fragment", "object", "seal"): thing, side, col = ("" if k == "tablet" else f"{k} {m[2]}".strip()), "", ""
            elif k in ("surface", "face", "edge"): side, col = f"{k} {m[2]}".strip(), ""
        elif l[0] in "$" or l[:2] in (">>", "||", "|="): continue
        elif m := _LINE.match(l):
            W, bad = parse_line(m[2] or m[4] or "", lang); lab = " ".join(x for x in (thing, side, col, m[1] or m[3]) if x)
            if bad: odd.append((tid, l, "".join(bad)))
            for pos, (f, d, S, shift) in enumerate(W):
                wi = len(words); words.append(key + [wi, None, lab, pos, f, shift or lang, d]); signs.extend(key + [wi, si, *s] for si, s in enumerate(S))
        else: odd.append((tid, l, "line"))
    return words, signs, lang, odd


# ---------- the bulk files ----------
def _fingerprint(path):
    with open(path, "rb") as f: return "sha256:" + hashlib.file_digest(f, "sha256").hexdigest()[:16]


def _twice(path):
    """Numbers that occur more than once, and which copy to take: the one with most words. {number: (copy, copies)}"""
    seen = {}
    for tid, lines in _heads(path): seen.setdefault(tid, []).append(lines)
    return {t: (n.index(max(n)), len(n)) for t, n in seen.items() if len(n) > 1}


def _heads(path):
    cur, n = None, 0
    with open(path, encoding="utf-8", errors="replace") as f:
        for l in f:
            if l[0] == "&":
                if cur: yield cur, n
                m = _TEXT.match(l); cur, n = m[1] if m else None, 0
            elif l[0] not in "#$@>|\n": n += len(l.split()) - 1
    if cur: yield cur, n


def _blocks(path, want):
    cur, rows = None, []
    with open(path, encoding="utf-8", errors="replace") as f:
        for l in f:
            if l[0] == "&":
                if cur: yield cur, rows
                m = _TEXT.match(l); cur, rows = (m[1] if m and (want is None or m[1] in want) else None), []
            if cur: rows.append(l.rstrip("\n"))
    if cur: yield cur, rows


PART = 5000                                       # texts in a saved piece


def files(item, cache=core.DEFAULT_CACHE): return [os.path.join(folder(cache), f) for f in (ATF, CAT)]


def _catalogue(path):
    """{tablet: its filled catalogue cells, as JSON}"""
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
    with open(path, encoding="utf-8", errors="replace", newline="") as f: return {"P" + (r.get("id_text") or "").strip().zfill(6): json.dumps({k: v for k, v in r.items() if k and v}, ensure_ascii=False) for r in csv.DictReader(f)}


def _tables(texts, words, signs, about):
    T = []
    for tid, t, cat in texts:
        c = json.loads(cat) if cat else None; raw = t.pop("raw") | ({"catalogue": c} if c else {})
        T.append({"source": SOURCE, "project": SOURCE, "text_id": tid, "cdli_id": tid if tid[0] == "P" else None, "url": f"https://cdli.earth/{tid}"} | t | {v: (c or {}).get(k) or t.get(v) for k, v in CAT_MAP.items()} | {"raw": json.dumps(raw, ensure_ascii=False)})
    return {"texts": pd.DataFrame(T).reindex(columns=schema.TEXTS), "words": pd.DataFrame(words, columns=schema.WORDS), "lemmas": schema.empty("lemmas"), "signs": pd.DataFrame(signs, columns=schema.SIGNS), "sources": pd.DataFrame([about])[schema.SOURCES]}


def parts(cache=core.DEFAULT_CACHE):
    """All of CDLI, a piece at a time, with each text's language as marked in the transliteration. Tablets only in the catalogue come last."""
    atf, cat = files(None, cache); C = _catalogue(cat); twice = _twice(atf); at, seen, texts, words, signs, tags = {}, set(), [], [], [], []
    about = {"source": SOURCE, "project": SOURCE, "snapshot": _fingerprint(atf), "licence": LICENCE, "licence_url": "https://cdli.earth/terms-of-use", "url": "https://github.com/cdli-gh/data", "notes": NOTES} | {f"records_{x}": x in ("signs", "sign_types", "damage") for x in schema.CAN_RECORD}
    def out(): return _tables(texts, words, signs, about), pd.DataFrame(tags, columns=["text_id", "marked"], dtype="str")
    for tid, lines in _blocks(atf, None):
        if tid in twice:                          # 50 or so numbers occur twice: the longer copy is kept
            at[tid] = at.get(tid, -1) + 1
            if at[tid] != twice[tid][0]: continue
        seen.add(tid); w, s, lang, _ = parse_text(tid, lines); words += w; signs += s; tags.append((tid, lang))
        texts.append((tid, {"designation": _TEXT.match(lines[0])[2].strip() or None, "language": LANGS.get(lang, lang), "has_edition": bool(w), "raw": {"atf": "\n".join(lines)}}, C.pop(tid, None)))
        if len(texts) == PART: yield out(); texts, words, signs, tags = [], [], [], []
    for tid in list(C):
        if tid in seen: continue
        texts.append((tid, {"has_edition": False, "raw": {}}, C.pop(tid))); tags.append((tid, None))
        if len(texts) == 10 * PART: yield out(); texts, words, signs, tags = [], [], [], []
    if texts: yield out()


def select(tags, items):
    """The tablets the items stand for; None for all."""
    if "all" in items: return None
    langs = set(items) & set(LANGS); want = set(items) - langs; lost = want - set(tags.text_id)
    if lost: raise ValueError(f"not in CDLI's bulk copy: {sorted(lost)[:5]}")
    return want | set(tags.text_id[tags.marked.isin(langs)])


def not_understood(items=("all",), cache=core.DEFAULT_CACHE):
    """[(tablet, line, what)] for every line the reader could not fully read."""
    want = None if "all" in items else set(items); atf = os.path.join(folder(cache), ATF)
    return [(t, "", f"the number occurs {n} times; only copy {k + 1} is loaded") for t, (k, n) in _twice(atf).items() if want is None or t in want] + [x for tid, lines in _blocks(atf, want) for x in parse_text(tid, lines)[3]]
