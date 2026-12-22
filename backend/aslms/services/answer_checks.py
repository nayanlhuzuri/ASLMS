"""The sentence checks of every local-model answer (design `research-index`, decisions 23 to 29). Pure: no database,
no network, no model; standard library and `aslms.services` rule modules only (a unit test checks it).

`check(answer, sources)` takes the answer after `check_citations` (valid `[Sn]` markers only) and, for each source
number, the exact text given to the model (header and text). Every sentence is split by `split_sentences`; a sentence
is removed when it states a fact without a valid marker (decision 26), or when a quote, a date, a number, a case
number or citation, a name or an outcome word in it is not in the text of the sources it cites (decisions 25 and 27).
The answer is withheld when its first sentence is removed, when more than half are removed, or when no cited sentence
remains (decision 28); a summary passes `withhold_first=False` (design `summaries-no-court-wait-followups`, open
question 1, the owner's answer (b)) and its first sentence is removed like any other. Negation is not checked; rules
cannot catch a wrong reading of correctly quoted text.

With `supplement=n` (summaries and precedent notes, design `summaries-no-court-wait-followups`, decision 8), a sentence that cites at
least one source and would be removed for a quote, a date, a number, a case number or a name is checked again with
the lowest single source, else the lowest pair (when `n` is 2), among those given, that together with its own sources
holds every one of them; its outcome words are still checked against its own cited sources only. An uncited sentence
and an outcome word are never supplemented. The added labels are placed after the sentence's own marks and recorded
in `Checked.added`."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field

from aslms.services import answer_check_rules as K

LEAD_CHARS = " \t\"“'‘("

# ------------------------------------------------------------------------------------------------ sentences


@dataclass(frozen=True)
class Sentence:
    text: str
    start: int
    end: int


def _token_before(text: str, start: int, i: int) -> str:
    j = i
    while j > start and not text[j - 1].isspace() and text[j - 1] not in "([":
        j -= 1
    return text[j:i].lstrip("\"“'‘")


def _no_end_at(text: str, start: int, i: int) -> bool:
    """A full stop at `i` that ends no sentence: after an abbreviation, an initial, or inside a dotted word."""
    word = _token_before(text, start, i)
    if not word:
        return False
    if (word + ".").lower() in K.ABBREVIATIONS:
        return True
    if len(word) == 1 and word.isalpha():
        return True  # an initial: "A. K. Das"
    if "." in word and all(p.isalpha() for p in word.split(".") if p):
        return True  # "W.P", "Crl.A", "i.e"
    return False


def split_sentences(text: str) -> list[Sentence]:
    """Decision 24: split at `.`, `?` or `!` followed by whitespace and an upper-case letter, a digit, a quote or the
    end, or at a line break; never after an abbreviation or an initial, inside a dotted case number or inside
    brackets. `[Sn]` markers right after a sentence end belong to that sentence."""
    out: list[Sentence] = []
    n = len(text)
    start = 0
    depth = 0
    i = 0

    def emit(a: int, b: int) -> None:
        seg = text[a:b]
        lead = len(seg) - len(seg.lstrip())
        trail = len(seg.rstrip())
        if seg.strip():
            out.append(Sentence(seg.strip(), a + lead, a + trail))

    while i < n:
        ch = text[i]
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        elif ch == "\n":
            emit(start, i)
            start = i + 1
            depth = 0
        elif ch in ".?!" and depth == 0:
            if ch == "." and _no_end_at(text, start, i):
                i += 1
                continue
            j = i + 1
            while j < n and text[j] in "\"”’'":
                j += 1
            m = K.MARKERS_AT.match(text, j)
            if m and m.end() > j:
                j = m.end()
            if j >= n:
                emit(start, n)
                start = n
                i = n
                break
            if text[j].isspace():
                k = j
                while k < n and text[k] in " \t":
                    k += 1
                if (
                    k >= n
                    or text[k] == "\n"
                    or text[k].isupper()
                    or text[k].isdigit()
                    or text[k] in K.QUOTES_ANY
                ):
                    emit(start, j)
                    start = j
                    i = j
                    continue
        i += 1
    if start < n:
        emit(start, n)
    return out


# ------------------------------------------------------------------------------------------------ placing marks

_CLOSING = ".?!\"”’'"
_QUOTE_CLOSE = "\"”’'"


def _mark_at(sentence: str) -> int:
    """Where a sentence's marks go: just before its closing punctuation (`.`, `?`, `!`), or right after its closing
    quotes when the sentence ends inside a quotation, so a quote is never cut by a mark; at its end when it has
    none."""
    end = len(sentence)
    i = end
    while i > 0 and sentence[i - 1] in _CLOSING:
        i -= 1
    run = sentence[i:end]
    last_quote = max((k for k, c in enumerate(run) if c in _QUOTE_CLOSE), default=-1)
    return i + last_quote + 1 if last_quote >= 0 else i


def tidy_marks(text: str) -> tuple[str, int]:
    """Design `summaries-no-court-wait-followups`, decision 5 (pure): every group `K.MARKER_GROUP` reads (`[s2]`,
    `[S 2]`, `[S2, S3]`, `[S1; 3]`) rewritten as separate `[Sn]` marks, as `check_citations` would (numbers out of
    range are kept for it to remove and count); every other `K.MARKER_LIKE` bracket (`[S2-S3]`, `[S2 and S3]`,
    `[S2: p. 4]`), which no check can read, removed. Returns the text and the number of brackets removed."""
    removed = 0

    def fix(m: re.Match) -> str:
        nonlocal removed
        if K.MARKER_GROUP.fullmatch(m.group(0)):
            return "".join(dict.fromkeys(f"[S{int(x)}]" for x in re.findall(r"\d+", m.group(0))))
        removed += 1
        # row 329 review advisory 1: words of the sentence the model put inside the bracket (`not [S2 allowed]`) stay
        # in the sentence, so the check reads them; only the mark and its citation words go
        inner = re.sub(r"S\s*\d+", " ", m.group(0)[1:-1], flags=re.IGNORECASE)
        words = [w for w in re.findall(r"[A-Za-z][A-Za-z'’]*", inner) if w.lower() not in K.MARKER_WORDS]
        return f" {' '.join(words)} " if words else ""

    out = K.MARKER_LIKE.sub(fix, text or "")
    if removed:
        out = re.sub(r"[ \t]{2,}", " ", out)
        out = re.sub(r" +([.,;:])", r"\1", out).strip()
    return out, removed


def _own_mark(sentence: str, valid: set[str] | None) -> bool:
    return any(valid is None or f"S{int(x)}" in valid for x in K.MARKER.findall(sentence))


def place_markers(
    text: str, labels: Sequence[str], *, valid: Collection[str] | None = None
) -> tuple[str, int]:
    """Design `summaries-no-court-wait`, decision 8, and `summaries-no-court-wait-followups`, decision 5 (pure): the
    item's inline marks tidied first (`tidy_marks`); then the text split by `split_sentences`, and every sentence that
    carries no `[Sn]` mark of its own naming a label in `valid` (any label when `valid` is None) gets `[S..]` for each
    of `labels` (`S2` or `2`, in order, once each) placed by `_mark_at`. An own mark outside `valid` is left in place
    for `check_citations` to remove and count. Returns the text and the number of unreadable brackets removed."""
    tidy, removed = tidy_marks(text or "")
    marks = "".join(
        dict.fromkeys(
            f"[S{str(lab).strip().upper().removeprefix('S')}]" for lab in labels if str(lab).strip()
        )
    )
    if not marks or not tidy:
        return tidy, removed
    ok = None if valid is None else {str(v).strip().upper() for v in valid}
    out: list[str] = []
    pos = 0
    for s in split_sentences(tidy):
        out.append(tidy[pos : s.start])
        if _own_mark(s.text, ok):
            out.append(s.text)
        else:
            at = _mark_at(s.text)
            out.append(s.text[:at] + marks + s.text[at:])
        pos = s.end
    out.append(tidy[pos:])
    return "".join(out), removed


# ------------------------------------------------------------------------------------------------ normalising


def _norm_char(c: str) -> str:
    if c in '“”„"':
        return '"'
    if c in "‘’'`":
        return "'"
    if c in "–—‐‑":
        return "-"
    return c


def normalise(text: str) -> tuple[str, list[int]]:
    """Decision 25's only normalisation: whitespace runs as one space, curly quotes and apostrophes as straight ones,
    en and em dashes as hyphens. Returns the text and, for each of its characters, the original offset."""
    out: list[str] = []
    idx: list[int] = []
    space = False
    for pos, c in enumerate(text):
        if c.isspace():
            if not space and out:
                out.append(" ")
                idx.append(pos)
            space = True
            continue
        space = False
        out.append(_norm_char(c))
        idx.append(pos)
    while out and out[-1] == " ":
        out.pop()
        idx.pop()
    return "".join(out), idx


def compact(text: str) -> str:
    """Case numbers and citations compared as `ix_cases_case_no_compact` compacts them (upper case, no spaces), with
    `No.`, full stops and slashes dropped and ` of ` read as a separator, so `W.P.(C) No. 7013 of 2024`,
    `WP(C) 7013/2024` and `WP(C)/7013/2024` compare equal."""
    t = re.sub(r"\s+of\s+", "/", text, flags=re.I)
    t = re.sub(r"(?<![A-Za-z])Nos?\.?\s*(?=\d)", "", t, flags=re.I)
    return re.sub(r"[\s./]+", "", t).upper()


def contains_compact(needle: str, hay: str) -> bool:
    """`needle` inside `hay` (both compacted), never as part of a longer number (`4SCC1` is not in `4SCC12`)."""
    if not needle:
        return True
    start = 0
    while True:
        at = hay.find(needle, start)
        if at < 0:
            return False
        before = hay[at - 1] if at > 0 else ""
        after = hay[at + len(needle)] if at + len(needle) < len(hay) else ""
        if not (needle[0].isdigit() and before.isdigit()) and not (needle[-1].isdigit() and after.isdigit()):
            return True
        start = at + 1


# ------------------------------------------------------------------------------------------------ token readers


def dates(text: str) -> set[tuple[int, int, int]]:
    """Every date written `12.03.2024`, `12/3/2024`, `12 March 2024`, `12th March, 2024` or `March 12, 2024`."""
    out: set[tuple[int, int, int]] = set()
    for m in K.DATE_NUMERIC.finditer(text):
        out.add((int(m.group("y")), int(m.group("m")), int(m.group("d"))))
    for rx in (K.DATE_DMY_WORDS, K.DATE_MDY_WORDS):
        for m in rx.finditer(text):
            out.add((int(m.group("y")), K.MONTHS[m.group("mon").lower().rstrip(".")], int(m.group("d"))))
    return {d for d in out if 1 <= d[1] <= 12 and 1 <= d[2] <= 31}


def _spans(rx: re.Pattern, text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in rx.finditer(text)]


def _inside(pos: int, spans: list[tuple[int, int]]) -> bool:
    return any(a <= pos < b for a, b in spans)


def case_numbers(text: str) -> list[str]:
    out = [compact(m.group(0)) for m in K.CASE_NO_RE.finditer(text)]
    out += [m.group(0).upper() for m in K.CNR_RE.finditer(text)]
    for rx in K.REPORTERS:
        out += [compact(m.group(0)) for m in rx.finditer(text)]
    return out


def numbers(text: str) -> list[int | float]:
    """Numbers of two or more digits and numbers with a unit, outside dates, case numbers and citations."""
    skip = (
        _spans(K.DATE_NUMERIC, text)
        + _spans(K.DATE_DMY_WORDS, text)
        + _spans(K.DATE_MDY_WORDS, text)
        + _spans(K.CASE_NO_RE, text)
        + _spans(K.CNR_RE, text)
        + [s for rx in K.REPORTERS for s in _spans(rx, text)]
    )
    out: list[int | float] = []
    taken: list[tuple[int, int]] = []
    for rx in (K.AMOUNT, K.NUMBER_UNIT, K.NUMBER):
        for m in rx.finditer(text):
            if _inside(m.start("n"), skip) or _inside(m.start("n"), taken):
                continue
            taken.append((m.start("n"), m.end("n")))
            raw = m.group("n").replace(",", "")
            try:
                out.append(float(raw) if "." in raw else int(raw))
            except ValueError:
                continue
    return out


def source_numbers(text: str) -> set[int | float]:
    """The numbers a source backs: every run of digits (commas removed) and the English words for 1 to 100."""
    out: set[int | float] = set()
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", text):
        raw = m.group(0).replace(",", "").rstrip(".")
        try:
            out.add(float(raw) if "." in raw else int(raw))
        except ValueError:
            continue
    for m in K.NUMBER_WORDS_RE.finditer(text):
        if m.group("w"):
            out.add(K.NUMBER_WORDS[m.group("w").lower()])
        else:
            out.add(K.NUMBER_WORDS[m.group("t").lower()] + K.NUMBER_WORDS[m.group("u").lower()])
    return out


def names(text: str) -> list[list[str]]:
    """Runs of two or more capitalised words with at least one word outside `NAME_STOP`: the non-stop words. The first
    word of the sentence is capitalised anyway, so it is left out of a run that starts the sentence."""
    out: list[list[str]] = []
    lead = len(text) - len(text.lstrip(LEAD_CHARS))
    for m in K.NAME_RUN.finditer(text):
        words = [w.strip(".'’-") for w in m.group(0).split()]
        words = [w for w in words if w]
        if len(words) < 2:
            continue
        if m.start() <= lead:
            words = words[1:]
        keep = [w for w in words if w.lower() not in K.NAME_STOP and len(w) > 1 and not w.isdigit()]
        if keep:
            out.append(keep)
    return out


def outcome_words(text: str) -> list[str]:
    return [re.sub(r"\s+", " ", m.group("w").lower()) for m in K.OUTCOME_RE.finditer(text)]


def _has_checkable(text: str) -> bool:
    return bool(dates(text) or numbers(text) or case_numbers(text) or names(text) or outcome_words(text))


# ------------------------------------------------------------------------------------------------ the check


@dataclass
class Checked:
    """The checked answer: the text kept (with the removal note), the removed sentences `(index, reason)`, why the
    whole answer was withheld (None, `first_sentence`, `majority`, `none_cited`), the matched quotes by source label as
    offsets in that source's text, and the counts for `model_info.checks`."""

    text: str
    removed: list[tuple[int, str]] = field(default_factory=list)
    withheld: str | None = None
    quotes: dict[str, list[tuple[int, int]]] = field(default_factory=dict)
    sentences: int = 0
    cited: set[int] = field(default_factory=set)
    added: dict[int, list[int]] = field(default_factory=dict)  # sentence index -> source numbers ASLMS added

    @property
    def counts(self) -> dict:
        by = Counter(r for _i, r in self.removed)
        return {
            "version": K.CHECKS_VERSION,
            "sentences": self.sentences,
            "kept": self.sentences - len(self.removed),
            "removed": {r: by.get(r, 0) for r in K.REASONS},
            "withheld": self.withheld,
        }


