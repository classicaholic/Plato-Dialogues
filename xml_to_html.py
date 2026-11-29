#!/usr/bin/env python3
"""
GreekLit TEI P5 XML -> 인터랙티브 입체 HTML 일괄 변환기 (v11)
- 단일 XML 파일 또는 폴더 전체 일괄 변환 지원 (+ index.html 목차 생성)
- Perseus div 경계 rend="merge" 자동 병합 및 첫머리 중복 para-break 제거
- 1차/중첩 발화 따옴표 제거 (명도 대비 + 화자 표기 + 중첩 내·외부 inquit 정확 처리)
- ἔφη ὁ <명사>, ἦ δʼ ὅς, ὁ <고유명사> 동격 주어 삽입구 통합 처리 (줄바꿈 오류 수정)
- 영·한 대칭 범례 및 ALEXANDREIA Press Revision History 정리
- 표준 라이브러리만 사용 (추가 설치 불필요)
"""

import argparse
import html
import re
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter
import os
import urllib.parse
from datetime import date
from pathlib import Path

# ----------------------------------------------------------------------
# 사이트 공통 메타데이터 & Perseus 출처 설정
# ----------------------------------------------------------------------
SITE_TITLE = "Plato’s Dialogues"
SITE_SUBTITLE_PREFIX = "TLG 0059 · Πλάτωνος Ἅπαντα"
PERSEUS_SITE_URL = "https://www.perseus.tufts.edu/"
PERSEUS_REPO_BASE = "https://github.com/PerseusDL/canonical-greekLit"
PERSEUS_COMMIT_SHA = "6d7829caf172d43a109e89f918dfb18fbf48e3d1"
PERSEUS_COMMIT_SHORT = PERSEUS_COMMIT_SHA[:7]
PERSEUS_TLG_DIR = "data/tlg0059"
PERSEUS_FOLDER_PERMALINK = (
    f"{PERSEUS_REPO_BASE}/tree/{PERSEUS_COMMIT_SHA}/{PERSEUS_TLG_DIR}"
)
THIS_REPO_URL = "https://github.com/classicaholic/Plato-Dialogues/"
PERSEUS_FILE_ID_RE = re.compile(r"^(tlg0059\.(tlg\d+)\.perseus-grc\d+)")

# Apology (tlg002) 3개 변론 구분점 (스테파누스 절 번호 -> (anchor_id, 버튼 라벨, 본문 범위 표기))
APOLOGY_SPEECH_MILESTONES: dict[str, tuple[str, str, str]] = {
    "17a": ("speech-1", "Speech 1", "17a–35d"),
    "35e": ("speech-2", "Speech 2", "35e–38b"),
    "38c": ("speech-3", "Speech 3", "38c–42a"),
}

# 4열 목차 구성 (TLG 작품 번호 기준 고정 순서)
# 각 항목: (tlg_id, 표시 영문명, 병기 영문명 또는 None)
PLATO_CATALOGUE_SECTIONS: list[tuple[str, str, str, list[tuple[str, str, str | None]]]] = [
    (
        "early",
        "Early Dialogues",
        "초기 대화편",
        [
            ("tlg002", "Apology", None),
            ("tlg003", "Crito", None),
            ("tlg001", "Euthyphro", None),
            ("tlg027", "Ion", None),
            ("tlg019", "Laches", None),
            ("tlg025", "Hippias Major", "Greater Hippias"),
            ("tlg026", "Hippias Minor", "Lesser Hippias"),
            ("tlg021", "Euthydemus", None),
            ("tlg020", "Lysis", None),
            ("tlg018", "Charmides", None),
            ("tlg024", "Meno", None),
            ("tlg023", "Gorgias", None),
            ("tlg022", "Protagoras", None),
            ("tlg028", "Menexenus", None),
            ("tlg005", "Cratylus", None),
        ],
    ),
    (
        "middle",
        "Middle Dialogues",
        "중기 대화편",
        [
            ("tlg030", "Republic", None),
            ("tlg011", "Symposion", "Symposium"),
            ("tlg004", "Phaedo", None),
            ("tlg012", "Phaedrus", None),
            ("tlg006", "Theaetetus", None),
            ("tlg009", "Parmenides", None),
        ],
    ),
    (
        "late",
        "Late Dialogues",
        "후기 대화편",
        [
            ("tlg008", "Politikos", "Statesman"),
            ("tlg034", "Nomoi", "Laws"),
            ("tlg031", "Timaeus", None),
            ("tlg007", "Sophistes", "Sophist"),
            ("tlg010", "Philebus", None),
            ("tlg032", "Critias", None),
        ],
    ),
    (
        "spurious",
        "Spurious Works",
        "위작",
        [
            ("tlg013", "Alcibiades 1", None),
            ("tlg014", "Alcibiades 2", None),
            ("tlg029", "Cleitophon", None),
            ("tlg035", "Epinomis", None),
            ("tlg015", "Hipparchus", None),
            ("tlg036", "Letters", None),
            ("tlg016", "Lovers", None),
            ("tlg033", "Minos", None),
            ("tlg017", "Theages", None),
        ],
    ),
]


def parse_perseus_file_info(filename: str) -> tuple[str, str, str]:
    """파일명에서 (tlg_work_id, canonical_xml_name, perseus_github_url) 추출."""
    m = PERSEUS_FILE_ID_RE.match(filename)
    if m:
        stem_id = m.group(1)
        work_id = m.group(2)
        canonical_xml = f"{stem_id}.xml"
        url = f"{PERSEUS_REPO_BASE}/blob/{PERSEUS_COMMIT_SHA}/{PERSEUS_TLG_DIR}/{work_id}/{canonical_xml}"
        return work_id, canonical_xml, url
    return "", filename, PERSEUS_FOLDER_PERMALINK


def quote_href(rel_posix: str) -> str:
    """상대 경로의 '/'는 유지하고 공백 등 특수문자만 URL 인코딩."""
    return urllib.parse.quote(rel_posix, safe="/")


# 원문 대화용 줄표(em-dash, en-dash, 그리스어 인용 줄표, 이중 하이픈, 단독/그리스어 앞 하이픈)
DIALOGUE_DASH_RE = re.compile(
    r"([—–―]+|--+|(?:(?<=^)|(?<=[\s]))-(?=\s|[\u0370-\u03FF\u1F00-\u1FFF]))"
)

# 선행 줄표, 선행 문장부호(</said>.— 대응), 문장 종결 뒤 내부 줄표, 문장 경계 분할
LEADING_DASH_RE = re.compile(r"^(\s*)([—–―]+|--+)(\s*)(.*)$", re.DOTALL)
LEADING_PUNCT_RE = re.compile(r"^([.,;·?!]+)(.*)$", re.DOTALL)
SENTENCE_DASH_SPLIT_RE = re.compile(r"(?<=[.;?!·])\s*(?=(?:[—–―]+|--+))")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.;?!])(?=\s+)")

# 중첩 발화 직후 또는 문두의 짧은 삽입구 분리용 패턴
LEADING_CLAUSE_RE = re.compile(r"^(\s*[^—–―\-.;·,]+[.;·,])(.*)$", re.DOTALL)

# HTML 끝부분의 trailing dash 탐지용 (추정 발화 종료 </span>을 줄표 앞에 배치)
TRAILING_DASH_HTML_RE = re.compile(
    r"^(.*?)(\s*<span class='orig-dash'>[^<]+</span>\s*)$", re.DOTALL
)

# ----------------------------------------------------------------------
# 중첩 발화 내부 1차 화자 삽입구(inquit) 탐지용 NFC 패턴
# - emi:   ἦν δʼ ἐγώ / ἦ δʼ ὅς (, ὁ Χαρμίδης) / ἦ δʼ ἥ (, ἡ Διοτίμα)
# - fp:    ἔφην ἐγώ / ἔφην δʼ ἐγώ / ἐγὼ ἔφην
# - named: ἔφη ὁ Χαρμίδης / εἶπεν ὁ Κριτίας (앞뒤 구두점 닫힘 검증)
# - bare:  단독 ἔφην / ἔφη (앞뒤 구두점 닫힘 검증)
# ----------------------------------------------------------------------
GREEK_PROPER = r"[Α-ΩἈ-Ὧ][\u0370-\u03FF\u1F00-\u1FFF]+"
GREEK_WORD = r"[\u0370-\u03FF\u1F00-\u1FFF]+"

NESTED_INQUIT_NFC_RE = re.compile(
    r"(?<![\u0370-\u03FF\u1F00-\u1FFF])(?:"
    rf"(?P<emi>[ἦἮ]ν\s+δ[ʼ'’]\s+ἐγ[ώὼ](?:γε)?|"
    rf"[ἦἮ]\s+δ[ʼ'’]\s+(?:[ὅὃ]ς|[ἥἣ])(?:(?:,\s*|\s+)(?:[ὁὉ]|[ἡἩ])\s+{GREEK_PROPER}(?=\s*[,.;·?!—–―)]|$))?)"
    r"|(?P<fp>[ἔἜ]φην(?:\s+δ[ʼ'’])?\s+ἐγ[ώὼ](?:γε)?|ἐγ[ώὼ](?:γε|γ[ʼ'’])?\s+[ἔἜ]φην)"
    rf"|(?P<named>(?:[ἔἜ]φη|[εΕ]ἶπεν?)(?:\s+δ[ʼ'’])?(?:,\s*|\s+)(?:[ὁὉ]|[ἡἩ])\s+{GREEK_WORD}(?=\s*[,.;·?!—–―)]|$))"
    r"|(?P<bare>[ἔἜ]φην|[ἔἜ]φη)"
    r")(?![\u0370-\u03FF\u1F00-\u1FFF])"
)

# 중첩 </said> 직후 'ἦ δʼ ὅς,' 뒤에 이어지는 동격 주어('ὁ Χαρμίδης,') 또는 짧은 분사('γελάσας,')
INQUIT_APPOSITIVE_PROPER_NFC_RE = re.compile(
    rf"^\s*[ὁὉἡἩ]\s+{GREEK_PROPER}\s*[.;·,]$"
)
INQUIT_APPOSITIVE_PARTICIPLE_NORM_RE = re.compile(
    r"^\s*(?:γελασας|μειδιασας|ερυθριασας|υπολαβων|θαυμασας|επιγελασας)\s*[.;·,]$"
)

# 삽입구 직전에 올 경우 종속절·부정절로 판별하여 배제할 단어들 (악센트 제거 소문자)
INQUIT_BLOCKING_PREV_WORDS = {
    "ως", "ωσπερ", "οπερ", "καθαπερ", "οτι", "ει", "εαν", "αν",
    "ου", "ουκ", "ουχ", "μη", "και", "αλλα", "ο", "α", "τι", "οιον",
    "αρτι", "νυνδη", "προτερον",
}

# ----------------------------------------------------------------------
# 고대 그리스어 일반 문법 패턴 (악센트·기식 제거 후 소문자 기준)
# ----------------------------------------------------------------------

FP_SPEECH_VERB = (
    r"(?:ειπον|εφην|ηρομην|ανηρομην|επανηρομην|απεκριναμην|"
    r"ελεγον|ηρωτων|διηρωτων|υπελαβον|προσειπον|επειπον)"
)

FP_INTRO_COLON_RE = re.compile(
    rf"\b{FP_SPEECH_VERB}\b"
    r"(?:,?\s+[α-ωʼ'’]+){0,8}"
    r"\s*[·:]"
)

FP_INTRO_DASH_ASIDE_RE = re.compile(
    rf"\b{FP_SPEECH_VERB}\b"
    r"(?:[^.;?!—–―]{0,40}?)"
    r"\s*(?:[—–―]+|--+)[^—–―]{3,160}(?:[—–―]+|--+)"
)

FP_INTRO_HOTI_RE = re.compile(
    rf"\b{FP_SPEECH_VERB}\b"
    r"(?:,?\s+[α-ωʼ'’]+){0,5}"
    r"\s+οτι\b"
)

FP_INTRO_COMMA_RE = re.compile(
    rf"\b{FP_SPEECH_VERB}\b"
    r"(?:\s+[α-ωʼ'’]+){0,4}"
    r"\s*,"
)

PARENTHETICAL_FP_INQUIT_RE = re.compile(
    r"(?:,|—|–|―)\s*(?:"
    r"(?:ην\s+δ[ʼ'’]\s+εγω|εφην\s+εγω|εγω\s+εφην)\b"
    r"|εφην(?=\s*[,.;·?!—–―]|$)"
    r")"
)

TRAILING_FP_INQUIT_NARR_RE = re.compile(
    r"(,\s*)((?:ην\s+δ[ʼ'’]\s+εγω|εφην\s+εγω|εγω\s+εφην)\s+[^,.;·?!]+[.])\s*$"
)

UNUTTERED_THOUGHT_RE = re.compile(r"\b(?:ειπειν|λεγειν|φαναι)\s+οτι\b")

DIRECT_IMPERATIVE_OR_CUE_RE = re.compile(
    r"^\s*(?:"
    r"ειπε|λεγε|φερε|ακουε|ιθι|σκοπει|ορα|φρασον|αποκριναι|αποκρινου|διδασκε|μη\s+μοι"
    r"|τι\s+(?:ουν|δε|δη|δαι|μην)\b|ουκουν\b|ειεν\b|ποτερον\b|πως\s+(?:ουν|δε|γαρ)\b"
    r"|η\s+γαρ\b|αρ[ʼ'’]\s+ουν\b|αρα\b|αλλα\s+(?:μην|αρα|γαρ|τι)\b"
    r")\b"
)

NARRATIVE_OPENER_RE = re.compile(
    r"^(?:"
    r"και\s+(?:ος|η|οι)\b"
    r"|και\s+εγω\s+(?:ειπον|εφην|ηρομην|απεκριναμην|υπολαβων|επιλαβομενος|εγελασα|ιδων|ακουσας|θαυμασας|γνους|επι\s+μεν)\b"
    r"|και\s+(?:ο|η)\s+\S+\s+(?:ειπεν|εφη|ηρετο|απεκρινατο|γελασας|υπελαβεν|ερυθριασας|μειδιασας|ακουσας)\b"
    r"|(?:ο|η|οι)\s+(?:δε|δ[ʼ'’])\s+(?:ειπεν|εφη|ηρετο|απεκρινατο|υπελαβεν|γελασας|ερυθριασας|μειδιασας|θαυμασας|επιγελασας|ακουσας|ιδων)\b"
    r"|(?:ενταυθα\s+δη|εν\s+τουτω|μετα\s+ταυτα|ταυτα\s+(?:δε\s+)?(?:ειπων|ειποντος|ακουσας)|ειπων\s+ταυτα|ακουσας\s+δε|ως\s+δε\s+(?:ηκουσεν|ειπεν|ταυτα)|επειδη\s+δε|επει\s+δε|ηδη\s+γαρ)\b"
    r"|(?:ειπεν|εφη|η\s+δ[ʼ'’]\s+ος|ηρομην|ειπον|απεκρινατο)\b"
    r")"
)

STRICT_NARRATION_RESUME_RE = re.compile(
    r"^(?:"
    r"και\s+(?:ος|η|οι)\b"
    r"|ταυτα\s+(?:δε\s+|μεν\s+)?(?:ειπων|ειποντος|ειποντων|ακουσας|ακουσαντες)\b"
    r"|ειπων\s+ταυτα\b"
    r"|ως\s+δε\s+(?:ηκουσεν|ειπεν|ταυτα)\b"
    r"|(?:ο|η|οι)\s+(?:δε|δ[ʼ'’])\s+(?:ειπεν|εφη|ηρετο|απεκρινατο|υπελαβεν|γελασας|ερυθριασας|μειδιασας|θαυμασας|εγελασεν|εμειδιασεν|ακουσας)\b"
    r"|και\s+εγω\s+(?:ιδων|ακουσας|θαυμασας|γελασας|γνους|υπολαβων|ειπον|εφην|ηρομην|επι\s+μεν)\b"
    r"|και\s+αμα\s+\S+"
    r"|μετα\s+ταυτα\b"
    r"|ανεμνησθην\b|επορευομεθα\b|περιημεν\b|εισηλθομεν\b|εκαθεζομεθα\b|απημεν\b"
    r"|ηρομην\s+δ[ʼ'’]?\s+ουν\b|ειπον\s+(?:ουν|δε|δη)\b|εφην\s+(?:ουν|δε|δη)\b"
    r")"
)

THIRD_PERSON_RESPONSE_RE = re.compile(
    r"^(?:"
    r"(?:ουκ|ουχ|ου)\s+(?:εφη|ειπεν|ωμολογησεν|συνεφη|απεκρινατο|ηθελεν|εφησεν)\b"
    r"|και\s+(?:τουτο|ταυτα|τουτον|ταυτην|παλιν|αυ|μαλα)\s+(?:συνεφη|ωμολογησεν|εφη|ειπεν|επηνεσεν|συνεδοξεν)\b"
    r"|(?:συνεφη|ωμολογησεν|ωμολογει|συνεδοξεν|επηνεσεν|ανενευσεν|κατενευσεν|εγελασεν|εμειδιασεν|απεκρινατο)\b"
    r")"
)

SHORT_INQUIT_RE = re.compile(
    r"^(?:"
    r"εφη(?:\s+δ[ʼ'’])?(?:,?\s+(?:ο|η)\s+\S+)?"
    r"|εφην(?:\s+δ[ʼ'’])?(?:\s+εγω)?"
    r"|η\s+δ[ʼ'’]\s+(?:ος|η)(?:,?\s+(?:ο|η)\s+\S+)?"
    r"|ην\s+δ[ʼ'’]\s+εγω"
    r"|ειπεν?(?:\s+δ[ʼ'’])?(?:,?\s+(?:ο|η)\s+\S+)?"
    r"|ειπον(?:\s+εγω)?"
    r"|ηρομην(?:\s+εγω)?"
    r"|απεκρινατο(?:\s+(?:ο|η)\s+\S+)?"
    r"|απεκριναμην(?:\s+εγω)?"
    r")[.,;·:?!\s]*$"
)

FIRST_PERSON_REPORT_RE = re.compile(
    r"^\s*(?:εφην|ην\s+δ[ʼ'’]\s+εγω|ειπον|ηρομην|απεκριναμην)\b"
)

THIRD_PERSON_ATTRIBUTION_RE = re.compile(
    r"(?:,|—|–|―)\s*(?:εφη|η\s+δ[ʼ'’]\s+(?:ος|η)|ειπεν\s+(?:ο|η)\s+\S+)\s*(?=[,.;·?!—–―]|$)"
)

FIRST_PERSON_SPEECH_VERBS = {
    "ειπον", "εφην", "ηρομην", "ανηρομην", "επανηρομην",
    "απεκριναμην", "ελεγον", "λεγω", "ηρωτων", "διηρωτων", "υπελαβον",
}

TERM_MENTION_PREFIXES = {
    "ο", "η", "το", "του", "της", "τω", "τη", "τον", "την",
    "οι", "αι", "τα", "των", "τοις", "ταις", "τους", "τας",
    "λεγομενον", "καλουμενον", "ρημα", "ονομα", "επος",
}

NEW_CLAUSE_STARTERS = {"και", "δε", "αλλα", "επειτα", "μετα", "ενταυθα", "ως"}
TRANSPARENT_INLINE_TAGS = {"milestone", "pb", "lb", "cb"}

TRUE_VOCATIVE_RE = re.compile(
    r"(?:^|[\s,.;·?!—–―(«‘“])([ὦὮ])\s+([\u0370-\u03FF\u1F00-\u1FFF]+)(?:\s+([\u0370-\u03FF\u1F00-\u1FFF]+))?"
)
VOCATIVE_EPITHETS = {
    "φιλε", "φιλτατε", "αγαθε", "βελτιστε", "αριστε",
    "γενναιε", "θαυμασιε", "μακαριε", "δαιμονιε", "καλε",
}
EXCLAMATION_VOCATIVES = {"προς", "ζευ", "θεοι", "ποσειδον", "ηρακλεις", "απολλον"}
SUBJUNCTIVE_TRIGGERS = {
    "ινα", "οπως", "εαν", "αν", "ην", "μη", "οταν", "οποταν",
    "πριν", "ειπερ", "ως", "ου", "ουκ", "ουχ", "εγω",
}
NON_VOCATIVE_FOLLOWERS = {
    "και", "δε", "γαρ", "μεν", "ουν", "αλλα", "η", "ει", "οτι", "ως",
    "εν", "εις", "επι", "προς", "παρα", "περι", "κατα", "μετα", "υπο",
    "δια", "εκ", "εξ", "απο", "προ", "τις", "τι", "ου", "ουκ", "ουχ",
    "μη", "τουτο", "ταυτα", "εγω", "συ", "αυτος",
}


def local_name(tag: str) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.split("}", 1)[-1]


