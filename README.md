# Plato’s Dialogues — Complete Works (Πλάτωνος Ἅπαντα)

Formatted Ancient Greek reading editions of all 36 works of Plato (TLG 0059), converted from the Perseus Digital Library TEI XML corpus with full-text search, live Greek input, and structured dialogue typography.

Perseus Digital Library의 TEI XML 원전(TLG 0059)을 바탕으로 플라톤 전집 36편을 읽기 편한 HTML 판본으로 변환하고, 전집 본문 검색과 대화 구조 시각화를 더한 디지털 원전 저장소입니다.

* **Live Site (GitHub Pages):** https://classicaholic.github.io/Plato-Dialogues/
* **Repository:** https://github.com/classicaholic/Plato-Dialogues/

---

## Features (주요 기능)

### 1. Corpus Full-Text & Citation Search (전집 본문·출처 검색)
* **All 36 Works Indexed (`search_index.js`):** Search across every Stephanus section in the corpus directly from `index.html` (works on both GitHub Pages and local `file://` without a server).
* **Ancient Greek-Friendly Search (`αβ` mode):** Matches Greek text ignoring accents, breathings, iota subscript, elision marks, and final sigma (`ς`/`σ`) by default, with optional toggles for exact diacritics (`악센트 구분`), whole-word matching (`단어 일치`), and per-dialogue filtering.
* **Live Beta Code Input:** Type Latin letters directly to enter Greek in real time (`w`→`ω`, `h`→`η`, `q`→`θ`, `c`→`ξ`, `u`→`υ`, `f`→`φ`, `x`→`χ`, `y`→`ψ`, automatic final sigma, plus optional diacritics) with a focus keymap hint.
* **English Citation & Stephanus Lookup (`AB` mode):** Switch to `AB` mode to search English titles, TLG IDs, Stephanus sections (e.g., `346d`), or normalized inline citations (e.g., `Hom. Il.`, `Hom. Od.`, `Hes. WD`, `Simonides`, `Parmenides`) via a clickable, deduplicated citation list.
* **Direct Jump & In-Page Highlighting:** Clicking any search result jumps straight to the target Stephanus section with highlighted matches and an on-page `▲ / ▼ / ×` navigation bar.

### 2. Dialogue Reading Editions (대화편 읽기 판본)
* **Chronological 4-Column Index:** Organizes all 36 works into Early (15), Middle (6), Late (6), and Spurious (9) groups.
* **Dialogue & Speaker Hierarchy:** Replaces quotation marks with contrast-based speaker styling—`[Speaker]` in black for primary speech/narration, `(Speaker)` in gray for nested speech, dotted `(Speaker)` for inferred untagged turns, and restored black text for narrator interjections (*inquit*, e.g., `ἦν δʼ ἐγώ`, `ἔφη`) inside nested dialogue.
* **Sticky Navigation & Reading Modes:** Persistent toolbar with a home link back to `index.html` and toggles for Clean Reading (`순수 읽기`), hiding inferred speakers, and hiding deletions; sticky Book / Letter / Speech scroll-spy bar for multi-part works (*Republic*, *Laws*, *Letters*, *Apology*).
* **Philological Markup & Metadata:** Stephanus milestones (`{348d}`), indented verse/prose citations (`「... (bibl)」`), clickable `<choice>` original/correction toggles, hover tooltips for TEI attributes, bilingual English/Korean legend, and structured `teiHeader` metadata (`Source`, `Language`, `Participants`, `Revision History`).

---

## Source & Provenance (원본 출처 및 수정 내역)

* **Textual Basis:** Plato, *Platonis Opera*, ed. John Burnet (Oxford: Clarendon Press, 1900–1907), via [Perseus Digital Library](https://www.perseus.tufts.edu/).
* **Original Source:** [PerseusDL/canonical-greekLit (`data/tlg0059`)](https://github.com/PerseusDL/canonical-greekLit/tree/master/data/tlg0059)
* **Imported Revision (Permalink):** [commit `6d7829c`](https://github.com/PerseusDL/canonical-greekLit/tree/6d7829caf172d43a109e89f918dfb18fbf48e3d1/data/tlg0059) (imported on 2026-11-28)

### Modifications to Source XML
All 36 TEI XML files were first committed verbatim from the Perseus revision above. Only **two files** were subsequently edited in a dedicated commit so that every textual change remains transparently verifiable in the commit history:

36개 TEI XML 파일은 위 시점의 Perseus 원본을 그대로 1차 커밋한 뒤, 아래 **2개 파일**만 별도 커밋으로 수정해 변경 내역(Diff)을 투명하게 확인할 수 있도록 구성했습니다.

* **`xml/tlg0059.tlg002.perseus-grc2.xml` *(Apology)*:** Added speaker attributions and four ellipses for Meletus’s unspoken responses.
* **`xml/tlg0059.tlg018.perseus-grc2.xml` *(Charmides)*:** Added (nested) speaker names and removed the stray numeral typo `'1'` in 163c.

---

## Conversion Script (변환 스크립트)

* **Script:** `xml_to_html.py` (Python 3, standard library only — no external dependencies)

Batch-converts the TEI XML corpus into the 36 formatted HTML reading editions, the 4-column `index.html`, and the full-text `search_index.js`.

TEI XML 원본 폴더를 36개 HTML 읽기 판본, 4열 목차 `index.html`, 전집 검색 인덱스 `search_index.js`로 일괄 변환하는 Python 스크립트입니다(표준 라이브러리만 사용).

```bash
# Convert an entire XML folder (outputs to <folder>/html_output by default)
python3 xml_to_html.py xml/

# Specify an output directory (e.g., repository root)
python3 xml_to_html.py xml/ -o .

# Convert a single XML file
python3 xml_to_html.py xml/tlg0059.tlg022.perseus-grc2.xml

# Convert with a diagnostic audit report (audit_report.txt)
python3 xml_to_html.py xml/ --audit
```

---

## Repository Structure (저장소 구성)

```text
Plato-Dialogues/
├── index.html             # 4-column chronological index & full-text search UI
├── search_index.js        # Prebuilt corpus search index (Stephanus-section level)
├── tlg0059.*.html         # Formatted Ancient Greek HTML reading editions (36 works)
├── xml/                   # Source TEI XML files (Perseus import + Apology/Charmides edits)
├── xml_to_html.py         # TEI XML → HTML & search index batch converter
└── README.md
```