def _words(text: str) -> list[str]:
    return K.WORD.findall(text)


def _quote_ok(
    quote: str, cited: list[int], sources: dict[int, str], found: dict[str, list[tuple[int, int]]]
) -> bool:
    q, _ = normalise(quote)
    q = q.strip()
    for k in cited:
        norm, idx = normalise(sources[k])
        at = norm.find(q)
        if at >= 0:
            found.setdefault(f"S{k}", []).append((idx[at], idx[at + len(q) - 1] + 1))
            return True
    return False


def _reason(sentence: str, cited: list[int], sources: dict[int, str], rule_outcomes: dict[int, str | None],
            found: dict[str, list[tuple[int, int]]], outcome_from: list[int] | None = None) -> str | None:  # fmt: skip
    """The first reason the sentence fails on `cited`, or None. Outcome words are checked on `outcome_from` (default
    `cited`): a supplemented sentence's outcome stays on the model's own sources (decision 8)."""
    body = K.MARKER.sub(" ", sentence)
    joined = "\n".join(sources[k] for k in cited)
    for m in K.QUOTED.finditer(body):
        if len(_words(m.group(1))) >= K.QUOTE_MIN_WORDS and not _quote_ok(m.group(1), cited, sources, found):
            return "quote"
    src_dates = dates(joined)
    if any(d not in src_dates for d in dates(body)):
        return "date"
    src_nums = source_numbers(joined)
    if any(n not in src_nums for n in numbers(body)):
        return "number"
    src_compact = compact(joined)
    src_cnrs = {m.group(0).upper() for m in K.CNR_RE.finditer(joined)}
    for c in case_numbers(body):
        if not contains_compact(c, src_compact) and c not in src_cnrs:
            return "case_no"
    src_words = {w.lower() for w in re.findall(r"[A-Za-z0-9]+", joined)}
    for run in names(body):
        for w in run:
            parts = [p.lower() for p in re.findall(r"[A-Za-z0-9]+", w)]
            if any(p not in src_words for p in parts):
                return "name"
    return _outcome_reason(body, cited if outcome_from is None else outcome_from, sources, rule_outcomes)