def clean_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def full_text(elem: ET.Element | None) -> str:
    if elem is None:
        return ""
    return clean_ws("".join(elem.itertext()))


def esc(text: str) -> str:
    return html.escape(text or "", quote=True)


def strip_greek_diacritics(text: str) -> str:
    nfd = unicodedata.normalize("NFD", text or "")
    stripped = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return unicodedata.normalize("NFC", stripped).lower()


def normalize_with_map(text: str) -> tuple[str, list[int]]:
    norm_chars: list[str] = []
    idx_map: list[int] = []
    for i, ch in enumerate(text):
        for sub in unicodedata.normalize("NFD", ch):
            if unicodedata.category(sub) != "Mn":
                norm_chars.append(sub.lower())
                idx_map.append(i)
    return "".join(norm_chars), idx_map


def greek_vocative_forms(name: str) -> set[str]:
    norm = strip_greek_diacritics(re.sub(r"[^A-Za-z\u0370-\u03FF\u1F00-\u1FFF]+", "", name or ""))
    if len(norm) < 3:
        return set()
    forms = {norm}
    if norm.endswith("ης") and len(norm) > 3:
        stem = norm[:-2]
        forms.update({stem + "ες", stem + "η", stem + "α"})
    elif norm.endswith("ας") and len(norm) > 3:
        forms.add(norm[:-1])
    elif norm.endswith("ος") and len(norm) > 3:
        forms.add(norm[:-2] + "ε")
    elif norm.endswith("ων") and len(norm) > 3:
        forms.add(norm[:-2] + "ον")
    elif norm.endswith("ευς") and len(norm) > 4:
        forms.add(norm[:-1])
    elif norm.endswith(("ις", "υς")) and len(norm) > 3:
        forms.add(norm[:-1])
    return forms


def extract_vocative_tokens(text: str) -> set[str]:
    nfc = unicodedata.normalize("NFC", text or "")
    tokens: set[str] = set()
    for m in TRUE_VOCATIVE_RE.finditer(nfc):
        before = nfc[: m.start(1)].rstrip()
        if before and before[-1] not in ",.;·?!—–―(«‘“":
            prev_word = strip_greek_diacritics(before.split()[-1])
            if prev_word in SUBJUNCTIVE_TRIGGERS:
                continue

        w1 = strip_greek_diacritics(m.group(2))
        w2 = strip_greek_diacritics(m.group(3)) if m.group(3) else ""
        if not w1 or w1 in EXCLAMATION_VOCATIVES or w1 in NON_VOCATIVE_FOLLOWERS:
            continue
        tokens.add(w1)
        if w1 in VOCATIVE_EPITHETS and w2 and w2 not in NON_VOCATIVE_FOLLOWERS:
            tokens.add(w2)
    return tokens


def has_letters(text: str) -> bool:
    return any(ch.isalpha() for ch in (text or ""))


def is_narrative_opener(text: str) -> bool:
    norm = clean_ws(strip_greek_diacritics(text))
    return bool(NARRATIVE_OPENER_RE.match(norm))


def is_strict_narration_resume(text: str) -> bool:
    norm = clean_ws(strip_greek_diacritics(text))
    return bool(STRICT_NARRATION_RESUME_RE.match(norm) or THIRD_PERSON_RESPONSE_RE.match(norm))


def is_third_person_response(text: str) -> bool:
    norm = clean_ws(strip_greek_diacritics(text))
    return bool(THIRD_PERSON_RESPONSE_RE.match(norm))


def is_unuttered_thought(text: str) -> bool:
    norm = strip_greek_diacritics(text)
    return bool(UNUTTERED_THOUGHT_RE.search(norm))


def has_parenthetical_fp_inquit(text: str) -> bool:
    norm = strip_greek_diacritics(text)
    return bool(PARENTHETICAL_FP_INQUIT_RE.search(norm))


def split_trailing_fp_inquit_narration(text: str) -> tuple[str, str] | None:
    norm, idx_map = normalize_with_map(text)
    if not norm:
        return None
    m = TRAILING_FP_INQUIT_NARR_RE.search(norm)
    if not m:
        return None
    orig_split = idx_map[m.start(2)]
    speech_part, narr_part = text[:orig_split], text[orig_split:]
    if has_letters(speech_part) and has_letters(narr_part):
        return speech_part, narr_part
    return None


def find_fp_intro_split(text: str, allow_comma: bool = False) -> tuple[str, str, str] | None:
    norm, idx_map = normalize_with_map(text)
    if not norm:
        return None

    m_aside = FP_INTRO_DASH_ASIDE_RE.search(norm)
    if m_aside:
        orig_split = idx_map[m_aside.end() - 1] + 1
        prefix, rest = text[:orig_split], text[orig_split:]
        if has_letters(rest):
            return prefix, rest, "speech_intro_aside"

    m_col = FP_INTRO_COLON_RE.search(norm)
    if m_col:
        orig_split = idx_map[m_col.end() - 1] + 1
        prefix, rest = text[:orig_split], text[orig_split:]
        if has_letters(rest):
            rest_norm = clean_ws(strip_greek_diacritics(rest))
            if not rest_norm.startswith("οτι "):
                return prefix, rest, "speech_intro"

    if allow_comma:
        m_c = FP_INTRO_COMMA_RE.search(norm)
        if m_c:
            orig_split = idx_map[m_c.end() - 1] + 1
            prefix, rest = text[:orig_split], text[orig_split:]
            if has_letters(rest):
                rest_norm = clean_ws(strip_greek_diacritics(rest))
                if not rest_norm.startswith(("οτι ", "ως ", "ωσπερ ")):
                    return prefix, rest, "speech_intro_comma"

    return None


def find_fp_hoti_split(text: str) -> tuple[str, str] | None:
    norm, idx_map = normalize_with_map(text)
    if not norm:
        return None
    m = FP_INTRO_HOTI_RE.search(norm)
    if m:
        orig_split = idx_map[m.end() - 1] + 1
        prefix, rest = text[:orig_split], text[orig_split:]
        if has_letters(rest):
            return prefix, rest
    return None


def is_short_inquit(text: str) -> bool:
    norm = clean_ws(strip_greek_diacritics(text))
    return bool(SHORT_INQUIT_RE.match(norm))


def split_leading_inquit(text: str) -> tuple[str, str] | None:
    """
    중첩 </said> 직후 선두 삽입구를 통째로 분리.
    'ἦ δʼ ὅς, ὁ Χαρμίδης,'처럼 쉼표 뒤에 고유명사 동격 주어나 짧은 분사가 이어지면
    중간에서 끊어 줄바꿈되지 않도록 하나의 삽입구로 합쳐 반환.
    """
    m_lead = LEADING_CLAUSE_RE.match(text)
    if not m_lead or not is_short_inquit(m_lead.group(1)):
        return None

    inquit_part, rest_after = m_lead.groups()

    # 쉼표로 끝난 삽입구 뒤에 동격 주어(ὁ Χαρμίδης,)나 분사(γελάσας,)가 바로 이어지면 흡수
    while inquit_part.rstrip().endswith(",") and has_letters(rest_after):
        m_app = LEADING_CLAUSE_RE.match(rest_after)
        if not m_app:
            break
        app_part, after_app = m_app.groups()
        app_nfc = unicodedata.normalize("NFC", app_part)
        app_norm = clean_ws(strip_greek_diacritics(app_part))
        if (
            INQUIT_APPOSITIVE_PROPER_NFC_RE.match(app_nfc)
            or INQUIT_APPOSITIVE_PARTICIPLE_NORM_RE.match(app_norm)
        ):
            inquit_part += app_part
            rest_after = after_app
        else:
            break

    return inquit_part, rest_after


def starts_with_first_person_report(text: str) -> bool:
    norm = clean_ws(strip_greek_diacritics(text))
    return bool(FIRST_PERSON_REPORT_RE.match(norm))


def is_continuation_speech_after_q(next_tail: str) -> bool:
    if not has_letters(next_tail):
        return False
    if LEADING_DASH_RE.match(next_tail):
        return False
    if is_short_inquit(next_tail):
        return False
    if is_narrative_opener(next_tail) or is_third_person_response(next_tail):
        return False
    if split_leading_inquit(next_tail):
        return False
    return True


def is_embedded_quote_intro(prev_text: str) -> bool:
    trimmed = (prev_text or "").rstrip()
    if not trimmed or trimmed[-1] not in ("·", ":"):
        return False
    if is_short_inquit(trimmed):
        return False
    words = trimmed[:-1].split()
    if not words:
        return False
    last_word = strip_greek_diacritics(re.sub(r"[^\w]+", "", words[-1]))
    if last_word in FIRST_PERSON_SPEECH_VERBS:
        return False
    return True


def is_term_mention_before_q(prev_text: str) -> bool:
    trimmed = (prev_text or "").rstrip()
    if not trimmed:
        return False
    if trimmed[-1] in ",.;·:?!—–―-()[]「」“”‘’":
        return False
    last_tok = trimmed.split()[-1]
    norm_tok = strip_greek_diacritics(last_tok)
    return norm_tok in TERM_MENTION_PREFIXES


def render_body_text(text: str | None) -> str:
    if not text:
        return ""
    escaped = esc(text)
    return DIALOGUE_DASH_RE.sub(r"<span class='orig-dash'>\1</span>", escaped)


def format_attrs(elem: ET.Element, exclude: set[str] | None = None) -> str:
    exclude = exclude or set()
    items = []
    for k, v in elem.attrib.items():
        key = local_name(k)
        if key in exclude or not v.strip():
            continue
        items.append(f"{key}={v.strip()}")
    return ", ".join(items)


def strip_inner_edge_spaces(html_str: str) -> str:
    return html_str.strip()


def extract_person_or_org_names(elem: ET.Element) -> str:
    name_tags = {"persName", "name", "orgName"}
    direct_names = [
        full_text(c) for c in elem
        if local_name(c.tag) in name_tags and full_text(c)
    ]
    if direct_names:
        return ", ".join(dict.fromkeys(direct_names))
    return full_text(elem)


def parse_who_attr(raw_who: str) -> str:
    tokens = [tok.lstrip("#").strip() for tok in (raw_who or "").split()]
    return ", ".join(t for t in tokens if t)


def is_para_milestone(elem: ET.Element) -> bool:
    return (
        local_name(elem.tag) == "milestone"
        and elem.attrib.get("unit", "").strip().lower() == "para"
    )


def has_merge_rend(elem: ET.Element) -> bool:
    return "merge" in elem.attrib.get("rend", "").lower().split()


def append_text_with_space(base: str | None, addition: str | None) -> str:
    a = base or ""
    b = addition or ""
    if not a:
        return b
    if not b:
        return a
    if a[-1].isspace() or b[0].isspace():
        return a + b
    return a + " " + b


