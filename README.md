# Plato — Complete Works (Πλάτωνος Ἅπαντα)

Formatted Ancient Greek reading editions of all 36 works of Plato (TLG 0059), converted from the Perseus Digital Library TEI XML corpus and indexed by traditional chronological grouping.

Perseus Digital Library의 TEI XML 원전(TLG 0059)을 기반으로 플라톤 전집 36편을 읽기 편한 HTML 판본으로 변환하고, 전통적 시기 구분에 따라 색인화한 저장소입니다.

* **Live Index (GitHub Pages):** https://classicaholic.github.io/Plato-Dialogues/
* **Repository:** https://github.com/classicaholic/Plato-Dialogues/

---

## Source & Provenance (원본 출처 및 수정 내역)

* **Original Source:** [PerseusDL/canonical-greekLit (`data/tlg0059`)](https://github.com/PerseusDL/canonical-greekLit/tree/master/data/tlg0059)
* **Imported Revision (Permalink):** [commit `6d7829c`](https://github.com/PerseusDL/canonical-greekLit/tree/6d7829caf172d43a109e89f918dfb18fbf48e3d1/data/tlg0059) (imported on 2026-11-28)

### Modifications to Source XML
All 36 TEI XML files under `xml/` were first committed verbatim from the Perseus revision above. Only **one file** was subsequently edited in a dedicated commit so that every textual change remains transparently verifiable in the commit history:

`xml/` 폴더의 36개 TEI XML 파일은 위 시점의 Perseus 원본을 그대로 1차 커밋한 뒤, 아래 **단일 파일 1건**만 별도 커밋으로 덮어써 변경 내역(Diff)을 투명하게 확인할 수 있도록 구성했습니다.

* **Modified file:** `xml/tlg0059.tlg018.perseus-grc2.xml` *(Charmides, tlg018)*
* **Summary of edits:** `Added nested speaker names. Removed the typo '1' from '1 μετὰ τοῦ καλοῦ γίγνηται' in 163c`

---

## Repository Structure (저장소 구성)

```text
Plato-Dialogues/
├── index.html             # 4-column chronological index & search interface
├── tlg0059.*.html         # Formatted Ancient Greek HTML reading editions (36 works)
├── tlg0059/               # Source TEI XML files (Perseus import + Charmides revision)
└── README.md