def _outcome_reason(
    body: str, cited: list[int], sources: dict[int, str], rule_outcomes: dict[int, str | None]
) -> str | None:
    low = "\n".join(sources[k] for k in cited).lower()
    rules = {rule_outcomes.get(k) for k in cited} - {None}
    for word in outcome_words(body):
        forms = K.OUTCOME_WORDS.get(word, (word,))
        if any(f in low for f in forms):
            continue
        if K.RULE_OUTCOME.get(word) in rules:
            continue
        return "outcome"
    return None


# ------------------------------------------------------------------------------------------------ supplemented sources

SUPPLEMENTABLE = frozenset({"quote", "date", "number", "case_no", "name"})


@dataclass
class _Facts:
    """One source's facts, indexed once per check (design `summaries-no-court-wait-followups`, decision 8)."""

    dates: set[tuple[int, int, int]]
    nums: set[int | float]
    squashed: str
    cnrs: set[str]
    words: set[str]
    norm: str

    @classmethod
    def of(cls, text: str) -> _Facts:
        return cls(
            dates=dates(text),
            nums=source_numbers(text),
            squashed=compact(text),
            cnrs={m.group(0).upper() for m in K.CNR_RE.finditer(text)},
            words={w.lower() for w in re.findall(r"[A-Za-z0-9]+", text)},
            norm=normalise(text)[0],
        )

    def holds(self, fact: tuple[str, object]) -> bool:
        kind, value = fact
        if kind == "q":
            return str(value) in self.norm
        if kind == "d":
            return value in self.dates
        if kind == "n":
            return value in self.nums
        if kind == "c":
            return contains_compact(str(value), self.squashed) or value in self.cnrs
        return value in self.words