class TEIHTMLConverter:
    def __init__(self, xml_path: Path):
        self.xml_path = xml_path
        self.tree = ET.parse(xml_path)
        self.root = self.tree.getroot()
        if local_name(self.root.tag) not in ("TEI", "TEI.2"):
            raise ValueError(f"TEI 루트 문서가 아닙니다: <{local_name(self.root.tag)}>")

        self.notes: list[dict[str, str]] = []
        self.span_targets: dict[str, str] = {}
        self.last_speaker_by_depth: dict[int, str] = {}
        self.active_speaker_by_depth: dict[int, str] = {}
        self.after_nested_said: bool = False
        self.pending_dash_after_nested: bool = False
        self.after_para_milestone: bool = False
        self.last_nested_ended_with_comma: bool = False
        self.in_inferred_nested_turn: bool = False
        self.last_text_ended_with_punct: bool = False
        self.last_text_ended_with_sentence_punct: bool = True
        self.last_word_norm: str = ""
        self.current_stephanus: str = ""
        self.doc_title: str = xml_path.stem
        self.doc_author: str = ""

        # Book / Letter / Speech 빠른 이동 바 상태
        self.section_nav_items: list[dict[str, str]] = []
        self.used_anchor_ids: set[str] = set()
        self.emitted_speech_ids: set[str] = set()
        tlg_work_id, _, _ = parse_perseus_file_info(xml_path.name)
        self.is_apology: bool = (
            tlg_work_id == "tlg002" or "apology" in xml_path.stem.lower()
        )

        # 감사/진단 통계
        self.dialogue_mode: str = "flat / dramatic"
        self.nested_said_count: int = 0
        self.inquit_restored_count: int = 0
        self.rule_counts: Counter[str] = Counter()
        self.audit_flags: list[dict[str, str]] = []

        # 대화편 화자 역할 및 유형 분석 결과
        self.depth1_speakers: set[str] = set()
        self.nested_speakers: set[str] = set()
        self.first_person_narrators: set[str] = set()
        self.outer_vocative_by_narrator: dict[str, set[str]] = {}
        self.nested_vocative_by_narrator: dict[str, set[str]] = {}
        self.unframed_narrator: str = ""

        body_el = self._find_first(self.root, ["text", "body"])
        if body_el is not None:
            self._merge_split_divs(body_el)

        self.has_nested_said: bool = self._detect_nested_said()
        self._analyze_dialogue_structure(body_el or self.root)
        self._collect_span_targets()

    # ------------------------------------------------------------------
    # 0-A. Perseus div 경계 rend="merge" 자동 병합 (XML 트리 전처리)
    # ------------------------------------------------------------------
    def _merge_split_divs(self, container: ET.Element) -> None:
        for ch in list(container):
            if local_name(ch.tag) in ("div", "body", "text"):
                self._merge_split_divs(ch)

        children = list(container)
        prev_p: ET.Element | None = None

        for child in children:
            tag = local_name(child.tag)
            if tag == "p":
                prev_p = child
                continue
            if tag != "div":
                continue

            div_subtype = child.attrib.get("subtype", "").strip().lower()
            div_type = child.attrib.get("type", "").strip().lower()
            if div_subtype in ("book", "letter") or div_type in ("book", "letter"):
                prev_p = None
                continue

            div_leading_ms: list[ET.Element] = []
            first_p: ET.Element | None = None
            has_para_break = False

            if (child.text or "").strip():
                has_para_break = True

            for sub in list(child):
                stag = local_name(sub.tag)
                if stag in TRANSPARENT_INLINE_TAGS:
                    if is_para_milestone(sub):
                        has_para_break = True
                        break
                    div_leading_ms.append(sub)
                    if (sub.tail or "").strip():
                        has_para_break = True
                        break
                elif stag == "p":
                    first_p = sub
                    break
                else:
                    has_para_break = True
                    break

            merged = False
            if (
                not has_para_break
                and prev_p is not None
                and first_p is not None
                and self._can_merge_paragraphs(prev_p, first_p)
            ):
                for ms in div_leading_ms:
                    child.remove(ms)
                    ms.tail = ""
                self._merge_paragraphs(prev_p, first_p, div_leading_ms)
                child.remove(first_p)
                merged = True

            if merged and len(child) == 0 and not (child.text or "").strip():
                container.remove(child)
                continue

            last_p = self._find_last_direct_p(child)
            if last_p is not None:
                prev_p = last_p

    def _find_last_direct_p(self, div_el: ET.Element) -> ET.Element | None:
        for ch in reversed(list(div_el)):
            if local_name(ch.tag) == "p":
                return ch
        return None

    def _get_tail_said(self, parent: ET.Element) -> ET.Element | None:
        children = list(parent)
        if not children:
            return None
        last = children[-1]
        if local_name(last.tag) == "said" and not (last.tail or "").strip():
            return last
        return None

    def _get_head_merge_said(self, parent: ET.Element) -> tuple[list[ET.Element], ET.Element] | None:
        if (parent.text or "").strip():
            return None
        leading: list[ET.Element] = []
        for ch in list(parent):
            ctag = local_name(ch.tag)
            if ctag in TRANSPARENT_INLINE_TAGS:
                if is_para_milestone(ch):
                    return None
                if (ch.tail or "").strip():
                    return None
                leading.append(ch)
            elif ctag == "said" and has_merge_rend(ch):
                return leading, ch
            else:
                return None
        return None

    def _can_merge_paragraphs(self, prev_p: ET.Element, curr_p: ET.Element) -> bool:
        prev_said = self._get_tail_said(prev_p)
        head_info = self._get_head_merge_said(curr_p)
        if prev_said is None or head_info is None:
            return False
        _, curr_said = head_info
        prev_who = parse_who_attr(prev_said.attrib.get("who", ""))
        curr_who = parse_who_attr(curr_said.attrib.get("who", ""))
        return bool(prev_who and prev_who == curr_who)

    def _merge_paragraphs(
        self,
        prev_p: ET.Element,
        curr_p: ET.Element,
        div_leading_ms: list[ET.Element],
    ) -> None:
        prev_said = self._get_tail_said(prev_p)
        head_info = self._get_head_merge_said(curr_p)
        if prev_said is None or head_info is None:
            return
        p_leading_ms, curr_said = head_info

        for ms in p_leading_ms:
            curr_p.remove(ms)
            ms.tail = ""

        curr_children = list(curr_p)
        idx = curr_children.index(curr_said)
        trailing_siblings = curr_children[idx + 1:]
        curr_said_tail = curr_said.tail or ""

        self._merge_said_pair(prev_said, curr_said, div_leading_ms + p_leading_ms)

        if curr_said_tail:
            prev_said.tail = append_text_with_space(prev_said.tail, curr_said_tail)
        for sib in trailing_siblings:
            curr_p.remove(sib)
            prev_p.append(sib)

    def _append_inline_nodes(self, target: ET.Element, nodes: list[ET.Element], text_after: str) -> None:
        for node in nodes:
            if len(target) > 0:
                if not (target[-1].tail or "").endswith((" ", "\n", "\t")):
                    target[-1].tail = (target[-1].tail or "") + " "
            else:
                if (target.text or "") and not target.text.endswith((" ", "\n", "\t")):
                    target.text = target.text + " "
            node.tail = " "
            target.append(node)

        if text_after:
            if len(target) > 0:
                target[-1].tail = append_text_with_space(target[-1].tail, text_after)
            else:
                target.text = append_text_with_space(target.text, text_after)

    def _merge_said_pair(
        self,
        target_said: ET.Element,
        source_said: ET.Element,
        leading_milestones: list[ET.Element],
    ) -> None:
        src_children = list(source_said)
        if (
            src_children
            and local_name(src_children[0].tag) == "label"
            and not (source_said.text or "").strip()
        ):
            lbl = src_children.pop(0)
            source_said.remove(lbl)
            source_said.text = (source_said.text or "") + (lbl.tail or "")

        inner_ms: list[ET.Element] = []
        if not (source_said.text or "").strip():
            while src_children and local_name(src_children[0].tag) in TRANSPARENT_INLINE_TAGS:
                if is_para_milestone(src_children[0]):
                    break
                if (src_children[0].tail or "").strip():
                    break
                ms = src_children.pop(0)
                source_said.remove(ms)
                ms.tail = ""
                inner_ms.append(ms)

        all_ms = leading_milestones + inner_ms

        inner_target = self._get_tail_said(target_said)
        if (
            inner_target is not None
            and not (source_said.text or "").strip()
            and src_children
            and local_name(src_children[0].tag) == "said"
            and has_merge_rend(src_children[0])
        ):
            inner_source = src_children[0]
            t_who = parse_who_attr(inner_target.attrib.get("who", ""))
            s_who = parse_who_attr(inner_source.attrib.get("who", ""))
            if t_who and t_who == s_who:
                inner_tail = inner_source.tail or ""
                rest_children = src_children[1:]
                self._merge_said_pair(inner_target, inner_source, all_ms)
                if inner_tail:
                    inner_target.tail = append_text_with_space(inner_target.tail, inner_tail)
                for rc in rest_children:
                    source_said.remove(rc)
                    target_said.append(rc)
                return

        src_text = (source_said.text or "").lstrip() if all_ms else (source_said.text or "")
        self._append_inline_nodes(target_said, all_ms, src_text)
        for ch in src_children:
            source_said.remove(ch)
            target_said.append(ch)

    # ------------------------------------------------------------------
    # 0-B. 전 대화편 구조·화자 역할·호격 사전 분석
    # ------------------------------------------------------------------
    def _detect_nested_said(self) -> bool:
        def walk(el: ET.Element, depth: int) -> bool:
            for ch in el:
                if local_name(ch.tag) == "said":
                    if depth >= 1:
                        return True
                    if walk(ch, depth + 1):
                        return True
                else:
                    if walk(ch, depth):
                        return True
            return False
        return walk(self.root, 0)

    def _analyze_dialogue_structure(self, body_el: ET.Element) -> None:
        nested_count_by_narrator: Counter[str] = Counter()
        fp_hits_by_narrator: Counter[str] = Counter()
        nested_speakers_by_narrator: dict[str, set[str]] = {}
        depth0_fp_hits = 0
        depth1_indirect_saids = 0
        depth1_indirect_speakers: set[str] = set()

        def count_fp_cues(txt: str) -> int:
            if not txt:
                return 0
            norm = strip_greek_diacritics(txt)
            hits = len(PARENTHETICAL_FP_INQUIT_RE.findall(norm))
            hits += len(FP_INTRO_COLON_RE.findall(norm))
            return hits

        def walk(el: ET.Element, depth: int, curr_d1: str) -> None:
            nonlocal depth0_fp_hits, depth1_indirect_saids
            if depth == 0 and el.text:
                depth0_fp_hits += count_fp_cues(el.text)
            elif depth == 1 and curr_d1 and el.text:
                fp_hits_by_narrator[curr_d1] += count_fp_cues(el.text)

            for ch in el:
                ctag = local_name(ch.tag)
                if ctag == "said":
                    who = parse_who_attr(ch.attrib.get("who", ""))
                    if depth == 0:
                        if who:
                            self.depth1_speakers.add(who)
                        if ch.attrib.get("direct", "").strip().lower() == "false":
                            depth1_indirect_saids += 1
                            if who:
                                depth1_indirect_speakers.add(who)
                        walk(ch, 1, who)
                    else:
                        self.nested_said_count += 1
                        if who:
                            self.nested_speakers.add(who)
                        if curr_d1:
                            nested_count_by_narrator[curr_d1] += 1
                            if who:
                                nested_speakers_by_narrator.setdefault(curr_d1, set()).add(who)
                        walk(ch, depth + 1, curr_d1)
                else:
                    walk(ch, depth, curr_d1)

                if depth == 0 and ch.tail:
                    depth0_fp_hits += count_fp_cues(ch.tail)
                elif depth == 1 and curr_d1 and ch.tail:
                    fp_hits_by_narrator[curr_d1] += count_fp_cues(ch.tail)

        walk(body_el, 0, "")

        if self.has_nested_said:
            for narrator, n_cnt in nested_count_by_narrator.items():
                fp_cnt = fp_hits_by_narrator[narrator]
                if fp_cnt >= 3 or (n_cnt <= 30 and fp_cnt >= 1):
                    self.first_person_narrators.add(narrator)

                outer_listeners = self.depth1_speakers - {narrator}
                outer_vocs: set[str] = set()
                for ol in outer_listeners:
                    outer_vocs |= greek_vocative_forms(ol)
                self.outer_vocative_by_narrator[narrator] = outer_vocs

                nested_vocs: set[str] = set()
                for ns in nested_speakers_by_narrator.get(narrator, set()) - {narrator}:
                    nested_vocs |= greek_vocative_forms(ns)
                self.nested_vocative_by_narrator[narrator] = nested_vocs - outer_vocs

            if self.first_person_narrators:
                self.dialogue_mode = "1st-person narrated"
            else:
                self.dialogue_mode = "3rd-person narrated"

        elif depth1_indirect_saids >= 2 and depth0_fp_hits >= 2:
            self.unframed_narrator = "Σωκράτης"
            self.has_nested_said = True
            self.first_person_narrators.add(self.unframed_narrator)
            nested_vocs = set()
            for ns in depth1_indirect_speakers - {self.unframed_narrator}:
                nested_vocs |= greek_vocative_forms(ns)
            self.outer_vocative_by_narrator[self.unframed_narrator] = set()
            self.nested_vocative_by_narrator[self.unframed_narrator] = nested_vocs
            self.dialogue_mode = "1st-person narrated (unframed)"
        else:
            self.dialogue_mode = "flat / dramatic"

    def _collect_span_targets(self) -> None:
        label_map = {
            "addSpan": "추가 끝",
            "delSpan": "삭제 끝",
            "damageSpan": "훼손 끝",
        }
        for el in self.root.iter():
            tag = local_name(el.tag)
            if tag in label_map:
                span_to = el.attrib.get("spanTo", "").lstrip("#").strip()
                if span_to:
                    self.span_targets[span_to] = label_map[tag]

    def _reset_deeper_speakers(self, depth: int) -> None:
        for d in [k for k in self.last_speaker_by_depth if k > depth]:
            del self.last_speaker_by_depth[d]

    def _reset_last_text_state(self) -> None:
        self.last_text_ended_with_punct = False
        self.last_text_ended_with_sentence_punct = True
        self.last_word_norm = ""

    def _update_last_text_state(self, text: str) -> None:
        stripped = (text or "").rstrip()
        if not stripped:
            return
        self.last_text_ended_with_punct = stripped[-1] in ",;·—–―(."
        self.last_text_ended_with_sentence_punct = stripped[-1] in ".;?!·"
        if self.last_text_ended_with_punct:
            self.last_word_norm = ""
        else:
            words = re.findall(r"[\u0370-\u03FF\u1F00-\u1FFF]+", stripped)
            self.last_word_norm = strip_greek_diacritics(words[-1]) if words else ""

    def _should_highlight_inquit(self, said_depth: int, in_quote: bool) -> bool:
        """
        중첩 발화 내부 서술자 삽입구(ἔφη, ἦ δʼ ὅς 등) 검정 복원 여부 판정.
        - 대화 주체가 main speaker(depth-1 서술자) 자신인 경우(추정 중첩 발화 포함)에는
          굳이 색을 달리하지 않고 회색 유지.
        - 대화 주체가 main speaker가 아닌 다른 인물인 경우에만 검정으로 복원.
        """
        if in_quote or not self.has_nested_said:
            return False
        if self.in_inferred_nested_turn or said_depth < 2:
            return False
        main_speaker = self.active_speaker_by_depth.get(1, "")
        curr_speaker = self.active_speaker_by_depth.get(said_depth, "")
        if main_speaker and curr_speaker == main_speaker:
            return False
        return True

    def _render_text(
        self,
        text: str | None,
        highlight_inquit: bool = False,
    ) -> str:
        """
        본문 텍스트 렌더링.
        highlight_inquit=True(중첩 발화 내부, 인용문 제외)일 때는
        ἦν δʼ ἐγώ / ἦ δʼ ὅς (, ὁ Χαρμίδης) / ἔφην ἐγώ / ἔφη ὁ Χαρμίδης / , ἔφην, / , ἔφη, 등을
        서술자 삽입구(1차 발화 검정)로 복원.
        """
        if not text:
            return ""

        if not highlight_inquit or not self.has_nested_said:
            self._update_last_text_state(text)
            return render_body_text(text)

        nfc = unicodedata.normalize("NFC", text)
        out: list[str] = []
        last_pos = 0

        for m in NESTED_INQUIT_NFC_RE.finditer(nfc):
            is_emi = m.group("emi") is not None
            is_fp = m.group("fp") is not None
            is_named = m.group("named") is not None
            is_bare = m.group("bare") is not None

            before_chunk = nfc[: m.start()].rstrip()
            if before_chunk:
                has_punct_before = before_chunk[-1] in ",;·—–―("
                if not has_punct_before:
                    b_words = re.findall(r"[\u0370-\u03FF\u1F00-\u1FFF]+", before_chunk)
                    prev_word_norm = strip_greek_diacritics(b_words[-1]) if b_words else ""
                else:
                    prev_word_norm = ""
            else:
                has_punct_before = self.last_text_ended_with_punct
                prev_word_norm = self.last_word_norm

            after_chunk = nfc[m.end():].lstrip()
            has_punct_after = (not after_chunk) or (after_chunk[0] in ",.;·?!—–―)")

            should_mark = False
            if is_emi:
                # ἦν δʼ ἐγώ / ἦ δʼ ὅς (, ὁ Χαρμίδης) / ἦ δʼ ἥ
                should_mark = True
            elif is_fp:
                # ἔφην ἐγώ / ἐγὼ ἔφην
                if has_punct_after and prev_word_norm not in INQUIT_BLOCKING_PREV_WORDS:
                    should_mark = True
            elif is_named:
                # ἔφη ὁ Χαρμίδης / εἶπεν ὁ Κριτίας: 앞뒤 구두점 닫힘 + 종속절 배제
                if has_punct_before and has_punct_after and prev_word_norm not in INQUIT_BLOCKING_PREV_WORDS:
                    should_mark = True
            elif is_bare:
                # 단독 ἔφην / ἔφη: 앞뒤 구두점 닫힘 + 종속절 배제
                if has_punct_before and has_punct_after and prev_word_norm not in INQUIT_BLOCKING_PREV_WORDS:
                    should_mark = True

            if should_mark:
                out.append(render_body_text(nfc[last_pos: m.start()]))
                out.append(
                    f"<span class='inquit-l1' "
                    f"data-tip='Narrator interjection (inquit) / 서술자 삽입구'>"
                    f"{esc(m.group(0))}</span>"
                )
                last_pos = m.end()
                self.inquit_restored_count += 1

        out.append(render_body_text(nfc[last_pos:]))
        self._update_last_text_state(nfc)
        return "".join(out)

    def _is_active_fp_narrator(self) -> bool:
        if not self.has_nested_said:
            return False
        narrator = self.active_speaker_by_depth.get(1, "")
        return bool(narrator and narrator in self.first_person_narrators)

    def _has_outer_vocative(self, text: str) -> bool:
        narrator = self.active_speaker_by_depth.get(1, "")
        outer_vocs = self.outer_vocative_by_narrator.get(narrator, set())
        if not outer_vocs:
            return False
        return bool(extract_vocative_tokens(text) & outer_vocs)

    def _has_nested_vocative(self, text: str) -> bool:
        narrator = self.active_speaker_by_depth.get(1, "")
        nested_vocs = self.nested_vocative_by_narrator.get(narrator, set())
        if not nested_vocs:
            return False
        if is_unuttered_thought(text):
            return False
        found = extract_vocative_tokens(text) & nested_vocs
        if not found:
            return False
        if THIRD_PERSON_ATTRIBUTION_RE.search(strip_greek_diacritics(text)):
            return False
        return True

    def _has_direct_speech_cue(self, text: str) -> bool:
        if has_parenthetical_fp_inquit(text):
            return True
        if self._has_nested_vocative(text) and not self._has_outer_vocative(text):
            return True
        if extract_vocative_tokens(text[:60]) and not self._has_outer_vocative(text):
            return True
        norm = clean_ws(strip_greek_diacritics(text))
        return bool(DIRECT_IMPERATIVE_OR_CUE_RE.match(norm))

    def _is_direct_speech_after_para(self, text: str) -> bool:
        if not has_letters(text):
            return False
        if self._has_outer_vocative(text) or is_unuttered_thought(text):
            return False
        if is_narrative_opener(text) or is_third_person_response(text) or is_strict_narration_resume(text):
            return False
        if has_parenthetical_fp_inquit(text) or self._has_nested_vocative(text):
            return True
        norm = clean_ws(strip_greek_diacritics(text))
        if DIRECT_IMPERATIVE_OR_CUE_RE.match(norm):
            return True
        if extract_vocative_tokens(text[:80]):
            return True
        return False

    def _peek_sentence_across_milestones(self, children: list[ET.Element], start_idx: int) -> str:
        buf: list[str] = []
        j = start_idx
        while j < len(children):
            ch = children[j]
            ctag = local_name(ch.tag)
            if ctag in TRANSPARENT_INLINE_TAGS and not is_para_milestone(ch):
                tail = ch.tail or ""
                if tail:
                    m_end = re.search(r"[.;?!]", tail)
                    if m_end:
                        buf.append(tail[: m_end.end()])
                        break
                    buf.append(tail)
                j += 1
            else:
                break
        return "".join(buf)

    def _should_continue_inferred_across_para(self, children: list[ET.Element], para_idx: int) -> bool:
        if not self._is_active_fp_narrator():
            return False

        para_el = children[para_idx]
        first_txt = para_el.tail or ""
        j = para_idx + 1

        if not has_letters(first_txt):
            while j < len(children):
                nxt = children[j]
                ntag = local_name(nxt.tag)
                if ntag in TRANSPARENT_INLINE_TAGS and not is_para_milestone(nxt):
                    if has_letters(nxt.tail or ""):
                        first_txt = nxt.tail or ""
                        break
                    j += 1
                elif ntag in ("said", "p", "ab", "div", "head", "sp") or is_para_milestone(nxt):
                    return False
                else:
                    return True

        if not has_letters(first_txt):
            return False

        if self._has_outer_vocative(first_txt) and not self._has_nested_vocative(first_txt):
            return False
        if is_narrative_opener(first_txt) or is_strict_narration_resume(first_txt):
            return False
        if find_fp_intro_split(first_txt, allow_comma=False):
            return False

        return True

    def _record_audit_if_borderline(self, sent: str) -> None:
        if not self._is_active_fp_narrator():
            return
        cleaned = clean_ws(sent)
        if not has_letters(cleaned) or is_short_inquit(cleaned) or len(cleaned) <= 8:
            return
        if is_unuttered_thought(cleaned):
            return

        norm = strip_greek_diacritics(cleaned)
        reasons = []

        if re.search(r"\b(?:εφην|ην\s+δ[ʼ'’]\s+εγω)\b", norm):
            if not re.search(r"\b(?:ως|ωσπερ|οπερ|καθαπερ)\s+(?:αρτι\s+|νυνδη\s+)?εφην\b", norm):
                reasons.append("1인칭발화동사")

        vocs = extract_vocative_tokens(cleaned)
        if vocs and not self._has_outer_vocative(cleaned):
            generic_only = vocs <= (VOCATIVE_EPITHETS | {"εταιρε", "ανθρωπε"})
            if not generic_only:
                reasons.append("고유호격(ὦ)")

        if reasons:
            snippet = cleaned if len(cleaned) <= 95 else cleaned[:95] + "…"
            self.audit_flags.append({
                "sec": self.current_stephanus or "-",
                "reason": "+".join(reasons),
                "text": snippet,
            })

    # ------------------------------------------------------------------
    # 추정 중첩 발화 열기·닫기 관리 (따옴표 없음, HTML 태그 균형 보장)
    # ------------------------------------------------------------------
    def _open_inferred_turn(
        self,
        parts: list[str],
        rule_key: str,
        reason: str = "과거 발화 추정",
        same_line: bool = False,
    ) -> None:
        outer_speaker = self.active_speaker_by_depth.get(1, "")
        show_speaker = bool(outer_speaker and self.last_speaker_by_depth.get(2) != outer_speaker)
        if outer_speaker:
            self.last_speaker_by_depth[2] = outer_speaker
            self._reset_deeper_speakers(2)

        self.rule_counts[rule_key] += 1
        self.in_inferred_nested_turn = True
        self.after_nested_said = False
        self.pending_dash_after_nested = False
        self.after_para_milestone = False
        self._reset_last_text_state()

        brk = "" if same_line else "<span class='turn-break'></span>"
        if show_speaker:
            tip = f"추정 1차 화자 ({outer_speaker}) — 원본 XML에 <said> 태그 없음 ({reason})"
            parts.append(
                f"{brk}<span class='said-l2-inferred'>"
                f"<span class='speaker-self-inferred' data-tip='{esc(tip)}'>"
                f"({esc(outer_speaker)})</span> "
            )
        else:
            lead_sp = " " if same_line else ""
            parts.append(f"{brk}{lead_sp}<span class='said-l2-inferred'>")

    def _close_inferred_turn(self, parts: list[str]) -> None:
        if not self.in_inferred_nested_turn:
            return
        self.in_inferred_nested_turn = False

        idx = len(parts) - 1
        while idx >= 0:
            chunk = parts[idx]
            if not chunk or not chunk.strip():
                idx -= 1
                continue
            if re.fullmatch(r"\s*<span class='orig-dash'>[^<]+</span>\s*", chunk):
                idx -= 1
                continue
            m_tr = TRAILING_DASH_HTML_RE.match(chunk)
            if m_tr:
                before, dash_tail = m_tr.groups()
                trimmed = before.rstrip()
                trail_ws = before[len(trimmed):]
                parts[idx] = f"{trimmed}</span>{trail_ws}{dash_tail}"
                return
            trimmed = chunk.rstrip()
            trail_ws = chunk[len(trimmed):]
            parts[idx] = f"{trimmed}</span>{trail_ws}"
            return

        parts.append("</span>")

    def _process_narration_sentences(
        self,
        parts: list[str],
        text: str,
        peek_after: str = "",
        force_break_first: bool = False,
        in_quote: bool = False,
    ) -> None:
        if not self.has_nested_said:
            parts.append(self._render_text(text, highlight_inquit=False))
            return

        is_fp = self._is_active_fp_narrator()
        sentences = SENTENCE_SPLIT_RE.split(text)
        last_idx = len(sentences) - 1

        for s_idx, sent in enumerate(sentences):
            if not sent:
                continue

            is_last = s_idx == last_idx
            combined = sent + (peek_after if (is_last and peek_after) else "")
            prefix_break = "<span class='turn-break'></span>" if (s_idx == 0 and force_break_first) else ""

            # A. 이미 추정 중첩 발화 안에 있는 경우
            if self.in_inferred_nested_turn:
                if (
                    (self._has_outer_vocative(sent) and not self._has_nested_vocative(sent))
                    or (
                        is_strict_narration_resume(sent)
                        and not has_parenthetical_fp_inquit(sent)
                        and not self._has_nested_vocative(sent)
                    )
                ):
                    self._close_inferred_turn(parts)
                    prefix_break = "<span class='turn-break'></span>"
                else:
                    trail_split = split_trailing_fp_inquit_narration(sent)
                    if trail_split:
                        sp_part, nr_part = trail_split
                        parts.append(self._render_text(sp_part, highlight_inquit=False))
                        self._close_inferred_turn(parts)
                        parts.append(" " + self._render_text(nr_part.lstrip(), highlight_inquit=False))
                        continue
                    parts.append(self._render_text(sent, highlight_inquit=False))
                    continue

            # B. 서술문(검정) 상태
            if not has_letters(sent):
                parts.append(self._render_text(sent, highlight_inquit=False))
                continue

            if not is_fp:
                parts.append(
                    prefix_break + self._render_text(sent.lstrip() if prefix_break else sent, highlight_inquit=False)
                )
                continue

            # 외곽 청자 방백이면 서술문 확정
            if self._has_outer_vocative(sent) and not self._has_nested_vocative(sent):
                parts.append(
                    prefix_break + self._render_text(sent.lstrip() if prefix_break else sent, highlight_inquit=False)
                )
                continue

            # 원칙 2-B: 문장 첫머리가 1인칭 삽입구(ἦν δʼ ἐγώ· / ἔφην,)로 시작하고 대사가 바로 이어지는 경우
            m_lead_inq = LEADING_CLAUSE_RE.match(sent)
            if (
                m_lead_inq
                and is_short_inquit(m_lead_inq.group(1))
                and starts_with_first_person_report(m_lead_inq.group(1))
                and m_lead_inq.group(1).rstrip().endswith((",", "·"))
                and has_letters(m_lead_inq.group(2))
            ):
                inquit_part, rest_after = m_lead_inq.groups()
                if not is_narrative_opener(rest_after) and not is_third_person_response(rest_after):
                    parts.append(self._render_text(inquit_part, highlight_inquit=False))
                    self._open_inferred_turn(
                        parts,
                        "inquit_continuation",
                        reason="문두 1인칭 삽입구(ἦν δʼ ἐγώ·/ἔφην,) 뒤 연속 발화",
                        same_line=True,
                    )
                    parts.append(self._render_text(rest_after.lstrip(), highlight_inquit=False))
                    continue

            # 원칙 3-A: 1인칭 발화 동사 + 방백(—...—) 또는 가운뎃점(·)/콜론(:)
            fp_main = find_fp_intro_split(sent, allow_comma=False)
            if fp_main:
                intro_part, speech_part, rule_key = fp_main
                parts.append(
                    prefix_break
                    + self._render_text(intro_part.lstrip() if prefix_break else intro_part, highlight_inquit=False)
                )
                self._open_inferred_turn(parts, rule_key, reason="1인칭 발화 동사 뒤 발화")
                parts.append(self._render_text(speech_part.lstrip(), highlight_inquit=False))
                continue

            # 원칙 3-B: 1인칭 발화 동사 + ὅτι recitativum
            fp_hoti = find_fp_hoti_split(sent)
            if fp_hoti:
                intro_part, speech_part = fp_hoti
                check_after = speech_part + (peek_after if (is_last and peek_after) else "")
                if self._has_nested_vocative(check_after) or has_parenthetical_fp_inquit(check_after):
                    parts.append(
                        prefix_break
                        + self._render_text(intro_part.lstrip() if prefix_break else intro_part, highlight_inquit=False)
                    )
                    self._open_inferred_turn(parts, "speech_intro_hoti", reason="1인칭 발화 동사 + ὅτι 직접화법")
                    parts.append(self._render_text(speech_part.lstrip(), highlight_inquit=False))
                    continue

            # 원칙 3-C: 1인칭 발화 동사 + 쉼표(,) + 직접 발화 표지
            fp_comma = find_fp_intro_split(sent, allow_comma=True)
            if fp_comma and fp_comma[2] == "speech_intro_comma":
                intro_part, speech_part, rule_key = fp_comma
                check_after = speech_part + (peek_after if (is_last and peek_after) else "")
                if self._has_direct_speech_cue(check_after):
                    parts.append(
                        prefix_break
                        + self._render_text(intro_part.lstrip() if prefix_break else intro_part, highlight_inquit=False)
                    )
                    self._open_inferred_turn(parts, rule_key, reason="1인칭 발화 동사(,) 뒤 직접 발화")
                    parts.append(self._render_text(speech_part.lstrip(), highlight_inquit=False))
                    continue

            intro_later_in_peek = bool(
                is_last and peek_after and find_fp_intro_split(peek_after, allow_comma=True)
            )

            # 원칙 2-A: 삽입형 1인칭 발화 동사 (', ἔφην,' / ', ἔφην ἐγώ' / ', ἦν δʼ ἐγώ <분사>')
            if not intro_later_in_peek and has_parenthetical_fp_inquit(combined):
                trail_split = split_trailing_fp_inquit_narration(sent)
                if trail_split:
                    sp_part, nr_part = trail_split
                    self._open_inferred_turn(
                        parts, "parenthetical_inquit", reason="문말 1인칭 분사 삽입구(ἦν δʼ ἐγώ + 분사)"
                    )
                    parts.append(self._render_text(sp_part.lstrip(), highlight_inquit=False))
                    self._close_inferred_turn(parts)
                    parts.append(" " + self._render_text(nr_part.lstrip(), highlight_inquit=False))
                    continue

                self._open_inferred_turn(parts, "parenthetical_inquit", reason="삽입형 1인칭 동사(ἔφην/ἦν δʼ ἐγώ)")
                parts.append(self._render_text(sent.lstrip(), highlight_inquit=False))
                continue

            # 원칙 4: 중첩 상대방 호격(ὦ Πρωταγόρα, ὦ Ἱππόκρατες 등) 포함
            if (
                not intro_later_in_peek
                and self._has_nested_vocative(combined)
                and not is_narrative_opener(sent)
            ):
                self._open_inferred_turn(parts, "nested_vocative", reason="중첩 상대방 호격(ὦ) 감지")
                parts.append(self._render_text(sent.lstrip(), highlight_inquit=False))
                continue

            self._record_audit_if_borderline(sent)
            parts.append(
                prefix_break + self._render_text(sent.lstrip() if prefix_break else sent, highlight_inquit=False)
            )

    def _handle_dash_piece(
        self,
        parts: list[str],
        piece: str,
        peek_after: str = "",
        in_quote: bool = False,
    ) -> None:
        m_dash = LEADING_DASH_RE.match(piece)
        if not m_dash:
            self._process_narration_sentences(parts, piece, peek_after=peek_after, in_quote=in_quote)
            return

        _, dash, _, rest = m_dash.groups()
        if not has_letters(rest):
            if self.in_inferred_nested_turn:
                self._close_inferred_turn(parts)
            self.after_nested_said = True
            self.pending_dash_after_nested = True
            parts.append(f"<span class='orig-dash'>{esc(dash)}</span>")
            return

        if not self._is_active_fp_narrator():
            self._close_inferred_turn(parts)
            parts.append(f"<span class='turn-break'></span>{self._render_text(rest.lstrip(), highlight_inquit=False)}")
            return

        # 1) 1인칭 발화 도입 동사 + 방백(—...—) 또는 가운뎃점(·)
        fp_main = find_fp_intro_split(rest, allow_comma=False)
        if fp_main:
            intro_part, speech_part, rule_key = fp_main
            self._close_inferred_turn(parts)
            parts.append(
                f"<span class='turn-break'></span>"
                f"{self._render_text(intro_part.lstrip(), highlight_inquit=False)}"
            )
            self._open_inferred_turn(parts, rule_key, reason="1인칭 발화 동사 뒤 발화")
            self._process_narration_sentences(
                parts, speech_part.lstrip(), peek_after=peek_after, in_quote=in_quote
            )
            return

        # 2) 3인칭 서술 도입(—καὶ ὃς...) 또는 짧은 3인칭 반응(—ἔφη. / —οὐκ ἔφη. / —συνέφη ὁ Πρωταγόρας.)
        if is_narrative_opener(rest) or is_third_person_response(rest):
            self._close_inferred_turn(parts)
            self._reset_deeper_speakers(1)
            self.after_nested_said = True
            self.pending_dash_after_nested = False
            self.last_nested_ended_with_comma = False
            self._process_narration_sentences(
                parts, rest.lstrip(), peek_after=peek_after, force_break_first=True, in_quote=in_quote
            )
            return

        # 3) 외곽 청자 방백이면 서술문 유지
        if self._has_outer_vocative(rest) and not self._has_nested_vocative(rest):
            self._close_inferred_turn(parts)
            parts.append(f"<span class='turn-break'></span>{self._render_text(rest.lstrip(), highlight_inquit=False)}")
            return

        # 4) 줄표 뒤 비태그 과거 발화 -> (1차화자) + 밝은 회색 본문 (직전 줄표 제거)
        self._close_inferred_turn(parts)
        self._open_inferred_turn(parts, "dash_turn", reason="줄표 뒤 과거 발화 추정")
        self._process_narration_sentences(parts, rest.lstrip(), peek_after=peek_after, in_quote=in_quote)

    def _process_after_nested_first_piece(
        self,
        parts: list[str],
        piece: str,
        ended_with_comma: bool,
        preceded_by_dash: bool,
        peek_after: str = "",
        in_quote: bool = False,
    ) -> None:
        # A. </said> 바깥에 붙은 닫는 문장부호 분리 (예: φημί</said>.—πότερον οὖν...)
        if not preceded_by_dash:
            m_punct = LEADING_PUNCT_RE.match(piece)
            if m_punct:
                punct, after_punct = m_punct.groups()
                parts.append(esc(punct))
                if not after_punct:
                    return
                if not has_letters(after_punct):
                    if LEADING_DASH_RE.match(after_punct):
                        self.after_nested_said = True
                        self.pending_dash_after_nested = True
                    parts.append(self._render_text(after_punct, highlight_inquit=False))
                    return
                piece = after_punct

        # B. 선두 삽입구 분리 ('ἦ δʼ ὅς, ὁ Χαρμίδης,' / 'ἔφη ὁ Χαρμίδης,' / 'ἔφη.—...' 등 통합 처리)
        if not preceded_by_dash:
            inq_split = split_leading_inquit(piece)
            if inq_split:
                inquit_part, rest_after = inq_split
                parts.append(self._render_text(inquit_part, highlight_inquit=False))
                if not has_letters(rest_after):
                    if inquit_part.rstrip().endswith((".", ";")):
                        self.after_nested_said = True
                        self.last_nested_ended_with_comma = False
                        if LEADING_DASH_RE.match(rest_after):
                            self.pending_dash_after_nested = True
                    parts.append(self._render_text(rest_after, highlight_inquit=False))
                    return

                if (
                    self._is_active_fp_narrator()
                    and starts_with_first_person_report(inquit_part)
                    and inquit_part.rstrip().endswith((",", "·"))
                    and not LEADING_DASH_RE.match(rest_after)
                    and not is_narrative_opener(rest_after)
                    and not is_third_person_response(rest_after)
                ):
                    self._open_inferred_turn(
                        parts,
                        "inquit_continuation",
                        reason="1인칭 삽입구(ἦν δʼ ἐγώ·/ἔφην,) 뒤 연속 발화",
                        same_line=True,
                    )
                    self._process_narration_sentences(
                        parts, rest_after.lstrip(), peek_after=peek_after, in_quote=in_quote
                    )
                    return

                self._process_after_nested_first_piece(
                    parts,
                    rest_after,
                    ended_with_comma=False,
                    preceded_by_dash=False,
                    peek_after=peek_after,
                    in_quote=in_quote,
                )
                return

        # C. 줄표로 시작하거나 직전에 대기 중이던 줄표가 있는 경우
        if preceded_by_dash and not LEADING_DASH_RE.match(piece):
            piece = "—" + piece.lstrip()
        if LEADING_DASH_RE.match(piece):
            self._handle_dash_piece(parts, piece, peek_after=peek_after, in_quote=in_quote)
            return

        # D. 단독 발화 삽입구
        if is_short_inquit(piece):
            parts.append(self._render_text(piece, highlight_inquit=False))
            return

        # E. 앞 발화가 쉼표(,)로 끝나고 짧은 분사구 등이 문장을 마무리할 때 (예: ἥκει, στὰς παρʼ ἐμοί.)
        if ended_with_comma:
            sentences = SENTENCE_SPLIT_RE.split(piece)
            first_sent = sentences[0]
            words = clean_ws(first_sent).split()
            first_norm = strip_greek_diacritics(words[0]) if words else ""
            if len(words) <= 5 and first_norm not in NEW_CLAUSE_STARTERS and not has_parenthetical_fp_inquit(first_sent):
                parts.append(self._render_text(first_sent, highlight_inquit=False))
                if len(sentences) > 1:
                    rest_text = "".join(sentences[1:])
                    self._process_narration_sentences(
                        parts, rest_text, peek_after=peek_after, force_break_first=True, in_quote=in_quote
                    )
                return

        # F. 그 외: 1차 화자 혼잣말·서술문 또는 비줄표 1차 화자 발화
        self._process_narration_sentences(
            parts, piece, peek_after=peek_after, force_break_first=True, in_quote=in_quote
        )

    def _append_text_segment(
        self,
        parts: list[str],
        text: str | None,
        said_depth: int,
        peek_after: str = "",
        in_quote: bool = False,
    ) -> None:
        if not text:
            return

        # 중첩 발화 내부(said_depth >= 2)의 일반 텍스트: main speaker가 아닌 화자의 발화에서만 서술자 inquit 검정 복원
        if said_depth >= 2:
            parts.append(
                self._render_text(
                    text, highlight_inquit=self._should_highlight_inquit(said_depth, in_quote)
                )
            )
            return

        if said_depth != 1 or not self.has_nested_said:
            parts.append(self._render_text(text, highlight_inquit=False))
            return

        pieces = SENTENCE_DASH_SPLIT_RE.split(text)
        last_piece_idx = len(pieces) - 1

        for idx, piece in enumerate(pieces):
            if not piece:
                continue
            piece_peek = peek_after if idx == last_piece_idx else ""

            if idx == 0:
                if self.after_para_milestone:
                    if not has_letters(piece):
                        if LEADING_DASH_RE.match(piece):
                            self.pending_dash_after_nested = True
                        parts.append(self._render_text(piece, highlight_inquit=False))
                        continue
                    self.after_para_milestone = False
                    if LEADING_DASH_RE.match(piece):
                        self._handle_dash_piece(parts, piece, peek_after=piece_peek, in_quote=in_quote)
                        continue
                    if self._is_active_fp_narrator() and self._is_direct_speech_after_para(piece + piece_peek):
                        self._open_inferred_turn(parts, "para_start", reason="단락 전환 뒤 직접 발화 추정")
                        self._process_narration_sentences(
                            parts, piece.lstrip(), peek_after=piece_peek, in_quote=in_quote
                        )
                        continue
                    self._process_narration_sentences(parts, piece, peek_after=piece_peek, in_quote=in_quote)
                    continue

                if self.after_nested_said:
                    if not has_letters(piece):
                        if LEADING_DASH_RE.match(piece):
                            self.pending_dash_after_nested = True
                        parts.append(self._render_text(piece, highlight_inquit=False))
                        continue
                    self.after_nested_said = False
                    ended_with_comma = self.last_nested_ended_with_comma
                    preceded_by_dash = self.pending_dash_after_nested
                    self.last_nested_ended_with_comma = False
                    self.pending_dash_after_nested = False
                    self._process_after_nested_first_piece(
                        parts,
                        piece,
                        ended_with_comma=ended_with_comma,
                        preceded_by_dash=preceded_by_dash,
                        peek_after=piece_peek,
                        in_quote=in_quote,
                    )
                    continue

                if LEADING_DASH_RE.match(piece) and self.last_text_ended_with_sentence_punct:
                    self._handle_dash_piece(parts, piece, peek_after=piece_peek, in_quote=in_quote)
                    continue

                self._process_narration_sentences(parts, piece, peek_after=piece_peek, in_quote=in_quote)
            else:
                self._handle_dash_piece(parts, piece, peek_after=piece_peek, in_quote=in_quote)

    def _align_turn_breaks(self, html_str: str) -> str:
        nested_spk_lookahead = (
            r"(?=<span class='said-(?:l2|deep)'><span class='speaker-(?:nested|deep)'"
            r"|<span class='said-l2-inferred'><span class='speaker-self-inferred'"
            r"|<span class='speaker-self-inferred')"
        )

        # 1) [줄표] + [선택적 마일스톤] + [turn-break] + [중첩 화자] -> 줄표 제거
        html_str = re.sub(
            r"\s*<span class='orig-dash'>[^<]+</span>\s*"
            r"((?:<span class='milestone'[^>]*>[^<]+</span>\s*)*)"
            r"<span class='turn-break'></span>\s*"
            + nested_spk_lookahead,
            r"<span class='turn-break'></span>\1",
            html_str,
        )

        # 2) turn-break 없이 바로 중첩 화자 앞에 붙은 줄표도 제거
        html_str = re.sub(
            r"\s*<span class='orig-dash'>[^<]+</span>\s*" + nested_spk_lookahead,
            " ",
            html_str,
        )

        # 3) 일반 turn-break 앞의 마일스톤·본문 줄표는 새 줄 맨 앞으로 정렬
        html_str = re.sub(
            r"((?:<span class='orig-dash'>[^<]+</span>\s*)?(?:<span class='milestone'[^>]*>[^<]+</span>\s*)+)<span class='turn-break'></span>",
            r"<span class='turn-break'></span>\1",
            html_str,
        )
        html_str = re.sub(
            r"(<span class='orig-dash'>[^<]+</span>\s*)<span class='turn-break'></span>",
            r"<span class='turn-break'></span>\1",
            html_str,
        )

        # 4) 연속된 중복 turn-break 및 para-break 직후 불필요한 turn-break 정리
        html_str = re.sub(
            r"(?:<span class='turn-break'></span>\s*){2,}",
            "<span class='turn-break'></span>",
            html_str,
        )
        html_str = re.sub(
            r"<span class='para-break'></span>\s*<span class='turn-break'></span>",
            "<span class='para-break'></span>",
            html_str,
        )

        # 5) Speech 구분 제목 바로 앞의 중복 화자 표기 및 para-break / turn-break 정리
        html_str = re.sub(
            r"(?:<span class='(?:para|turn)-break'></span>\s*)*"
            r"<span class='speaker-top'[^>]*>\[[^\]]+\]</span>\s*"
            r"(?=<span class='speech-anchor-head[\s'])",
            "",
            html_str,
        )
        html_str = re.sub(
            r"(?:<span class='(?:para|turn)-break'></span>\s*)+(?=<span class='speech-anchor-head[\s'])",
            "",
            html_str,
        )

        # 6) 행의 첫글자로 남아 있는 대화 줄표(하이픈/대시) 제거 (문장 중간 삽입구 줄표는 유지)
        line_start_boundary = (
            r"(?:<p class='tei-p'>|<span class='(?:turn|para)-break'></span>"
            r"|<span class='speech-anchor-head'[^>]*>[^<]*</span>"
            r"|<h2 class='section-anchor-head'>[^<]*</h2>)"
        )
        line_start_prefix = (
            r"(?:\s*(?:"
            r"<span class='said-(?:l1|l2|l2-inferred|deep)'>"
            r"|<span class='milestone'[^>]*>[^<]+</span>"
            r"|<span class='speaker-(?:top|nested|deep|self-inferred)'[^>]*>[^<]+</span>"
            r"))*\s*"
        )
        line_start_dash_re = re.compile(
            rf"({line_start_boundary}{line_start_prefix})"
            r"<span class='orig-dash'>[^<]+</span>\s*"
        )
        while True:
            updated = line_start_dash_re.sub(r"\1", html_str)
            if updated == html_str:
                break
            html_str = updated

        return html_str

    def _find_first(self, parent: ET.Element, path_names: list[str]) -> ET.Element | None:
        curr = parent
        for name in path_names:
            found = None
            for child in curr:
                if local_name(child.tag) == name:
                    found = child
                    break
            if found is None:
                return None
            curr = found
        return curr

    def _find_all_children(self, parent: ET.Element | None, name: str) -> list[ET.Element]:
        if parent is None:
            return []
        return [c for c in parent if local_name(c.tag) == name]

    def _find_all_descendants(self, parent: ET.Element | None, name: str) -> list[ET.Element]:
        if parent is None:
            return []
        return [el for el in parent.iter() if local_name(el.tag) == name]

    def _collect_people_row(self, parent: ET.Element, tag_name: str) -> str:
        vals: list[str] = []
        for el in self._find_all_children(parent, tag_name):
            txt = extract_person_or_org_names(el)
            if txt:
                vals.append(txt)
        return ", ".join(dict.fromkeys(vals))

    def _format_resp_stmt(self, resp_el: ET.Element) -> str:
        resps = [
            full_text(c) for c in resp_el
            if local_name(c.tag) == "resp" and full_text(c)
        ]
        name_tags = {"persName", "name", "orgName"}
        names = [
            full_text(c) for c in resp_el
            if local_name(c.tag) in name_tags and full_text(c)
        ]
        if not names:
            names = [
                full_text(el) for el in resp_el.iter()
                if el is not resp_el and local_name(el.tag) in name_tags and full_text(el)
            ]

        resp_str = "; ".join(dict.fromkeys(resps))
        names_str = ", ".join(dict.fromkeys(names))
        if resp_str and names_str:
            return f"<strong>{esc(resp_str)}:</strong> {esc(names_str)}"
        if names_str:
            return esc(names_str)
        if resp_str:
            return esc(resp_str)
        return esc(full_text(resp_el))

    # ------------------------------------------------------------------
    # 1. teiHeader 메타데이터 정리 (English labels + ALEXANDREIA Press revision)
    # ------------------------------------------------------------------
    def extract_header(self) -> tuple[str, str]:
        header = self._find_first(self.root, ["teiHeader"])
        self.doc_title = self.xml_path.stem
        self.doc_author = ""
        if header is None:
            return self.doc_title, ""

        rows: list[tuple[str, str]] = []

        title_stmt = self._find_first(header, ["fileDesc", "titleStmt"])
        if title_stmt is not None:
            title_lines: list[str] = []
            for t in self._find_all_children(title_stmt, "title"):
                txt = full_text(t)
                if not txt:
                    continue
                if self.doc_title == self.xml_path.stem:
                    self.doc_title = txt
                t_type = t.attrib.get("type", "").strip()
                if t_type:
                    title_lines.append(f"{esc(txt)} <span class='meta-tag'>[{esc(t_type)}]</span>")
                else:
                    title_lines.append(esc(txt))
            if title_lines:
                rows.append(("Title", "<br>".join(title_lines)))

            authors = self._collect_people_row(title_stmt, "author")
            if authors:
                self.doc_author = authors
                rows.append(("Author", esc(authors)))

            editors: list[str] = []
            for ed in self._find_all_children(title_stmt, "editor"):
                txt = extract_person_or_org_names(ed)
                role = ed.attrib.get("role", "").strip()
                if txt:
                    editors.append(f"{txt} ({role})" if role else txt)
            if editors:
                rows.append(("Editor", esc(", ".join(dict.fromkeys(editors)))))

            sponsors = self._collect_people_row(title_stmt, "sponsor")
            if sponsors:
                rows.append(("Sponsor", esc(sponsors)))

            principals = self._collect_people_row(title_stmt, "principal")
            if principals:
                rows.append(("Principal", esc(principals)))

            funders = self._collect_people_row(title_stmt, "funder")
            if funders:
                rows.append(("Funder", esc(funders)))

            resp_lines = [
                f"<div class='meta-line'>{self._format_resp_stmt(r)}</div>"
                for r in self._find_all_children(title_stmt, "respStmt")
                if full_text(r)
            ]
            if resp_lines:
                rows.append(("Responsibility", "".join(resp_lines)))

        extent = self._find_first(header, ["fileDesc", "extent"])
        if extent is not None and full_text(extent):
            rows.append(("Extent", esc(full_text(extent))))

        pub_stmt = self._find_first(header, ["fileDesc", "publicationStmt"])
        if pub_stmt is not None:
            pub_lines: list[str] = []
            for tag_name, label in [
                ("publisher", "Publisher"),
                ("distributor", "Distributor"),
                ("authority", "Authority"),
                ("pubPlace", "Place"),
                ("date", "Date"),
                ("idno", "ID"),
                ("availability", "Availability"),
            ]:
                entries: list[str] = []
                for el in self._find_all_descendants(pub_stmt, tag_name):
                    txt = full_text(el)
                    if not txt:
                        continue
                    if tag_name == "idno":
                        id_type = el.attrib.get("type", "").strip()
                        entries.append(f"[{id_type}] {txt}" if id_type else txt)
                    else:
                        entries.append(txt)
                if entries:
                    val = " / ".join(dict.fromkeys(entries))
                    pub_lines.append(
                        f"<div class='meta-line'><strong>{esc(label)}:</strong> {esc(val)}</div>"
                    )
            if pub_lines:
                rows.append(("Publication", "".join(pub_lines)))

        source_desc = self._find_first(header, ["fileDesc", "sourceDesc"])
        if source_desc is not None:
            src_lines: list[str] = []
            for ch in source_desc:
                txt = full_text(ch)
                if txt:
                    src_lines.append(f"<div class='meta-line'>{esc(txt)}</div>")
            if src_lines:
                rows.append(("Source", "".join(src_lines)))
            elif full_text(source_desc):
                rows.append(("Source", esc(full_text(source_desc))))

        lang_usage = self._find_first(header, ["profileDesc", "langUsage"])
        if lang_usage is not None:
            langs = []
            for lg in self._find_all_children(lang_usage, "language"):
                ident = lg.attrib.get("ident", "").strip()
                txt = full_text(lg)
                langs.append(f"{txt} ({ident})" if ident and txt else (txt or ident))
            if langs:
                rows.append(("Language", esc(", ".join(dict.fromkeys(langs)))))

        today_str = date.today().isoformat()
        li_items = [
            f"<li><strong>{esc(today_str)} (ALEXANDREIA Press)</strong> "
            f"Edited and converted TEI XML to HTML.</li>"
        ]
        rev_desc = self._find_first(header, ["revisionDesc"])
        if rev_desc is not None:
            for ch in self._find_all_children(rev_desc, "change"):
                when = ch.attrib.get("when", "").strip()
                who = ch.attrib.get("who", "").lstrip("#").strip()
                desc = full_text(ch)
                meta = " ".join(x for x in [when, f"({who})" if who else ""] if x)
                li_items.append(f"<li><strong>{esc(meta)}</strong> {esc(desc)}</li>")

        rev_html = (
            f"<details class='rev-details'>"
            f"<summary>Revision History ({len(li_items)})</summary>"
            f"<ul>{''.join(li_items)}</ul></details>"
        )

        rows.append(("Dialogue Mode", esc(self.dialogue_mode)))
        rows.append(("File", esc(self.xml_path.name)))

        tr_html = "".join(
            f"<tr><th>{esc(k)}</th><td>{v}</td></tr>"
            for k, v in rows
        )
        header_html = (
            "<details class='header-card' open>"
            "<summary>Header Metadata (teiHeader)</summary>"
            f"<table class='meta-table'>{tr_html}</table>"
            f"{rev_html}"
            "</details>"
        )
        return self.doc_title, header_html

    # ------------------------------------------------------------------
    # 2. 본문 재귀 렌더링
    # ------------------------------------------------------------------
    def _render_quote_inner(self, elem: ET.Element, said_depth: int) -> str:
        parts: list[str] = []
        if elem.text:
            parts.append(self._render_text(elem.text, highlight_inquit=False))

        seen_verse_line = False
        for child in elem:
            ctag = local_name(child.tag)
            if ctag in ("l", "lg"):
                if seen_verse_line:
                    parts.append("<br>")
                seen_verse_line = True
            parts.append(self.render_elem(child, said_depth=said_depth, in_quote=True))
            if child.tail:
                parts.append(self._render_text(child.tail, highlight_inquit=False))

        return strip_inner_edge_spaces("".join(parts))

    def _make_unique_anchor(self, base: str) -> str:
        slug = re.sub(r"[^a-z0-9_-]+", "-", base.lower()).strip("-") or "sec"
        cand = slug
        idx = 2
        while cand in self.used_anchor_ids:
            cand = f"{slug}-{idx}"
            idx += 1
        self.used_anchor_ids.add(cand)
        return cand

    def _register_section_nav(self, anchor_id: str, label: str, tip: str = "") -> None:
        self.section_nav_items.append({"id": anchor_id, "label": label, "tip": tip})

    def render_children(
        self,
        elem: ET.Element,
        said_depth: int = 0,
        skip_label: bool = False,
        in_quote: bool = False,
        strip_leading_dash: bool = False,
        skip_first_head: bool = False,
    ) -> str:
        parts: list[str] = []
        children = list(elem)
        elem_text = elem.text or ""
        if strip_leading_dash and elem_text:
            m_ld = LEADING_DASH_RE.match(elem_text)
            if m_ld:
                elem_text = m_ld.group(4)

        prev_text = elem_text
        if elem_text:
            peek = self._peek_sentence_across_milestones(children, 0) if said_depth == 1 else ""
            self._append_text_segment(
                parts, elem_text, said_depth=said_depth, peek_after=peek, in_quote=in_quote
            )

        i = 0
        n = len(children)

        while i < n:
            child = children[i]
            ctag = local_name(child.tag)

            if skip_label and ctag == "label":
                if child.tail:
                    peek = self._peek_sentence_across_milestones(children, i + 1) if said_depth == 1 else ""
                    self._append_text_segment(
                        parts, child.tail, said_depth=said_depth, peek_after=peek, in_quote=in_quote
                    )
                prev_text = child.tail or ""
                i += 1
                continue

            if skip_first_head and ctag == "head":
                skip_first_head = False
                if child.tail:
                    peek = self._peek_sentence_across_milestones(children, i + 1) if said_depth == 1 else ""
                    self._append_text_segment(
                        parts, child.tail, said_depth=said_depth, peek_after=peek, in_quote=in_quote
                    )
                prev_text = child.tail or ""
                i += 1
                continue

            # <milestone unit="para"/> 처리:
            # 1) 현재 <p>/<said> 첫머리(본문 텍스트 출현 전)에 붙은 중복 para-break는 생략
            # 2) 다단락 연설이면 열린 추정 발화를 끊지 않고 유지
            if is_para_milestone(child):
                has_content_before = any(
                    has_letters(re.sub(r"<span class='milestone'[^>]*>[^<]*</span>|<[^>]+>", "", p))
                    for p in parts
                )
                if not has_content_before:
                    self.after_para_milestone = True
                    if child.tail:
                        peek = self._peek_sentence_across_milestones(children, i + 1) if said_depth == 1 else ""
                        self._append_text_segment(
                            parts, child.tail, said_depth=said_depth, peek_after=peek, in_quote=in_quote
                        )
                    prev_text = child.tail or ""
                    i += 1
                    continue

                if said_depth == 1 and self.in_inferred_nested_turn:
                    if self._should_continue_inferred_across_para(children, i):
                        parts.append("<span class='para-break'></span>")
                        if child.tail:
                            peek = self._peek_sentence_across_milestones(children, i + 1)
                            self._append_text_segment(
                                parts, child.tail, said_depth=said_depth, peek_after=peek, in_quote=in_quote
                            )
                        prev_text = child.tail or ""
                        i += 1
                        continue
                    else:
                        self._close_inferred_turn(parts)

                self._reset_deeper_speakers(said_depth)
                self.after_nested_said = False
                self.pending_dash_after_nested = False
                self.after_para_milestone = True
                parts.append("<span class='para-break'></span>")
                if child.tail:
                    peek = self._peek_sentence_across_milestones(children, i + 1) if said_depth == 1 else ""
                    self._append_text_segment(
                        parts, child.tail, said_depth=said_depth, peek_after=peek, in_quote=in_quote
                    )
                prev_text = child.tail or ""
                i += 1
                continue

            # 블록/발화 전환 태그 진입 전 열려 있던 추정 중첩 발화 닫기
            if said_depth == 1 and self.in_inferred_nested_turn:
                if ctag in ("said", "p", "ab", "div", "head", "sp"):
                    self._close_inferred_turn(parts)

            # <cit> 바로 뒤에 공백만 두고 <bibl>이 오면 「...」 안쪽 끝으로 흡수
            if not in_quote and ctag == "cit":
                cit_inner = strip_inner_edge_spaces(
                    self.render_children(child, said_depth=said_depth, in_quote=True)
                )
                last_node = child
                j = i + 1
                while j < n and not (last_node.tail or "").strip() and local_name(children[j].tag) == "bibl":
                    cit_inner += self.render_elem(children[j], said_depth=said_depth, in_quote=True)
                    last_node = children[j]
                    j += 1
                parts.append(f"<span class='tei-cit'>「{cit_inner}」</span>")
                if last_node.tail:
                    peek = self._peek_sentence_across_milestones(children, j) if said_depth == 1 else ""
                    self._append_text_segment(
                        parts, last_node.tail, said_depth=said_depth, peek_after=peek, in_quote=in_quote
                    )
                prev_text = last_node.tail or ""
                i = j
                continue

            # 단독 <quote>/<lg> + 인접 <quote>/<lg> + <bibl>을 하나의 인용 블록으로 묶음
            if not in_quote and ctag in ("quote", "lg"):
                block_parts = [self._render_quote_inner(child, said_depth=said_depth)]
                last_node = child
                j = i + 1

                while j < n and not (last_node.tail or "").strip() and local_name(children[j].tag) in ("quote", "lg"):
                    block_parts.append(" " + self._render_quote_inner(children[j], said_depth=said_depth))
                    last_node = children[j]
                    j += 1

                while j < n and not (last_node.tail or "").strip() and local_name(children[j].tag) == "bibl":
                    block_parts.append(self.render_elem(children[j], said_depth=said_depth, in_quote=True))
                    last_node = children[j]
                    j += 1

                parts.append(f"<span class='tei-quote standalone'>{''.join(block_parts)}</span>")
                if last_node.tail:
                    peek = self._peek_sentence_across_milestones(children, j) if said_depth == 1 else ""
                    self._append_text_segment(
                        parts, last_node.tail, said_depth=said_depth, peek_after=peek, in_quote=in_quote
                    )
                prev_text = last_node.tail or ""
                i = j
                continue

            # <q>가 문장 내 인용으로 시작하고 바로 뒤 연속 발화가 이어지는 경우
            if ctag == "q" and said_depth == 1 and not self.in_inferred_nested_turn:
                q_who = parse_who_attr(child.attrib.get("who", ""))
                is_embedded = (not q_who) and is_embedded_quote_intro(prev_text)
                if (
                    not q_who
                    and self._is_active_fp_narrator()
                    and not is_embedded
                    and not is_term_mention_before_q(prev_text)
                    and is_continuation_speech_after_q(child.tail or "")
                ):
                    self._open_inferred_turn(parts, "embedded_q_turn", reason="문장 내 인용으로 시작하는 중첩 발화")
                    q_inner = strip_inner_edge_spaces(
                        self.render_children(child, said_depth=2, in_quote=True)
                    )
                    parts.append(f"<span class='tei-q-inner'>«{q_inner}»</span>")
                    if child.tail:
                        peek = self._peek_sentence_across_milestones(children, i + 1)
                        self._append_text_segment(
                            parts, child.tail, said_depth=said_depth, peek_after=peek, in_quote=in_quote
                        )
                    prev_text = child.tail or ""
                    i += 1
                    continue

            parts.append(
                self.render_elem(
                    child,
                    said_depth=said_depth,
                    in_quote=in_quote,
                    prev_text=prev_text,
                    next_tail=child.tail or "",
                )
            )
            if child.tail:
                peek = self._peek_sentence_across_milestones(children, i + 1) if said_depth == 1 else ""
                self._append_text_segment(
                    parts, child.tail, said_depth=said_depth, peek_after=peek, in_quote=in_quote
                )
            prev_text = child.tail or ""
            i += 1

        if local_name(elem.tag) in ("said", "p", "ab", "div", "body") and self.in_inferred_nested_turn:
            self._close_inferred_turn(parts)

        return "".join(parts)

    def render_elem(
        self,
        elem: ET.Element,
        said_depth: int = 0,
        in_quote: bool = False,
        prev_text: str = "",
        next_tail: str = "",
    ) -> str:
        tag = local_name(elem.tag)

        # ---- 1) milestone: page 버림, section 등 n은 {n} (+ Apology Speech 1/2/3 표기) ----
        if tag == "milestone":
            unit = elem.attrib.get("unit", "").strip().lower()
            if unit == "para":
                return "<span class='para-break'></span>"
            n_val = elem.attrib.get("n", "").strip()
            if unit in ("page", "speech") or not n_val:
                return ""
            if self.is_apology and not re.fullmatch(r"\d+[a-e](?:[-–]\d*[a-e])?", n_val.lower()):
                return ""
            if unit == "book":
                anchor_id = self._make_unique_anchor(f"book-{n_val}")
                label = f"Book {n_val}"
                self._register_section_nav(anchor_id, label)
                return f"<span class='speech-anchor-head' id='{esc(anchor_id)}'>{esc(label)}</span>"
            self.current_stephanus = n_val
            tip = f"milestone ({format_attrs(elem)})"
            ms_html = f"<span class='milestone' data-tip='{esc(tip)}'>{{{esc(n_val)}}}</span> "
            if self.is_apology:
                sp_info = APOLOGY_SPEECH_MILESTONES.get(n_val.lower())
                if sp_info and sp_info[0] not in self.emitted_speech_ids:
                    sp_id, sp_label, sp_range = sp_info
                    is_first_speech = not self.emitted_speech_ids
                    self.emitted_speech_ids.add(sp_id)
                    self.used_anchor_ids.add(sp_id)
                    self._register_section_nav(sp_id, sp_label, tip=sp_range)

                    speaker = self.active_speaker_by_depth.get(1) or "Σωκράτης"
                    self.last_speaker_by_depth[1] = speaker
                    self._reset_deeper_speakers(1)

                    first_cls = " is-first" if is_first_speech else ""
                    sp_head = (
                        f"<span class='speech-anchor-head{first_cls}' id='{esc(sp_id)}'>"
                        f"{esc(sp_label)}</span>"
                    )
                    spk_html = (
                        f"<span class='speaker-top' data-tip='speaker ({esc(speaker)})'>"
                        f"[{esc(speaker)}]</span> "
                    )
                    return sp_head + spk_html + ms_html
            return ms_html

        # ---- 2) said: 따옴표 없이 화자 표기 + 명도 대비로 구분 ----
        if tag == "said":
            next_depth = said_depth + 1
            who = parse_who_attr(elem.attrib.get("who", ""))

            label_el = next((c for c in elem if local_name(c.tag) == "label"), None)
            label_txt = full_text(label_el) if label_el is not None else ""
            speaker = who or label_txt
            skip_label = bool(label_el is not None and speaker)

            prev_active = self.active_speaker_by_depth.get(next_depth)
            if speaker:
                self.active_speaker_by_depth[next_depth] = speaker
            else:
                self.active_speaker_by_depth.pop(next_depth, None)

            show_speaker = False
            if speaker:
                prev_speaker = self.last_speaker_by_depth.get(next_depth)
                if speaker != prev_speaker:
                    show_speaker = True
                    self.last_speaker_by_depth[next_depth] = speaker
                    self._reset_deeper_speakers(next_depth)
            else:
                self.last_speaker_by_depth.pop(next_depth, None)
                self._reset_deeper_speakers(next_depth)

            self.after_nested_said = False
            self.pending_dash_after_nested = False
            self.after_para_milestone = False
            self.in_inferred_nested_turn = False
            self._reset_last_text_state()

            inner = strip_inner_edge_spaces(
                self.render_children(
                    elem,
                    said_depth=next_depth,
                    skip_label=skip_label,
                    in_quote=in_quote,
                    strip_leading_dash=(next_depth >= 2),
                )
            )

            if prev_active is not None:
                self.active_speaker_by_depth[next_depth] = prev_active
            else:
                self.active_speaker_by_depth.pop(next_depth, None)

            if next_depth >= 2:
                self.after_nested_said = True
                self.pending_dash_after_nested = False
                self.last_nested_ended_with_comma = full_text(elem).rstrip().endswith(",")
            else:
                self.after_nested_said = False
                self.pending_dash_after_nested = False
                self.after_para_milestone = False
                self.last_nested_ended_with_comma = False
                self.in_inferred_nested_turn = False

            tip = f"said (depth={next_depth}" + (f", {format_attrs(elem)}" if elem.attrib else "") + ")"
            turn_break = "<span class='turn-break'></span>" if show_speaker else ""

            if next_depth == 1:
                spk_html = (
                    f"<span class='speaker-top' data-tip='{esc(tip)}'>[{esc(speaker)}]</span> "
                    if show_speaker else ""
                )
                return f"{turn_break}<span class='said-l1'>{spk_html}{inner}</span>"
            elif next_depth == 2:
                spk_html = (
                    f"<span class='speaker-nested' data-tip='{esc(tip)}'>({esc(speaker)})</span> "
                    if show_speaker else ""
                )
                return f"{turn_break}<span class='said-l2'>{spk_html}{inner}</span>"
            else:
                spk_html = (
                    f"<span class='speaker-deep' data-tip='{esc(tip)}'>({esc(speaker)})</span> "
                    if show_speaker else ""
                )
                return f"{turn_break}<span class='said-deep'>{spk_html}{inner}</span>"

        # ---- 3) q: 열린 중첩 발화 내부(«...») vs 독립 1차 화자 중첩 발화(따옴표 없음) ----
        if tag == "q":
            if said_depth == 1 and self.in_inferred_nested_turn:
                inner = strip_inner_edge_spaces(
                    self.render_children(elem, said_depth=2, in_quote=True)
                )
                return f"<span class='tei-q-inner'>«{inner}»</span>"

            q_type = elem.attrib.get("type", "").strip().lower()
            q_who = parse_who_attr(elem.attrib.get("who", ""))
            outer_speaker = self.active_speaker_by_depth.get(1, "")

            is_embedded = (not q_who) and is_embedded_quote_intro(prev_text)

            is_nested_speech_q = False
            if (
                self.has_nested_said
                and not is_embedded
                and said_depth == 1
                and (q_who or self._is_active_fp_narrator())
            ):
                if q_who or q_type == "spoken":
                    is_nested_speech_q = True
                elif q_type in ("emph", ""):
                    if starts_with_first_person_report(next_tail):
                        is_nested_speech_q = True
                    elif not is_term_mention_before_q(prev_text):
                        is_nested_speech_q = True

            if is_nested_speech_q:
                speaker = q_who or outer_speaker
                show_speaker = False
                if speaker and self.last_speaker_by_depth.get(2) != speaker:
                    show_speaker = True
                    self.last_speaker_by_depth[2] = speaker
                    self._reset_deeper_speakers(2)

                prev_active_d2 = self.active_speaker_by_depth.get(2)
                if speaker:
                    self.active_speaker_by_depth[2] = speaker
                else:
                    self.active_speaker_by_depth.pop(2, None)

                self.after_nested_said = False
                self.pending_dash_after_nested = False
                self.after_para_milestone = False
                self.in_inferred_nested_turn = False
                self._reset_last_text_state()
                inner = strip_inner_edge_spaces(
                    self.render_children(elem, said_depth=2, in_quote=in_quote)
                )

                if prev_active_d2 is not None:
                    self.active_speaker_by_depth[2] = prev_active_d2
                else:
                    self.active_speaker_by_depth.pop(2, None)
                self.after_nested_said = True
                self.pending_dash_after_nested = False
                self.last_nested_ended_with_comma = full_text(elem).rstrip().endswith(",")

                tip = (
                    f"q ({format_attrs(elem)}"
                    + (f", 1차 화자 중첩 발화={speaker}" if not q_who and speaker else "")
                    + ")"
                )
                turn_break = "<span class='turn-break'></span>" if show_speaker else ""
                spk_html = (
                    f"<span class='speaker-nested' data-tip='{esc(tip)}'>({esc(speaker)})</span> "
                    if show_speaker else ""
                )
                return f"{turn_break}<span class='said-l2'>{spk_html}{inner}</span>"

            # 문장 내 인용·용어 강조는 이중 꺾쇠(«...») 유지
            inner = strip_inner_edge_spaces(
                self.render_children(elem, said_depth=said_depth, in_quote=True)
            )
            return f"<span class='tei-q'>«{inner}»</span>"

        # ---- 4) cit / quote / lg / l / bibl ----
        if tag == "cit":
            inner = strip_inner_edge_spaces(
                self.render_children(elem, said_depth=said_depth, in_quote=True)
            )
            return f"<span class='tei-cit'>「{inner}」</span>"

        if tag == "bibl":
            txt = full_text(elem)
            n_val = elem.attrib.get("n", "").strip()
            display = txt or n_val
            if not display:
                return ""
            tip = f"bibl ({format_attrs(elem)})" if elem.attrib else "bibl"
            return f" <span class='tei-bibl' data-tip='{esc(tip)}'>({esc(display)})</span>"

        if tag == "quote":
            inner = self._render_quote_inner(elem, said_depth=said_depth)
            if not in_quote:
                return f"<span class='tei-quote standalone'>{inner}</span>"
            return f"<span class='tei-quote'>{inner}</span>"

        if tag == "lg":
            inner = self._render_quote_inner(elem, said_depth=said_depth)
            if not in_quote:
                return f"<span class='tei-quote standalone'>{inner}</span>"
            return f"<span class='tei-lg'>{inner}</span>"

        if tag == "l":
            n_val = elem.attrib.get("n", "").strip()
            n_badge = f"<span class='line-num'>{esc(n_val)}</span> " if n_val else ""
            inner = strip_inner_edge_spaces(
                self.render_children(elem, said_depth=said_depth, in_quote=in_quote)
            )
            return f"<span class='verse-line'>{n_badge}{inner}</span>"

        # ---- 5) 삭제·추가·교체·보충·잉여 ----
        if tag == "subst":
            tip = f"subst (교체: 삭제 후 추가) {format_attrs(elem)}".strip()
            inner = self.render_children(elem, said_depth=said_depth, in_quote=in_quote)
            return f"<span class='tei-subst' data-tip='{esc(tip)}'>{inner}</span>"

        if tag == "del":
            tip = f"del (삭제/제거) {format_attrs(elem)}".strip()
            inner = self.render_children(elem, said_depth=said_depth, in_quote=in_quote)
            return f"<span class='tei-del' data-tip='{esc(tip)}'><span class='crit-br'>[</span>{inner}<span class='crit-br'>]</span></span>"

        if tag == "add":
            tip = f"add (추가/보충) {format_attrs(elem)}".strip()
            inner = self.render_children(elem, said_depth=said_depth, in_quote=in_quote)
            return f"<span class='tei-add' data-tip='{esc(tip)}'><span class='crit-br'>⟨</span>{inner}<span class='crit-br'>⟩</span></span>"

        if tag == "supplied":
            reason = elem.attrib.get("reason", "").lower()
            br_l, br_r = ("[", "]") if "lost" in reason else ("⟨", "⟩")
            tip = f"supplied (편집자 보충) {format_attrs(elem)}".strip()
            inner = self.render_children(elem, said_depth=said_depth, in_quote=in_quote)
            return f"<span class='tei-supplied' data-tip='{esc(tip)}'><span class='crit-br'>{br_l}</span>{inner}<span class='crit-br'>{br_r}</span></span>"

        if tag == "surplus":
            tip = f"surplus (잉여·중복 제거 표시) {format_attrs(elem)}".strip()
            inner = self.render_children(elem, said_depth=said_depth, in_quote=in_quote)
            return f"<span class='tei-surplus' data-tip='{esc(tip)}'><span class='crit-br'>{{</span>{inner}<span class='crit-br'>}}</span></span>"

        if tag == "restore":
            tip = f"restore (삭제 후 복원) {format_attrs(elem)}".strip()
            inner = self.render_children(elem, said_depth=said_depth, in_quote=in_quote)
            return f"<span class='tei-restore' data-tip='{esc(tip)}'>{inner}</span>"

        if tag == "retrace":
            tip = f"retrace (덧씀) {format_attrs(elem)}".strip()
            inner = self.render_children(elem, said_depth=said_depth, in_quote=in_quote)
            return f"<span class='tei-retrace' data-tip='{esc(tip)}'>{inner}</span>"

        if tag in ("addSpan", "delSpan", "damageSpan"):
            names = {"addSpan": "+추가 시작", "delSpan": "-삭제 시작", "damageSpan": "훼손 시작"}
            tip = f"{tag} ({format_attrs(elem)})"
            return f"<span class='tei-span-mark' data-tip='{esc(tip)}'>[{names[tag]}]</span>"

        if tag == "anchor":
            xml_id = elem.attrib.get("{http://www.w3.org/XML/1998/namespace}id") or elem.attrib.get("id", "")
            if xml_id and xml_id in self.span_targets:
                return f"<span class='tei-span-mark' data-tip='anchor id={esc(xml_id)}'>[{esc(self.span_targets[xml_id])}]</span>"
            return ""

        if tag == "metamark":
            tip = f"metamark (지시 기호) {format_attrs(elem)}".strip()
            inner = self.render_children(elem, said_depth=said_depth, in_quote=in_quote) or "※"
            return f"<span class='tei-metamark' data-tip='{esc(tip)}'>{inner}</span>"

        if tag == "transpose":
            tip = f"transpose (어순 전치 지시) {format_attrs(elem)}".strip()
            return f"<span class='tei-span-mark' data-tip='{esc(tip)}'>[⇄전치]</span>"

        # ---- 6) choice (sic/corr, orig/reg, abbr/expan) ----
        if tag == "choice":
            orig_el = corr_el = None
            orig_tag = corr_tag = ""
            for ch in elem:
                ct = local_name(ch.tag)
                if ct in ("sic", "orig", "abbr"):
                    orig_el, orig_tag = ch, ct
                elif ct in ("corr", "reg", "expan"):
                    corr_el, corr_tag = ch, ct

            if orig_el is not None and corr_el is not None:
                orig_html = self.render_children(orig_el, said_depth=said_depth, in_quote=in_quote)
                corr_html = self.render_children(corr_el, said_depth=said_depth, in_quote=in_quote)
                tip = (
                    f"choice | {corr_tag}: {full_text(corr_el)} / "
                    f"{orig_tag}: {full_text(orig_el)} (click to toggle / 클릭하여 전환)"
                )
                return (
                    f"<span class='tei-choice' data-tip='{esc(tip)}' "
                    f"onclick=\"this.classList.toggle('flipped')\">"
                    f"<span class='choice-corr'>{corr_html}</span>"
                    f"<span class='choice-orig'>{orig_html}</span>"
                    f"</span>"
                )
            return self.render_children(elem, said_depth=said_depth, in_quote=in_quote)

        if tag in ("sic", "corr", "orig", "reg", "abbr", "expan", "am", "ex"):
            tip = f"{tag} {format_attrs(elem)}".strip()
            inner = self.render_children(elem, said_depth=said_depth, in_quote=in_quote)
            if tag == "ex":
                return f"<span class='tei-ex' data-tip='{esc(tip)}'>({inner})</span>"
            return f"<span class='tei-{tag}' data-tip='{esc(tip)}'>{inner}</span>"

        # ---- 7) 결손·훼손·판독 불확실·여백 ----
        if tag == "gap":
            reason = elem.attrib.get("reason", "결손")
            qty = elem.attrib.get("quantity", "")
            unit = elem.attrib.get("unit", "")
            extent = elem.attrib.get("extent", "")
            detail = f"{qty} {unit}".strip() or extent or reason
            tip = f"gap (결손) {format_attrs(elem)}".strip()
            return f"<span class='tei-gap' data-tip='{esc(tip)}'>[…{esc(detail)}]</span>"

        if tag == "damage":
            tip = f"damage (물리적 훼손) {format_attrs(elem)}".strip()
            inner = self.render_children(elem, said_depth=said_depth, in_quote=in_quote)
            return f"<span class='tei-damage' data-tip='{esc(tip)}'>{inner}</span>"

        if tag == "unclear":
            tip = f"unclear (판독 불확실) {format_attrs(elem)}".strip()
            inner = self.render_children(elem, said_depth=said_depth, in_quote=in_quote)
            return f"<span class='tei-unclear' data-tip='{esc(tip)}'>{inner}</span>"

        if tag == "space":
            tip = f"space (사본 여백 vacat) {format_attrs(elem)}".strip()
            return f"<span class='tei-space' data-tip='{esc(tip)}'>[vacat]</span>"

        # ---- 8) 비평 장치 (app: lem + rdg) ----
        if tag == "app":
            lem_el = next((c for c in elem if local_name(c.tag) == "lem"), None)
            rdg_els = [c for c in elem if local_name(c.tag) == "rdg"]
            lem_html = self.render_children(lem_el, said_depth=said_depth, in_quote=in_quote) if lem_el is not None else ""
            rdg_parts = []
            for r in rdg_els:
                wit = r.attrib.get("wit", "").strip()
                resp = r.attrib.get("resp", "").strip()
                src = " ".join(x for x in [wit, resp] if x)
                rdg_txt = full_text(r) or "(생략)"
                rdg_parts.append(f"{rdg_txt} [{src}]" if src else rdg_txt)
            tip = "app (rdg): " + (" ; ".join(rdg_parts) if rdg_parts else "none")
            return f"<span class='tei-app' data-tip='{esc(tip)}'>{lem_html}</span>"

        # ---- 9) 주석 (note) ----
        if tag == "note":
            idx = len(self.notes) + 1
            note_txt = full_text(elem)
            meta = format_attrs(elem)
            self.notes.append({"idx": str(idx), "text": note_txt, "meta": meta})
            preview = note_txt if len(note_txt) <= 180 else note_txt[:180] + "…"
            tip = f"Note {idx}" + (f" ({meta})" if meta else "") + f": {preview}"
            return (
                f"<a href='#fn-{idx}' id='fnref-{idx}' class='tei-note-ref' "
                f"data-tip='{esc(tip)}'>[n.{idx}]</a>"
            )

        # ---- 10) 구조 요소 ----
        if tag in ("p", "ab"):
            self._reset_last_text_state()
            inner = self.render_children(elem, said_depth=said_depth, in_quote=in_quote)
            return f"<p class='tei-p'>{inner}</p>\n"

        if tag == "head":
            return ""

        if tag == "div":
            div_subtype = elem.attrib.get("subtype", "").strip().lower()
            div_type = elem.attrib.get("type", "").strip().lower()
            n_val = elem.attrib.get("n", "").strip()

            kind = ""
            if div_subtype == "book" or div_type == "book":
                kind = "book"
            elif div_subtype == "letter" or div_type == "letter":
                kind = "letter"

            if kind and n_val:
                prefix = "Book" if kind == "book" else "Letter"
                label = f"{prefix} {n_val}"
                anchor_id = self._make_unique_anchor(f"{kind}-{n_val}")
                self._register_section_nav(anchor_id, label)

                # 새 Book/Letter 시작 시 화자 표시 상태 초기화
                self.last_speaker_by_depth.clear()
                self.after_nested_said = False
                self.pending_dash_after_nested = False
                self.after_para_milestone = False
                self.in_inferred_nested_turn = False
                self._reset_last_text_state()

                heading_html = f"<h2 class='section-anchor-head'>{esc(label)}</h2>\n"

                inner = self.render_children(
                    elem,
                    said_depth=said_depth,
                    in_quote=in_quote,
                )
                return f"<section class='tei-div tei-book-div' id='{esc(anchor_id)}'>\n{heading_html}{inner}</section>\n"

            inner = self.render_children(elem, said_depth=said_depth, in_quote=in_quote)
            return f"<section class='tei-div'>{inner}</section>\n"

        if tag == "sp":
            inner = self.render_children(elem, said_depth=said_depth, in_quote=in_quote)
            return f"<div class='tei-sp'>{inner}</div>\n"

        if tag == "speaker":
            inner = strip_inner_edge_spaces(
                self.render_children(elem, said_depth=said_depth, in_quote=in_quote)
            )
            return f"<span class='speaker-top'>[{inner}]</span> "

        if tag == "pb":
            n_val = elem.attrib.get("n", "").strip()
            return f"<span class='tei-pb' data-tip='pb (저본 쪽 나눔) {esc(format_attrs(elem))}'>|p.{esc(n_val)}|</span>" if n_val else ""

        if tag == "lb":
            return "<span class='tei-lb' data-tip='lb (저본 줄 바꿈)'>/</span>"

        if tag == "foreign":
            tip = f"foreign ({format_attrs(elem)})"
            return f"<em class='tei-foreign' data-tip='{esc(tip)}'>{self.render_children(elem, said_depth=said_depth, in_quote=in_quote)}</em>"

        if tag == "emph":
            return f"<em class='tei-emph'>{self.render_children(elem, said_depth=said_depth, in_quote=in_quote)}</em>"

        if tag == "hi":
            rend = elem.attrib.get("rend", "").lower()
            cls = "tei-hi-italic" if "ital" in rend else "tei-hi"
            return f"<span class='{cls}'>{self.render_children(elem, said_depth=said_depth, in_quote=in_quote)}</span>"

        return self.render_children(elem, said_depth=said_depth, in_quote=in_quote)

    def build_footnotes_html(self) -> str:
        if not self.notes:
            return ""
        items = []
        for n in self.notes:
            meta_html = f" <span class='fn-meta'>({esc(n['meta'])})</span>" if n["meta"] else ""
            items.append(
                f"<li id='fn-{n['idx']}'>"
                f"<span class='fn-text'>{esc(n['text'])}</span>{meta_html} "
                f"<a href='#fnref-{n['idx']}' class='fn-back'>↩</a></li>"
            )
        return f"<section class='footnotes'><h3>Notes / 주석</h3><ol>{''.join(items)}</ol></section>"

    def format_audit_report(self) -> str:
        lines = [
            f"=== {self.xml_path.name} ({self.doc_title}) ===",
            f"  Mode: {self.dialogue_mode} (depth-1 speakers: {len(self.depth1_speakers)}, nested <said>: {self.nested_said_count})",
            f"  1st-person narrators: {', '.join(sorted(self.first_person_narrators)) or '-'}",
            f"  Inferred turns by rule: {dict(self.rule_counts) or '{}'}",
            f"  Level-1 inquits restored inside nested speech: {self.inquit_restored_count}",
            f"  Borderline narration sentences (check if needed): {len(self.audit_flags)}",
        ]
        for fl in self.audit_flags:
            lines.append(f"    [{fl['sec']}] ({fl['reason']}) {fl['text']}")
        return "\n".join(lines)

    def get_perseus_source_info(self) -> tuple[str, str, str]:
        return parse_perseus_file_info(self.xml_path.name)

    def build_perseus_citation_html(self) -> str:
        """Perseus 재사용 지침에 맞는 표준 서지 표기 + 공식 홈페이지 링크 생성."""
        header = self._find_first(self.root, ["teiHeader"])
        author = self.doc_author or "Plato"
        editor = ""
        monogr_title = "Platonis Opera"
        pub_place = "Oxford"
        publisher = "Clarendon Press"
        pub_date = "1900–1907"

        if header is not None:
            title_stmt = self._find_first(header, ["fileDesc", "titleStmt"])
            if title_stmt is not None:
                eds = [
                    extract_person_or_org_names(ed)
                    for ed in self._find_all_children(title_stmt, "editor")
                    if extract_person_or_org_names(ed)
                ]
                if eds:
                    editor = ", ".join(dict.fromkeys(eds))

            source_desc = self._find_first(header, ["fileDesc", "sourceDesc"])
            if source_desc is not None:
                monogr = None
                for el in source_desc.iter():
                    if local_name(el.tag) == "monogr":
                        monogr = el
                        break
                if monogr is not None:
                    mt = next(
                        (full_text(c) for c in monogr if local_name(c.tag) == "title" and full_text(c)),
                        "",
                    )
                    if mt:
                        monogr_title = mt
                    if not editor:
                        ed_m = next(
                            (extract_person_or_org_names(c) for c in monogr if local_name(c.tag) == "editor" and extract_person_or_org_names(c)),
                            "",
                        )
                        if ed_m:
                            editor = ed_m
                    imprint = next((c for c in monogr if local_name(c.tag) == "imprint"), None)
                    if imprint is not None:
                        pp = next((full_text(c) for c in imprint if local_name(c.tag) == "pubPlace" and full_text(c)), "")
                        pb = next((full_text(c) for c in imprint if local_name(c.tag) == "publisher" and full_text(c)), "")
                        dt = next((full_text(c) for c in imprint if local_name(c.tag) == "date" and full_text(c)), "")
                        if pp:
                            pub_place = pp
                        if pb:
                            publisher = pb
                        if dt:
                            pub_date = dt

        if not editor:
            editor = "John Burnet"

        pub_info = ", ".join(x for x in [f"{pub_place}: {publisher}" if pub_place and publisher else (pub_place or publisher), pub_date] if x)
        return (
            f"{esc(author)}, <em>{esc(self.doc_title)}</em>, in <em>{esc(monogr_title)}</em>, "
            f"ed. {esc(editor)} ({esc(pub_info)}). "
            f"Perseus Digital Library "
            f"(<a href=\"{esc(PERSEUS_SITE_URL)}\" target=\"_blank\" rel=\"noopener noreferrer\">{esc(PERSEUS_SITE_URL)}</a>)."
        )

    def build_section_nav_html(self) -> str:
        """Book / Letter / Speech 빠른 이동 바 HTML 생성 (해당 구분이 있는 문서에만 출력)."""
        if not self.section_nav_items:
            return ""
        btns: list[str] = []
        for item in self.section_nav_items:
            tip_attr = f" data-tip='{esc(item['tip'])}'" if item.get("tip") else ""
            btns.append(
                f"<a class='sec-nav-btn' href='#{esc(item['id'])}' "
                f"data-target='{esc(item['id'])}'{tip_attr}>{esc(item['label'])}</a>"
            )
        return (
            "\n    <nav class='section-nav-bar' id='sectionNavBar' aria-label='Section navigation'>\n"
            "      " + "\n      ".join(btns) + "\n"
            "    </nav>"
        )

    def convert(self, index_href: str = "index.html") -> str:
        doc_title, header_html = self.extract_header()
        body_el = self._find_first(self.root, ["text", "body"])
        if body_el is None:
            body_el = self._find_first(self.root, ["text"]) or self.root

        initial_depth = 0
        if self.unframed_narrator:
            initial_depth = 1
            self.active_speaker_by_depth[1] = self.unframed_narrator

        if "Ἀπολογία" in doc_title:
            self.is_apology = True

        body_html = self.render_children(body_el, said_depth=initial_depth)
        body_html = self._align_turn_breaks(body_html)

        # Apology에 17a milestone이 없는 예외 XML 대비: Speech 1을 본문 선두에 보완
        if self.is_apology and "speech-1" not in self.emitted_speech_ids and self.emitted_speech_ids:
            self.emitted_speech_ids.add("speech-1")
            self.section_nav_items.insert(0, {"id": "speech-1", "label": "Speech 1", "tip": "17a–35d"})
            body_html = (
                "<span class='speech-anchor-head is-first' id='speech-1'>Speech 1</span>"
                "<span class='speaker-top' data-tip='speaker (Σωκράτης)'>[Σωκράτης]</span> "
                + body_html
            )

        footnotes_html = self.build_footnotes_html()
        section_nav_html = self.build_section_nav_html()

        tlg_id, canonical_xml, perseus_url = self.get_perseus_source_info()
        citation_html = self.build_perseus_citation_html()
        encoded_index = quote_href(index_href)
        perseus_label = f"PerseusDL ({tlg_id or 'tlg0059'} @ {PERSEUS_COMMIT_SHORT})"

        return (
            HTML_TEMPLATE
            .replace("__SITE_TITLE__", esc(SITE_TITLE))
            .replace("__SITE_SUBTITLE_PREFIX__", esc(SITE_SUBTITLE_PREFIX))
            .replace("__TITLE__", esc(doc_title))
            .replace("__INDEX_HREF__", esc(encoded_index))
            .replace("__CITATION_HTML__", citation_html)
            .replace("__PERSEUS_URL__", esc(perseus_url))
            .replace("__PERSEUS_LABEL__", esc(perseus_label))
            .replace("__PERSEUS_SITE_URL__", esc(PERSEUS_SITE_URL))
            .replace("__THIS_REPO_URL__", esc(THIS_REPO_URL))
            .replace("__HEADER__", header_html)
            .replace("__SECTION_NAV__", section_nav_html)
            .replace("__BODY__", body_html)
            .replace("__FOOTNOTES__", footnotes_html)
        )


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="el">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>__TITLE__ — __SITE_TITLE__</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;600&family=Noto+Serif:ital,wght@0,400;0,600;1,400&display=swap" rel="stylesheet">
<style>
  :root {
    --bg: #faf9f6;
    --paper: #ffffff;
    --ink: #111111;
    --text: #1f2328;
    --muted: #5e6670;
    --border: #e4e0d5;
    --accent: #2c4a6e;
    --accent-soft: #eef3f8;
    --nested-speaker: #767676;
    --nested-text: #858585;
  }
  * { box-sizing: border-box; }
  html { scroll-behavior: smooth; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--ink);
    font-family: "Gentium Plus", "New Athena Unicode", "Palatino Linotype", "Noto Serif", "Times New Roman", serif;
    line-height: 1.9;
    font-size: 18px;
    -webkit-font-smoothing: antialiased;
  }

  /* index.html과 통일된 상단 사이트 헤더 */
  .site-header-wrap {
    max-width: 880px;
    margin: 0 auto;
    padding: 1.75rem 1.25rem 0;
    font-family: "Noto Sans KR", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    line-height: 1.5;
  }
  .site-header {
    border-bottom: 2px solid var(--accent);
    padding-bottom: 1.05rem;
  }
  .header-top {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    justify-content: space-between;
    gap: 0.85rem;
  }
  .site-header h1 {
    margin: 0;
    font-family: "Noto Serif", Georgia, "Times New Roman", serif;
    font-size: 1.9rem;
    font-weight: 600;
    letter-spacing: -0.01em;
    color: var(--text);
  }
  .site-header h1 a {
    color: inherit;
    text-decoration: none;
  }
  .site-header h1 a:hover {
    color: var(--accent);
  }
  .site-header .subtitle {
    margin: 0.25rem 0 0;
    color: var(--muted);
    font-size: 0.94rem;
    font-family: "Noto Serif", "Noto Sans KR", Georgia, serif;
  }
  .site-header .subtitle a {
    color: var(--accent);
    text-decoration: none;
  }
  .site-header .subtitle a:hover {
    text-decoration: underline;
  }
  .site-header .subtitle .crumb-sep {
    margin: 0 0.35rem;
    color: #9aa1a9;
  }
  .site-header .subtitle .crumb-current {
    color: var(--text);
    font-weight: 600;
  }
  .sources {
    margin-top: 0.85rem;
    padding-top: 0.7rem;
    border-top: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    font-size: 0.82rem;
    color: var(--muted);
  }
  .source-row {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 0.45rem;
  }
  .source-label {
    font-weight: 600;
    color: var(--text);
    min-width: 128px;
  }
  .source-val {
    flex: 1;
    min-width: 200px;
  }
  .sources a {
    color: var(--accent);
    text-decoration: none;
    word-break: break-all;
  }
  .sources a:hover {
    text-decoration: underline;
  }

  /* 스크롤 시 상단 고정 툴바 */
  .toolbar {
    position: sticky;
    top: 0;
    z-index: 60;
    margin-top: 1rem;
    background: rgba(250, 249, 246, 0.96);
    backdrop-filter: blur(6px);
    border-top: 1px solid var(--border);
    border-bottom: 1px solid var(--border);
    padding: 9px 20px;
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
    font-family: "Noto Sans KR", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 13px;
  }
  .toolbar-inner {
    max-width: 880px;
    width: 100%;
    margin: 0 auto;
    display: flex;
    flex-wrap: wrap;
    gap: 7px;
    align-items: center;
  }
  .toolbar button {
    border: 1px solid #c9c4b8;
    background: #fff;
    color: var(--text);
    padding: 4px 10px;
    border-radius: 6px;
    cursor: pointer;
    font-size: 12.5px;
    font-family: inherit;
    line-height: 1.4;
  }
  .toolbar button.active {
    background: var(--accent);
    color: #fff;
    border-color: var(--accent);
  }
  .toolbar .title-mini {
    font-family: "Noto Serif", Georgia, serif;
    font-size: 1.25rem;
    font-weight: 700;
    line-height: 1.3;
    margin-right: auto;
    color: var(--text);
  }

  .container {
    max-width: 880px;
    margin: 22px auto 64px;
    padding: 34px 44px;
    background: var(--paper);
    border: 1px solid var(--border);
    border-radius: 10px;
    box-shadow: 0 2px 10px rgba(0,0,0,0.03);
  }
  .header-card, .legend-card {
    font-family: "Noto Sans KR", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 13.5px;
    line-height: 1.6;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 12px 16px;
    margin-bottom: 18px;
    background: #faf9f5;
  }
  .header-card summary, .legend-card summary {
    font-weight: 700;
    cursor: pointer;
    color: var(--text);
  }
  .meta-table {
    width: 100%;
    border-collapse: collapse;
    margin-top: 10px;
  }
  .meta-table th, .meta-table td {
    text-align: left;
    vertical-align: top;
    padding: 6px 8px;
    border-top: 1px solid #ebe8e0;
  }
  .meta-table th { width: 150px; color: #525860; font-weight: 600; }
  .meta-line { margin-bottom: 3px; }
  .meta-line:last-child { margin-bottom: 0; }
  .meta-tag { color: #6b7280; font-size: 0.88em; }
  .rev-details { margin-top: 10px; }
  .rev-details ul { margin: 6px 0 0 18px; padding: 0; }

  /* 이중 언어 범례 */
  .legend-lang-block {
    margin-top: 10px;
    padding-top: 10px;
    border-top: 1px solid #ebe8e0;
  }
  .legend-grid {
    display: flex;
    flex-wrap: wrap;
    gap: 7px 14px;
  }
  .legend-cit {
    border-left: 3px solid #9ca3af;
    padding-left: 6px;
  }

  /* 범례와 본문 사이의 섹션(Book / Speech / Letter) 빠른 이동 바 — 스크롤 시 상단 툴바 바로 아래 고정 */
  .section-nav-bar {
    position: sticky;
    top: calc(var(--toolbar-h, 46px) - 1px);
    z-index: 40;
    margin: 0 -44px 22px;
    padding: 9px 44px;
    background: rgba(250, 249, 245, 0.97);
    backdrop-filter: blur(6px);
    border-top: 1px solid var(--border);
    border-bottom: 1px solid var(--border);
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
    align-items: center;
    font-family: "Noto Sans KR", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 12px;
    line-height: 1.4;
    transition: box-shadow 0.15s ease;
  }
  .section-nav-bar.is-stuck {
    box-shadow: 0 3px 10px rgba(0, 0, 0, 0.06);
  }
  .sec-nav-btn {
    display: inline-block;
    padding: 3px 8.5px;
    border: 1px solid #d2cdc2;
    border-radius: 6px;
    background: #ffffff;
    color: var(--text);
    text-decoration: none;
    font-weight: 500;
    white-space: nowrap;
    transition: background-color 0.14s ease, border-color 0.14s ease, color 0.14s ease;
  }
  .sec-nav-btn:hover {
    background: var(--accent-soft);
    border-color: var(--accent);
    color: var(--accent);
  }
  .sec-nav-btn.active {
    background: var(--accent);
    border-color: var(--accent);
    color: #ffffff;
  }

  /* 본문 내 Book / Letter / Speech 구분 제목 */
  .tei-book-div {
    scroll-margin-top: calc(var(--sticky-offset, 96px) + 14px);
  }
  .section-anchor-head,
  .speech-anchor-head {
    display: block;
    font-family: "Noto Serif", Georgia, serif;
    font-size: 1.28em;
    font-weight: 600;
    line-height: 1.35;
    color: var(--accent);
    margin: 1.8em 0 0.75em;
    padding-bottom: 5px;
    border-bottom: 1.5px solid var(--border);
    scroll-margin-top: calc(var(--sticky-offset, 96px) + 14px);
  }
  .tei-book-div:first-of-type > .section-anchor-head,
  .speech-anchor-head.is-first {
    margin-top: 0.35em;
  }
  .speech-range {
    font-family: "Noto Sans KR", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 0.72em;
    font-weight: 500;
    color: var(--muted);
    margin-left: 0.45em;
  }

  /* 본문 기본 요소 */
  .tei-head {
    font-size: 1.35em;
    margin: 1.4em 0 0.6em;
    border-bottom: 1px solid var(--border);
    padding-bottom: 4px;
  }
  .tei-p { margin: 0 0 1.15em; text-align: justify; }

  .turn-break {
    display: block;
    height: 0.35em;
  }
  .para-break {
    display: block;
    height: 0.9em;
  }
  .tei-p > .turn-break:first-child,
  .tei-div > .turn-break:first-child,
  .tei-p > .para-break:first-child {
    display: none;
  }

  /* 스테파누스 절 번호: 연한 파랑 */
  .milestone {
    font-family: ui-monospace, "Consolas", monospace;
    font-size: 0.78em;
    font-weight: 700;
    color: #5b9bd5;
    background: #f3f8ff;
    padding: 1px 5px;
    border-radius: 4px;
    margin-right: 3px;
    vertical-align: 1px;
  }

  /* 1차 발화·서술: 검정 / 중첩 화자 (): #767676 / 중첩 발화 본문: 밝은 회색(#858585) */
  .said-l1 {
    color: var(--ink);
  }
  .said-l2, .said-l2-inferred, .said-deep {
    color: var(--nested-text);
  }
  /* 중첩 발화 내부의 서술자 삽입구 (ἦν δʼ ἐγώ, ἦ δʼ ὅς, ὁ Χαρμίδης, ἔφη ὁ Χαρμίδης 등) */
  .inquit-l1 {
    color: var(--ink);
  }
  .speaker-top {
    font-weight: 700;
    color: #000000;
  }
  .speaker-nested, .speaker-deep {
    font-weight: 700;
    color: var(--nested-speaker);
  }
  .speaker-self-inferred {
    font-weight: 700;
    color: var(--nested-speaker);
    border-bottom: 1.5px dotted #9ca3af;
  }
  body.hide-inferred .speaker-self-inferred { display: none; }

  /* 인용(1차·중첩 발화 공통): 배경 없이 들여쓰기 + 왼쪽 세로선, 출처(bibl)는 끝 같은 줄 */
  .tei-cit,
  .tei-quote.standalone {
    display: block;
    margin: 0.65em 0 0.65em 1.4em;
    padding: 0.15em 0 0.15em 0.9em;
    background: transparent;
    border-left: 3px solid #9ca3af;
  }
  .tei-bibl {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 0.82em;
    color: #6b7280;
    white-space: nowrap;
  }
  .verse-line {
    display: inline;
  }
  .line-num {
    font-size: 0.75em;
    color: #8b949e;
    margin-right: 4px;
  }

  /* 비평·편집 태그 시각화 */
  .tei-subst {
    border: 1px dashed #94a3b8;
    border-radius: 4px;
    padding: 0 3px;
    background: #f8fafc;
  }
  .tei-del {
    color: #991b1b;
    background: #fef2f2;
    text-decoration: line-through;
    padding: 0 2px;
    border-radius: 3px;
  }
  .tei-surplus {
    color: #9a3412;
    background: #fff7ed;
    text-decoration: line-through wavy #ea580c;
    padding: 0 2px;
    border-radius: 3px;
  }
  .tei-add {
    color: #166534;
    background: #f0fdf4;
    border-bottom: 1.5px solid #22c55e;
    padding: 0 2px;
    border-radius: 3px;
  }
  .tei-supplied {
    color: #1d4ed8;
    background: #eff6ff;
    border-bottom: 1.5px dotted #3b82f6;
    padding: 0 2px;
    border-radius: 3px;
  }
  .tei-restore {
    background: #ecfeff;
    border-bottom: 3px double #0891b2;
    padding: 0 2px;
  }
  .tei-retrace {
    background: #fefce8;
    border-bottom: 1.5px solid #ca8a04;
  }
  .tei-choice {
    border-bottom: 2px dotted #0d9488;
    background: #f0fdfa;
    cursor: pointer;
    padding: 0 2px;
    border-radius: 3px;
  }
  .tei-choice .choice-orig { display: none; color: #b45309; background: #fffbeb; }
  .tei-choice.flipped .choice-corr { display: none; }
  .tei-choice.flipped .choice-orig { display: inline; }

  .tei-gap, .tei-space, .tei-span-mark, .tei-metamark {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Malgun Gothic", sans-serif;
    font-size: 0.78em;
    color: #475569;
    background: #f1f5f9;
    border: 1px solid #cbd5e1;
    border-radius: 4px;
    padding: 0 4px;
    margin: 0 2px;
  }
  .tei-damage {
    background: #fef9c3;
    text-decoration: underline wavy #d97706;
  }
  .tei-unclear {
    color: #4b5563;
    border-bottom: 2px dotted #9ca3af;
  }
  .tei-app {
    border-bottom: 2px dotted #9333ea;
    background: #faf5ff;
    padding: 0 2px;
    border-radius: 3px;
  }
  .tei-note-ref {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Malgun Gothic", sans-serif;
    font-size: 0.72em;
    vertical-align: super;
    color: #b91c1c;
    text-decoration: none;
    margin-left: 1px;
  }
  .tei-pb, .tei-lb {
    display: none;
    font-size: 0.75em;
    color: #9ca3af;
    margin: 0 3px;
  }

  /* 순수 읽기 모드 */
  body.clean-mode .tei-del,
  body.clean-mode .tei-surplus,
  body.clean-mode .tei-note-ref,
  body.clean-mode .tei-span-mark,
  body.clean-mode .crit-br { display: none; }

  body.clean-mode .tei-add,
  body.clean-mode .tei-supplied,
  body.clean-mode .tei-subst,
  body.clean-mode .tei-choice,
  body.clean-mode .tei-app,
  body.clean-mode .tei-damage,
  body.clean-mode .tei-unclear,
  body.clean-mode .tei-restore,
  body.clean-mode .tei-retrace {
    background: transparent;
    border: none;
    text-decoration: none;
    color: inherit;
    padding: 0;
  }

  body.hide-del .tei-del,
  body.hide-del .tei-surplus { display: none; }

  #floating-tip {
    position: fixed;
    z-index: 9999;
    max-width: 360px;
    background: #1f2328;
    color: #fff;
    padding: 7px 11px;
    border-radius: 6px;
    font-family: "Noto Sans KR", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 12.5px;
    line-height: 1.45;
    pointer-events: none;
    opacity: 0;
    transition: opacity 0.12s ease;
    box-shadow: 0 4px 14px rgba(0,0,0,0.22);
  }
  #floating-tip.visible { opacity: 1; }

  .footnotes {
    margin-top: 42px;
    padding-top: 18px;
    border-top: 1px solid var(--border);
    font-size: 0.86em;
    color: #374151;
  }
  .fn-meta { color: #6b7280; font-size: 0.9em; }
  .fn-back { text-decoration: none; color: var(--accent); margin-left: 4px; }

  .doc-footer {
    max-width: 880px;
    margin: 0 auto 48px;
    padding: 1rem 1.25rem 0;
    border-top: 1px solid var(--border);
    font-family: "Noto Sans KR", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 0.82rem;
    color: var(--muted);
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 0.5rem 1.25rem;
  }
  .doc-footer a {
    color: var(--accent);
    text-decoration: none;
  }
  .doc-footer a:hover {
    text-decoration: underline;
  }

  @media (max-width: 680px) {
    .site-header-wrap { padding: 1.25rem 1rem 0; }
    .site-header h1 { font-size: 1.55rem; }
    .toolbar .title-mini { font-size: 1.08rem; }
    .container { margin: 14px 10px 44px; padding: 20px 18px; }
    .section-nav-bar { margin: 0 -18px 18px; padding: 8px 18px; }
    .source-label { min-width: auto; }
  }

  @media print {
    .toolbar, .section-nav-bar, #floating-tip { display: none !important; }
    .container { box-shadow: none; border: none; padding: 0; margin: 12px 0; }
  }
</style>
</head>
<body>
  <div class="site-header-wrap">
    <header class="site-header">
      <div class="header-top">
        <div>
          <h1><a href="__INDEX_HREF__">__SITE_TITLE__</a></h1>
          <p class="subtitle">
            <a href="__INDEX_HREF__">__SITE_SUBTITLE_PREFIX__</a>
            <span class="crumb-sep">&gt;</span>
            <span class="crumb-current">__TITLE__</span>
          </p>
        </div>
      </div>

      <div class="sources">
        <div class="source-row">
          <span class="source-label">Credit</span>
          <span class="source-val">__CITATION_HTML__</span>
        </div>
        <div class="source-row">
          <span class="source-label">Original Source</span>
          <span class="source-val"><a href="__PERSEUS_URL__" target="_blank" rel="noopener noreferrer">__PERSEUS_URL__</a></span>
        </div>
        <div class="source-row">
          <span class="source-label">This Repository</span>
          <span class="source-val"><a href="__THIS_REPO_URL__" target="_blank" rel="noopener noreferrer">__THIS_REPO_URL__</a></span>
        </div>
      </div>
    </header>
  </div>

  <div class="toolbar">
    <div class="toolbar-inner">
      <span class="title-mini">__TITLE__</span>
      <button type="button" onclick="toggleMode('clean-mode', this)">순수 읽기 / Clean</button>
      <button type="button" onclick="toggleMode('hide-inferred', this)">추정 화자 숨김 / Hide inferred</button>
      <button type="button" onclick="toggleMode('hide-del', this)">삭제 숨김 / Hide del</button>
    </div>
  </div>

  <main class="container">
    __HEADER__

    <details class="legend-card">
      <summary>Legend / 범례 (Hover for TEI attributes / 마우스를 올리면 상세 속성이 표시됩니다)</summary>

      <div class="legend-lang-block">
        <div class="legend-grid">
          <span><span class="milestone">{312a}</span> Stephanus section</span>
          <span><span class="speaker-top">[Speaker]</span> Primary speech / narration</span>
          <span><span class="said-l2"><span class="speaker-nested">(Speaker)</span> Nested speech</span></span>
          <span><span class="said-l2-inferred"><span class="speaker-self-inferred">(Speaker)</span> Inferred nested speech (untagged)</span></span>
          <span><span class="said-l2"><span class="inquit-l1">ἦν δʼ ἐγώ / ἔφη</span> Narrator interjection (inquit)</span></span>
          <span><span class="said-l2-inferred">«...»</span> Inline quotation / term mention</span>
          <span><span class="legend-cit">「Citation <span class="tei-bibl">(bibl)</span>」</span></span>
          <span><span class="tei-del">[del]</span> Deletion</span>
          <span><span class="tei-surplus">{surplus}</span> Surplus</span>
          <span><span class="tei-add">⟨add⟩</span> Addition</span>
          <span><span class="tei-supplied">⟨supplied⟩</span> Editorial supply</span>
          <span><span class="tei-choice"><span class="choice-corr">choice</span></span> Original / correction (click)</span>
          <span><span class="tei-app">app</span> Apparatus variants</span>
          <span><span class="tei-gap">[…gap]</span> Lacuna</span>
          <span><span class="tei-damage">damage</span> Physical damage</span>
          <span><span class="tei-unclear">unclear</span> Unclear reading</span>
        </div>
      </div>

      <div class="legend-lang-block">
        <div class="legend-grid">
          <span><span class="milestone">{312a}</span> 스테파누스 절</span>
          <span><span class="speaker-top">[화자]</span> 1차 발화·서술</span>
          <span><span class="said-l2"><span class="speaker-nested">(화자)</span> 중첩 발화</span></span>
          <span><span class="said-l2-inferred"><span class="speaker-self-inferred">(화자)</span> 추정 중첩 발화 (태그 없음)</span></span>
          <span><span class="said-l2"><span class="inquit-l1">ἦν δʼ ἐγώ / ἔφη</span> 서술자 삽입구 (inquit)</span></span>
          <span><span class="said-l2-inferred">«...»</span> 문장 내 인용·용어 강조</span>
          <span><span class="legend-cit">「인용문 <span class="tei-bibl">(출처)</span>」</span></span>
          <span><span class="tei-del">[del]</span> 삭제</span>
          <span><span class="tei-surplus">{surplus}</span> 잉여</span>
          <span><span class="tei-add">⟨add⟩</span> 추가</span>
          <span><span class="tei-supplied">⟨supplied⟩</span> 편집자 보충</span>
          <span><span class="tei-choice"><span class="choice-corr">choice</span></span> 원문·교정 전환 (클릭)</span>
          <span><span class="tei-app">app</span> 사본 이독</span>
          <span><span class="tei-gap">[…gap]</span> 결손</span>
          <span><span class="tei-damage">damage</span> 훼손</span>
          <span><span class="tei-unclear">unclear</span> 판독 불확실</span>
        </div>
      </div>
    </details>__SECTION_NAV__

    <article class="document-body">
      __BODY__
    </article>

    __FOOTNOTES__
  </main>

  <footer class="doc-footer">
    <a href="__INDEX_HREF__">← Back to Index (__SITE_TITLE__)</a>
    <span>
      <a href="__PERSEUS_SITE_URL__" target="_blank" rel="noopener noreferrer">Perseus Digital Library</a>
      ·
      <a href="__PERSEUS_URL__" target="_blank" rel="noopener noreferrer">__PERSEUS_LABEL__</a>
      ·
      <a href="__THIS_REPO_URL__" target="_blank" rel="noopener noreferrer">classicaholic/Plato-Dialogues</a>
    </span>
  </footer>

  <div id="floating-tip"></div>

  <script>
    function toggleMode(cls, btn) {
      document.body.classList.toggle(cls);
      btn.classList.toggle("active");
    }

    const tipBox = document.getElementById("floating-tip");
    document.addEventListener("mouseover", (e) => {
      const target = e.target.closest("[data-tip]");
      if (!target) return;
      tipBox.textContent = target.getAttribute("data-tip");
      tipBox.classList.add("visible");
    });
    document.addEventListener("mousemove", (e) => {
      if (!tipBox.classList.contains("visible")) return;
      const x = Math.min(e.clientX + 14, window.innerWidth - tipBox.offsetWidth - 16);
      const y = Math.min(e.clientY + 18, window.innerHeight - tipBox.offsetHeight - 16);
      tipBox.style.left = x + "px";
      tipBox.style.top = y + "px";
    });
    document.addEventListener("mouseout", (e) => {
      const target = e.target.closest("[data-tip]");
      if (target) tipBox.classList.remove("visible");
    });

    const toolbarEl = document.querySelector(".toolbar");
    const secNavEl = document.getElementById("sectionNavBar");

    function syncStickyMetrics() {
      const tbH = toolbarEl ? Math.round(toolbarEl.getBoundingClientRect().height) : 0;
      const snH = secNavEl ? Math.round(secNavEl.getBoundingClientRect().height) : 0;
      document.documentElement.style.setProperty("--toolbar-h", tbH + "px");
      document.documentElement.style.setProperty("--sticky-offset", (tbH + snH) + "px");
    }

    syncStickyMetrics();
    window.addEventListener("resize", syncStickyMetrics);
    if (typeof ResizeObserver !== "undefined") {
      const ro = new ResizeObserver(syncStickyMetrics);
      if (toolbarEl) ro.observe(toolbarEl);
      if (secNavEl) ro.observe(secNavEl);
    }

    if (secNavEl) {
      const navBtns = Array.from(secNavEl.querySelectorAll(".sec-nav-btn[data-target]"));
      const targets = navBtns
        .map((btn) => ({ btn, el: document.getElementById(btn.getAttribute("data-target")) }))
        .filter((item) => item.el);

      function updateActiveSection() {
        const tbH = toolbarEl ? toolbarEl.getBoundingClientRect().height : 0;
        const snRect = secNavEl.getBoundingClientRect();
        secNavEl.classList.toggle("is-stuck", snRect.top <= tbH + 1);

        const threshold = tbH + snRect.height + 28;
        let current = targets[0] || null;
        for (const item of targets) {
          if (item.el.getBoundingClientRect().top <= threshold) {
            current = item;
          } else {
            break;
          }
        }
        navBtns.forEach((b) => b.classList.toggle("active", Boolean(current && b === current.btn)));
      }

      updateActiveSection();
      window.addEventListener("scroll", updateActiveSection, { passive: true });
      window.addEventListener("resize", updateActiveSection);
    }
  </script>
</body>
</html>
"""


def build_index_html(entries: list[dict[str, str]], folder_name: str = "") -> str:
    """4열 시기별 목차(Early / Middle / Late / Spurious) index.html 생성."""
    by_tlg: dict[str, dict[str, str]] = {}
    unmatched: list[dict[str, str]] = []

    for e in entries:
        tlg_id = e.get("tlg_id", "")
        if tlg_id and tlg_id not in by_tlg:
            by_tlg[tlg_id] = e
        else:
            unmatched.append(e)

    known_tlg_ids = {
        tlg_id
        for _, _, _, items in PLATO_CATALOGUE_SECTIONS
        for tlg_id, _, _ in items
    }
    extra_entries = [
        e for tid, e in by_tlg.items() if tid not in known_tlg_ids
    ] + unmatched
    extra_entries.sort(key=lambda x: (x.get("en_title") or x.get("title") or x.get("src") or "").lower())

    columns_html: list[str] = []
    source_list_rows: list[str] = []

    for sec_id, en_title, ko_title, spec_items in PLATO_CATALOGUE_SECTIONS:
        sec_entries: list[tuple[str, str | None, dict[str, str]]] = []
        for tlg_id, label_en, alt_en in spec_items:
            if tlg_id in by_tlg:
                sec_entries.append((label_en, alt_en, by_tlg[tlg_id]))

        if sec_id == "spurious" and extra_entries:
            for ex in extra_entries:
                fallback_en = Path(ex.get("src", ex.get("href", ""))).stem
                sec_entries.append((fallback_en, None, ex))

        cards: list[str] = []
        for idx, (label_en, alt_en, item) in enumerate(sec_entries, 1):
            href = quote_href(item["href"])
            grc = item.get("title", "")
            tlg_id = item.get("tlg_id", "")
            src_name = item.get("src", "")
            perseus_url = item.get("perseus_url", PERSEUS_FOLDER_PERMALINK)
            canonical_xml = item.get("canonical_xml", src_name)

            if alt_en:
                alt_span = f' <span class="alt-name">/ {esc(alt_en)}</span>'
                search_str = f"{label_en} {alt_en} {grc} {tlg_id} {src_name}".lower()
                src_label = f"{label_en} ({alt_en})"
            else:
                alt_span = ""
                search_str = f"{label_en} {grc} {tlg_id} {src_name}".lower()
                src_label = label_en

            cards.append(f"""          <li class="work-item" data-search="{esc(search_str)}">
            <a class="work-card" href="{esc(href)}">
              <span class="work-num">{idx:02d}</span>
              <div class="work-body">
                <div class="work-top">
                  <span class="work-en">{esc(label_en)}{alt_span}</span>
                  <span class="work-tlg">{esc(tlg_id)}</span>
                </div>
                <div class="work-grc" lang="grc">{esc(grc)}</div>
              </div>
            </a>
          </li>""")

            source_list_rows.append(
                f"          <li><strong>{esc(src_label)}</strong> "
                f"(<span lang=\"grc\">{esc(grc)}</span>) — "
                f"<a href=\"{esc(perseus_url)}\" target=\"_blank\" rel=\"noopener noreferrer\">{esc(canonical_xml)}</a></li>"
            )

        columns_html.append(f"""      <section class="column" id="{sec_id}">
        <div class="column-header">
          <div>
            <h2>{esc(en_title)}</h2>
            <div class="ko-title">{esc(ko_title)}</div>
          </div>
          <span class="count">{len(sec_entries)}</span>
        </div>
        <ol class="work-list">
{chr(10).join(cards)}
        </ol>
      </section>""")

    index_citation_html = (
        f"Plato, <em>Platonis Opera</em>, ed. John Burnet (Oxford: Clarendon Press, 1900–1907). "
        f"Perseus Digital Library "
        f"(<a href=\"{esc(PERSEUS_SITE_URL)}\" target=\"_blank\" rel=\"noopener noreferrer\">{esc(PERSEUS_SITE_URL)}</a>)."
    )

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{esc(SITE_TITLE)}</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;600&family=Noto+Serif:ital,wght@0,400;0,600;1,400&display=swap" rel="stylesheet">
  <style>
    :root {{
      --bg: #faf9f6;
      --surface: #ffffff;
      --border: #e4e0d5;
      --border-hover: #2c4a6e;
      --text: #1f2328;
      --text-muted: #5e6670;
      --accent: #2c4a6e;
      --accent-soft: #eef3f8;
      --greek: #333840;
      --num: #8c959f;
      --shadow: 0 1px 2px rgba(0, 0, 0, 0.03);
      --shadow-hover: 0 3px 10px rgba(44, 74, 110, 0.10);
    }}

    * {{
      box-sizing: border-box;
    }}

    html {{
      scroll-behavior: smooth;
    }}

    body {{
      margin: 0;
      padding: 0;
      background-color: var(--bg);
      color: var(--text);
      font-family: "Noto Sans KR", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
    }}

    .container {{
      max-width: 1360px;
      margin: 0 auto;
      padding: 2rem 1.25rem 3.5rem;
    }}

    header {{
      border-bottom: 2px solid var(--accent);
      padding-bottom: 1.15rem;
      margin-bottom: 1.5rem;
    }}

    .header-top {{
      display: flex;
      flex-wrap: wrap;
      align-items: flex-end;
      justify-content: space-between;
      gap: 1rem;
    }}

    header h1 {{
      margin: 0;
      font-family: "Noto Serif", Georgia, "Times New Roman", serif;
      font-size: 1.9rem;
      font-weight: 600;
      letter-spacing: -0.01em;
      color: var(--text);
    }}

    header .subtitle {{
      margin: 0.25rem 0 0;
      color: var(--text-muted);
      font-size: 0.94rem;
      font-family: "Noto Serif", "Noto Sans KR", Georgia, serif;
    }}

    .search-box {{
      width: 280px;
      max-width: 100%;
    }}

    .search-box input {{
      width: 100%;
      padding: 0.45rem 0.85rem;
      border: 1px solid var(--border);
      border-radius: 8px;
      background: var(--surface);
      color: var(--text);
      font-size: 0.88rem;
      font-family: inherit;
      outline: none;
      transition: border-color 0.15s ease, box-shadow 0.15s ease;
    }}

    .search-box input:focus {{
      border-color: var(--accent);
      box-shadow: 0 0 0 3px rgba(44, 74, 110, 0.12);
    }}

    .sources {{
      margin-top: 0.9rem;
      padding-top: 0.75rem;
      border-top: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      gap: 0.25rem;
      font-size: 0.82rem;
      color: var(--text-muted);
    }}

    .source-row {{
      display: flex;
      flex-wrap: wrap;
      align-items: baseline;
      gap: 0.45rem;
    }}

    .source-label {{
      font-weight: 600;
      color: var(--text);
      min-width: 128px;
    }}

    .source-val {{
      flex: 1;
      min-width: 200px;
    }}

    .sources a {{
      color: var(--accent);
      text-decoration: none;
      word-break: break-all;
    }}

    .sources a:hover {{
      text-decoration: underline;
    }}

    .columns-grid {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 1.15rem;
      align-items: start;
    }}

    .column {{
      background: rgba(255, 255, 255, 0.55);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 0.95rem 0.85rem;
    }}

    .column.hidden {{
      display: none;
    }}

    .column-header {{
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 0.5rem;
      border-bottom: 2px solid var(--accent);
      padding-bottom: 0.6rem;
      margin-bottom: 0.8rem;
    }}

    .column-header h2 {{
      margin: 0;
      font-family: "Noto Serif", Georgia, serif;
      font-size: 1.12rem;
      font-weight: 600;
      color: var(--accent);
      line-height: 1.25;
    }}

    .column-header .ko-title {{
      margin-top: 0.15rem;
      font-size: 0.84rem;
      font-weight: 500;
      color: var(--text-muted);
    }}

    .column-header .count {{
      font-size: 0.78rem;
      font-weight: 600;
      color: var(--accent);
      background: var(--accent-soft);
      padding: 0.15rem 0.5rem;
      border-radius: 999px;
      flex-shrink: 0;
    }}

    .work-list {{
      list-style: none;
      margin: 0;
      padding: 0;
      display: flex;
      flex-direction: column;
      gap: 0.5rem;
    }}

    .work-item.hidden {{
      display: none;
    }}

    .work-card {{
      display: flex;
      align-items: flex-start;
      gap: 0.55rem;
      padding: 0.62rem 0.72rem;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 7px;
      text-decoration: none;
      color: inherit;
      box-shadow: var(--shadow);
      transition: transform 0.14s ease, border-color 0.14s ease, box-shadow 0.14s ease;
    }}

    .work-card:hover {{
      transform: translateY(-1px);
      border-color: var(--border-hover);
      box-shadow: var(--shadow-hover);
    }}

    .work-num {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.75rem;
      color: var(--num);
      padding-top: 0.18rem;
      flex-shrink: 0;
      user-select: none;
    }}

    .work-body {{
      flex: 1;
      min-width: 0;
    }}

    .work-top {{
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 0.4rem;
    }}

    .work-en {{
      font-family: "Noto Serif", Georgia, serif;
      font-size: 0.96rem;
      font-weight: 600;
      color: var(--text);
      line-height: 1.3;
    }}

    .alt-name {{
      font-size: 0.78rem;
      font-weight: 400;
      color: var(--text-muted);
    }}

    .work-tlg {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.71rem;
      color: var(--text-muted);
      flex-shrink: 0;
    }}

    .work-grc {{
      margin-top: 0.15rem;
      font-family: "Noto Serif", "Gentium Plus", "Palatino Linotype", "Times New Roman", serif;
      font-size: 0.92rem;
      color: var(--greek);
    }}

    .empty-msg {{
      display: none;
      text-align: center;
      padding: 2.5rem 1rem;
      color: var(--text-muted);
      font-size: 0.95rem;
    }}

    .source-list-details {{
      margin-top: 2rem;
      padding: 0.85rem 1.05rem;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      font-size: 0.82rem;
      color: var(--text-muted);
    }}

    .source-list-details summary {{
      cursor: pointer;
      font-weight: 600;
      color: var(--text);
    }}

    .source-list-details ul {{
      margin: 0.75rem 0 0;
      padding-left: 1.25rem;
      columns: 2;
      column-gap: 2rem;
    }}

    .source-list-details li {{
      margin-bottom: 0.3rem;
      break-inside: avoid;
    }}

    .source-list-details a {{
      color: var(--accent);
      text-decoration: none;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.78rem;
    }}

    .source-list-details a:hover {{
      text-decoration: underline;
    }}

    footer {{
      margin-top: 2rem;
      padding-top: 1rem;
      border-top: 1px solid var(--border);
      color: var(--text-muted);
      font-size: 0.8rem;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      gap: 0.5rem 1.5rem;
    }}

    footer a {{
      color: var(--accent);
      text-decoration: none;
    }}

    footer a:hover {{
      text-decoration: underline;
    }}

    @media (max-width: 1080px) {{
      .columns-grid {{
        grid-template-columns: repeat(2, minmax(0, 1fr));
      }}
    }}

    @media (max-width: 760px) {{
      .source-list-details ul {{
        columns: 1;
      }}
    }}

    @media (max-width: 620px) {{
      .container {{
        padding: 1.5rem 0.95rem 2.5rem;
      }}
      header h1 {{
        font-size: 1.55rem;
      }}
      .search-box {{
        width: 100%;
      }}
      .columns-grid {{
        grid-template-columns: 1fr;
      }}
      .source-label {{
        min-width: auto;
      }}
    }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div class="header-top">
        <div>
          <h1>{esc(SITE_TITLE)}</h1>
          <p class="subtitle">{esc(SITE_SUBTITLE_PREFIX)}</p>
        </div>
        <div class="search-box">
          <input type="search" id="filterInput" placeholder="제목 / 그리스어 / TLG 검색..." aria-label="대화편 검색">
        </div>
      </div>

      <div class="sources">
        <div class="source-row">
          <span class="source-label">Credit</span>
          <span class="source-val">{index_citation_html}</span>
        </div>
        <div class="source-row">
          <span class="source-label">Original Source</span>
          <span class="source-val"><a href="{esc(PERSEUS_FOLDER_PERMALINK)}" target="_blank" rel="noopener noreferrer">{esc(PERSEUS_FOLDER_PERMALINK)}</a></span>
        </div>
        <div class="source-row">
          <span class="source-label">This Repository</span>
          <span class="source-val"><a href="{esc(THIS_REPO_URL)}" target="_blank" rel="noopener noreferrer">{esc(THIS_REPO_URL)}</a></span>
        </div>
      </div>
    </header>

    <main>
      <div class="columns-grid" id="catalogue">
{chr(10).join(columns_html)}
      </div>
      <p class="empty-msg" id="emptyMsg">검색 결과가 없습니다.</p>

      <details class="source-list-details">
        <summary>Individual Perseus Source Texts (개별 원본 XML 출처 목록)</summary>
        <ul>
{chr(10).join(source_list_rows)}
        </ul>
      </details>
    </main>

    <footer>
      <span>{esc(SITE_TITLE)} · {esc(SITE_SUBTITLE_PREFIX)}</span>
      <span>
        <a href="{esc(PERSEUS_SITE_URL)}" target="_blank" rel="noopener noreferrer">Perseus Digital Library</a>
        ·
        <a href="{esc(PERSEUS_FOLDER_PERMALINK)}" target="_blank" rel="noopener noreferrer">PerseusDL (tlg0059 @ {esc(PERSEUS_COMMIT_SHORT)})</a>
        ·
        <a href="{esc(THIS_REPO_URL)}" target="_blank" rel="noopener noreferrer">classicaholic/Plato-Dialogues</a>
      </span>
    </footer>
  </div>

  <script>
    (function () {{
      const input = document.getElementById("filterInput");
      const columns = Array.from(document.querySelectorAll("section.column"));
      const emptyMsg = document.getElementById("emptyMsg");

      input.addEventListener("input", function () {{
        const q = this.value.trim().toLowerCase();
        let totalVisible = 0;

        columns.forEach(function (col) {{
          const items = Array.from(col.querySelectorAll(".work-item"));
          let visibleInCol = 0;

          items.forEach(function (li) {{
            const text = li.getAttribute("data-search") || "";
            const match = !q || text.includes(q);
            li.classList.toggle("hidden", !match);
            if (match) visibleInCol++;
          }});

          col.classList.toggle("hidden", visibleInCol === 0);
          totalVisible += visibleInCol;
        }});

        emptyMsg.style.display = totalVisible === 0 ? "block" : "none";
      }});
    }})();
  </script>
</body>
</html>
"""


def convert_directory(input_dir: Path, out_dir: Path, audit: bool = False) -> None:
    xml_files = sorted(input_dir.rglob("*.xml"))
    out_dir.mkdir(parents=True, exist_ok=True)
    index_path = out_dir / "index.html"

    converted: list[dict[str, str]] = []
    audit_blocks: list[str] = []
    skipped = 0
    failed = 0

    for xml_file in xml_files:
        if xml_file.name == "__cts__.xml":
            skipped += 1
            continue

        rel_path = xml_file.relative_to(input_dir)
        target_html = (out_dir / rel_path).with_suffix(".html")
        rel_to_index = Path(os.path.relpath(index_path, start=target_html.parent)).as_posix()

        try:
            converter = TEIHTMLConverter(xml_file)
            html_output = converter.convert(index_href=rel_to_index)
            target_html.parent.mkdir(parents=True, exist_ok=True)
            target_html.write_text(html_output, encoding="utf-8")
            tlg_id, canonical_xml, perseus_url = converter.get_perseus_source_info()
            converted.append({
                "tlg_id": tlg_id,
                "canonical_xml": canonical_xml,
                "perseus_url": perseus_url,
                "title": converter.doc_title,
                "author": converter.doc_author,
                "mode": converter.dialogue_mode,
                "src": rel_path.as_posix(),
                "href": rel_path.with_suffix(".html").as_posix(),
            })
            if audit:
                audit_blocks.append(converter.format_audit_report())
            print(f"[OK]   {rel_path.as_posix()} ({converter.dialogue_mode})")
        except ValueError as ve:
            skipped += 1
            print(f"[SKIP] {rel_path.as_posix()} ({ve})")
        except Exception as exc:
            failed += 1
            print(f"[ERR]  {rel_path.as_posix()} ({exc})")

    if converted:
        index_path.write_text(
            build_index_html(converted, input_dir.name), encoding="utf-8"
        )
        print(f"\n목차 생성 완료: {index_path}")

    if audit and audit_blocks:
        audit_path = out_dir / "audit_report.txt"
        audit_path.write_text("\n\n".join(audit_blocks), encoding="utf-8")
        print(f"진단 리포트 생성 완료: {audit_path}")

    print(f"완료 — 변환: {len(converted)}건 / 건너뜀: {skipped}건 / 실패: {failed}건")
    print(f"출력 폴더: {out_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="GreekLit TEI XML 파일 또는 폴더 전체를 입체 HTML로 일괄 변환합니다."
    )
    parser.add_argument("input_path", type=Path, help="입력 TEI XML 파일 또는 폴더 경로")
    parser.add_argument(
        "-o", "--output", type=Path, default=None,
        help="출력 경로 (폴더 입력 시 기본값: <입력폴더>/html_output)"
    )
    parser.add_argument(
        "--audit", action="store_true",
        help="대화편 유형 판별 결과, 규칙별 추정 건수, 경계 서술 문장 리포트를 출력합니다."
    )
    args = parser.parse_args()

    if not args.input_path.exists():
        raise SystemExit(f"경로를 찾을 수 없습니다: {args.input_path}")

    if args.input_path.is_dir():
        out_dir = args.output or (args.input_path / "html_output")
        convert_directory(args.input_path, out_dir, audit=args.audit)
    else:
        out_path = args.output or args.input_path.with_suffix(".html")
        converter = TEIHTMLConverter(args.input_path)
        out_path.write_text(converter.convert(index_href="index.html"), encoding="utf-8")
        print(f"변환 완료: {out_path} ({converter.dialogue_mode})")
        if args.audit:
            print("\n" + converter.format_audit_report())


if __name__ == "__main__":
    main()