def _sentence_facts(body: str) -> list[tuple[str, object]]:
    """The quotes, dates, numbers, case numbers and name words a sentence states, as `_reason` reads them."""
    out: list[tuple[str, object]] = []
    for m in K.QUOTED.finditer(body):
        if len(_words(m.group(1))) >= K.QUOTE_MIN_WORDS:
            q = normalise(m.group(1))[0].strip()
            if q:
                out.append(("q", q))
    out += [("d", d) for d in dates(body)]
    out += [("n", n) for n in numbers(body)]
    out += [("c", c) for c in case_numbers(body)]
    for run in names(body):
        for w in run:
            out += [("w", p.lower()) for p in re.findall(r"[A-Za-z0-9]+", w)]
    return list(dict.fromkeys(out))


def _supplement_for(body: str, cited: list[int], index: dict[int, _Facts], limit: int) -> list[int] | None:
    """The lowest single source, else (with `limit` 2) the lowest pair, outside `cited`, that together with `cited`
    holds every fact of the sentence; None when none does."""
    facts = _sentence_facts(body)
    lacking = [f for f in facts if not any(index[k].holds(f) for k in cited)]
    if not lacking:
        return None
    want = set(range(len(lacking)))
    cover: list[tuple[int, set[int]]] = []
    for k in sorted(index):
        if k in cited:
            continue
        got = {i for i, f in enumerate(lacking) if index[k].holds(f)}
        if got == want:
            return [k]
        if got:
            cover.append((k, got))
    if limit < 2:
        return None
    for a in range(len(cover)):
        for b in range(a + 1, len(cover)):
            if cover[a][1] | cover[b][1] == want:
                return [cover[a][0], cover[b][0]]
    return None


def with_added(sentence: str, added: list[int]) -> str:
    """The sentence with `[Sn]` for each added source placed right after its own last mark (or at its mark place when
    it has none)."""
    marks = "".join(f"[S{k}]" for k in added)
    ends = [m.end() for m in K.MARKER.finditer(sentence)]
    at = ends[-1] if ends else _mark_at(sentence)
    return sentence[:at] + marks + sentence[at:]


def check(
    answer: str,
    sources: dict[int, str],
    *,
    rule_outcomes: dict[int, str | None] | None = None,
    supplement: int = 0,
    withhold_first: bool = True,
) -> Checked:
    """Decisions 23 to 28. `sources` maps each source number to the exact text the model was given (header included);
    `rule_outcomes` maps a court order's source number to its rule-read outcome (row 250), when it has one.
    `supplement` (summaries and precedent notes: at most `K.SUPPLEMENT_MAX`) and `withhold_first` (summaries: False)
    as the module says; the defaults are the Case Assistant's checks, unchanged."""
    rule_outcomes = rule_outcomes or {}
    sents = split_sentences(answer or "")
    out = Checked(text="", sentences=len(sents))
    kept: list[Sentence] = []
    index: dict[int, _Facts] | None = None
    for i, s in enumerate(sents):
        cited = [int(x) for x in K.MARKER.findall(s.text) if int(x) in sources]
        cited = list(dict.fromkeys(cited))
        body = K.MARKER.sub(" ", s.text)
        if not cited:
            quoted = any(len(_words(m.group(1))) >= K.QUOTE_MIN_WORDS for m in K.QUOTED.finditer(body))
            if quoted or _has_checkable(body) or len(_words(body)) > K.UNCITED_MAX_WORDS:
                out.removed.append((i, "uncited"))
                continue
            kept.append(s)
            continue
        found: dict[str, list[tuple[int, int]]] = {}
        reason = _reason(s.text, cited, sources, rule_outcomes, found)
        if reason in SUPPLEMENTABLE and supplement > 0:
            if index is None:
                index = {k: _Facts.of(t) for k, t in sources.items()}
            extra = (
                _supplement_for(body, cited, index, supplement)
                if _outcome_reason(body, cited, sources, rule_outcomes) is None
                else None
            )
            found = {}
            if (
                extra
                and _reason(s.text, cited + extra, sources, rule_outcomes, found, outcome_from=cited) is None
            ):
                out.added[i] = extra
                s = Sentence(with_added(s.text, extra), s.start, s.end)
                cited = cited + extra
                reason = None
            else:
                found = {}
        if reason is not None:
            out.removed.append((i, reason))
            continue
        for label, spans in found.items():
            out.quotes.setdefault(label, []).extend(spans)
        out.cited.update(cited)
        kept.append(s)
    removed_idx = {i for i, _r in out.removed}
    if withhold_first and sents and 0 in removed_idx:
        out.withheld = "first_sentence"
    elif len(out.removed) * 2 > len(sents):
        out.withheld = "majority"
    elif not out.cited:
        out.withheld = "none_cited"
    if out.withheld:
        out.quotes = {}
        return out
    parts: list[str] = []
    prev_end: int | None = None
    for s in kept:
        if prev_end is not None:
            parts.append("\n" if "\n" in answer[prev_end : s.start] else " ")
        parts.append(s.text)
        prev_end = s.end
    text = "".join(parts)
    if out.removed:
        n = len(out.removed)
        text += "\n" + K.REMOVED_NOTE.format(n=n, sentences="sentence" if n == 1 else "sentences")
    out.text = text
    return out


__all__ = [
    "Checked",
    "Sentence",
    "check",
    "compact",
    "dates",
    "normalise",
    "numbers",
    "place_markers",
    "split_sentences",
    "tidy_marks",
    "with_added",
]
