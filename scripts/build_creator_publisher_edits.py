"""Build the creator and publisher edit list.

Rules (see docs/transformations/README.md):
    A. Clean text: spaces, stray quotes, trailing commas, abbreviations (d. J.).
       Clean links: Wikidata host, tracking parameters, empty query.
    B. Variant labels -> one canonical label (table, or typo of a frequent label).
    C. Literal -> link, when the name matches one link label (exact match only).
    D. Non-name text -> source or description note (table).
    E. Combined credits -> one value per person (table, no blind comma split).

Read-only. Writes one JSON file for scripts/fix_dsp_readiness.py --edits and one
CSV review sheet. Use --snapshot DIR to read a saved snapshot, else the live set.

Usage:
    uv run python scripts/build_creator_publisher_edits.py edits.json review.csv
    uv run python scripts/build_creator_publisher_edits.py edits.json review.csv \
        --snapshot data/raw_itemset_10780_... [--no-promote]
"""

import csv
import difflib
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sgb_validator.transformations import normalize_abbreviations  # noqa: E402

KEYS = ("type", "@value", "@id", "o:label")
CREATOR = "dcterms:creator"
PUBLISHER = "dcterms:publisher"
SOURCE = "dcterms:source"
DESCRIPTION = "dcterms:description"
TRACKING = re.compile(r"^(gclid|gbraid|gad_.*|utm_.*|fbclid)$")
WIKIDATA_HOSTS = {"m.wikidata.org", "wikidata.org", "www.wikidata.org"}
LIFE_DATES = re.compile(
    r"\s*\((?:um |gestorben |verstorben )?\d{3,4}(?:\s*[–-]\s*\d{3,4})?\)$"
)
Value = dict[str, Any]

#: Exact cleaned label -> canonical label. Applies to literals and links.
LABELS: dict[str, dict[str, str]] = {
    CREATOR: {
        "Emmanuel Büchel": "Emanuel Büchel",
        "Sebsastian Brant": "Sebastian Brant",
        "Joe Rohrer bildebene.ch": "Joe Rohrer",
        "Joe Rohrer, bildebene.ch": "Joe Rohrer",
        "Lucas Vischer inv. et sculp. 1796": "Lukas Vischer (Entwurf und Radierung)",
        "F. Kaiser del. et sculp. 1798": (
            "Ludwig Friedrich Kaiser (Zeichnung und Radierung)"
        ),
        "Fotoarchiv Hofmann": "Fotoarchiv Hoffmann",
        "Marco Bernasconi, archaeolob.ch": "Marco Bernasconi",
        "Aquarell von Hieronymus Hess": "Hieronymus Hess (Aquarell)",
        "Conrad Morandt, Historisches Lexikon der Schweiz": "Conrad Morand",
        "Sébah & Joallier": "Sébah & Joaillier",
        "Varady & Cie": "Varady & Cie.",
        "Peter Hemann": "Peter Heman",
        "Zeichnung Heid Colombi": "Heidi Colombi (Zeichnung)",
        "bearbeitet von Margaux Depaermentier": "Margaux Depaermentier (Bearbeitung)",
        "Umzeichnung: Stephan Tramer.": "Stephan Jon Tramèr (Umzeichnung)",
        "Gestaltung: Helene Haasbauer-Wallrath": (
            "Helene Haasbauer-Wallrath (Gestaltung)"
        ),
        "Stereofotografie: Varady & Cie": "Varady & Cie. (Stereofotografie)",
        "Lithographie von [Konrad] Lips": "Konrad Lips (Lithographie)",
        "Lithographie von W[ilhelm] Wassermann": "Wilhelm Wassermann (Lithographie)",
        "[Johann Samuel] Lips": "Johann Samuel Lips",
        "Foto Peter Hemann": "Peter Heman (Foto)",
        "Foto Brigitte Krämer": "Brigitte Krämer (Foto)",
        "Hg. v. Grundbuchgeometerbureau des Kantons Basel-Stadt": (
            "Grundbuchgeometerbureau des Kantons Basel-Stadt (Herausgeber)"
        ),
        "-": "Unbekannt",
    },
    PUBLISHER: {
        "Keystone": "Keystone-SDA",
        "Keystone SDA": "Keystone-SDA",
        "SDA Keystone": "Keystone-SDA",
        "ETH Zurich": "ETH Zürich",
        "ETH Bibliothek Zürich": "ETH-Bibliothek Zürich",
        "ETH Zürich, Bibliothek": "ETH-Bibliothek Zürich",
        "Plakatsammlung Schule für Gestaltung Basel": (
            "Plakatsammlung der Schule für Gestaltung Basel"
        ),
        "Plakatsammlung, Schule für Gestaltung": (
            "Plakatsammlung der Schule für Gestaltung Basel"
        ),
        "Plakatsammlung der SfG Basel": (
            "Plakatsammlung der Schule für Gestaltung Basel"
        ),
        "Archäologie BL": "Archäologie Baselland",
        "Archäologie Basel-Landschaft": "Archäologie Baselland",
        "München, Bayerische Staatsbibliothek": "Bayerische Staatsbibliothek München",
        "Bayerische Staatsbibliothek": "Bayerische Staatsbibliothek München",
        "Bibliotheque de Geneve": "Bibliothèque de Genève",
        "Herzog Anton Ulrich Museum": "Herzog Anton Ulrich-Museum",
        "Sozialarchiv Zürich": "Schweizerisches Sozialarchiv",
        "Bundesarchiv Schweiz": "Schweizerisches Bundesarchiv",
        "Musée Jurassien D'art et D'histoire": (
            "Musée jurassien d’art et d’histoire à Delémont"
        ),
        "Kunstmuseum Basel-Stadt": "Kunstmuseum Basel",
        "Kantonale Denkmalpflege Basel-Stadt, Um- zeichnung Stephan Jon Tramèr": (
            "Kantonale Denkmalpflege Basel-Stadt"
        ),
        "Kunstmuseum Basel,": "Kunstmuseum Basel",
        "Denkmalpflege Basel-Stadt": "Kantonale Denkmalpflege Basel-Stadt",
        "archaeolob.ch": "archaeolab.ch",
        "Kathrin Schulhess": "Kathrin Schulthess",
    },
}

#: Cleaned literal -> list of (label, role). One value per person.
SPLITS: dict[str, list[str]] = {
    "Andreas Niederhäuser, Jessica Fäh": ["Andreas Niederhäuser", "Jessica Fäh"],
    "Margaux Depaermentier, Florian Wespisser": [
        "Margaux Depaermentier",
        "Florian Wespisser",
    ],
    "Philippe Saurbeck, Michael Wenk": ["Philippe Saurbeck", "Michael Wenk"],
    "Philippe Saurbeck; Zeichnung Heidi Colombi": [
        "Philippe Saurbeck",
        "Heidi Colombi (Zeichnung)",
    ],
    "Philippe Saurbeck; Zeichnung Heidi Colombi, Umzeichnung nach Karol Schauer": [
        "Philippe Saurbeck",
        "Heidi Colombi (Zeichnung)",
        "Karol Schauer (Vorlage)",
    ],
    "Zeichnung Heidi Colombi, Vorlage E. Garcia Cristobal": [
        "Heidi Colombi (Zeichnung)",
        "E. Garcia Cristobal (Vorlage)",
    ],
    "Zeichnung Heidi Colombi, Umzeichnung bunterhund Illustration": [
        "Heidi Colombi (Zeichnung)",
        "bunterhund Illustration (Umzeichnung)",
    ],
    "bunterhund Illustration; Joe Rohrer, bildebene.ch": [
        "bunterhund Illustration",
        "Joe Rohrer",
    ],
    "Foto Anita Glatt; Bettina Osswald": ["Anita Glatt (Foto)", "Bettina Osswald"],
    "Diderot und d’Alembert": ["Denis Diderot", "Jean le Rond d’Alembert"],
    (
        "HMB, Foto Natascha Jansen; ABBS, T30617, Zeichnung Heidi Colombi, "
        "Foto Philippe Saurbeck"
    ): [
        "Natascha Jansen (Foto)",
        "Heidi Colombi (Zeichnung)",
        "Philippe Saurbeck (Foto)",
    ],
    "Foto Dierks / Kurt Wyss": ["Foto Dierks", "Kurt Wyss"],
    "Daniel Monnat und Claude Boehme": ["Daniel Monnat", "Claude Boehme"],
    "Fotos Gebr. Metz, Varady & Cie.": ["Gebr. Metz", "Varady & Cie."],
    (
        "Santiago Calatrava (Entwurf), Dumeng Raffainer & Modellbau Zaborowsky GmbH "
        "(Hersteller)"
    ): [
        "Santiago Calatrava (Entwurf)",
        "Dumeng Raffainer & Modellbau Zaborowsky GmbH (Hersteller)",
    ],
}

#: Cleaned literal -> (field, text). The value leaves the creator or publisher.
MOVES: dict[str, dict[str, tuple[str, str]]] = {
    CREATOR: {
        "Fotomontage": (DESCRIPTION, "Bearbeitung: Fotomontage"),
        "farblich bearbeitet": (DESCRIPTION, "Bearbeitung: farblich bearbeitet"),
        (
            "Foto abgedruckt in: 50 Jahre Vereinigte Sportfreunde, "
            "STA Basel Conv Nr 1156"
        ): (
            SOURCE,
            "Foto abgedruckt in: 50 Jahre Vereinigte Sportfreunde, "
            "STA Basel Conv Nr 1156",
        ),
        "Privat": (PUBLISHER, "Privatbesitz"),
        "Privatarchiv": (PUBLISHER, "Privatarchiv"),
    },
    PUBLISHER: {},
}
#: Text that a label change would lose. It is kept in another field.
PRESERVE: dict[str, dict[str, tuple[str, str]]] = {
    CREATOR: {
        "Conrad Morandt, Historisches Lexikon der Schweiz": (
            SOURCE,
            "Conrad Morandt, Historisches Lexikon der Schweiz",
        ),
        "Philippe Saurbeck; Zeichnung Heidi Colombi, Umzeichnung nach Karol Schauer": (
            DESCRIPTION,
            "Bearbeitung: Umzeichnung nach Karol Schauer",
        ),
    },
    PUBLISHER: {},
}
#: Inscriptions and credit lines that a clean label would lose.
PRESERVE[CREATOR].update(
    {
        "Lucas Vischer inv. et sculp. 1796": (
            DESCRIPTION,
            "Bearbeitung: Bezeichnung auf dem Blatt: "
            "«Lucas Vischer inv. et sculp. 1796»",
        ),
        "F. Kaiser del. et sculp. 1798": (
            DESCRIPTION,
            "Bearbeitung: Bezeichnung auf dem Blatt: «F. Kaiser del. et sculp. 1798»",
        ),
        (
            "HMB, Foto Natascha Jansen; ABBS, T30617, Zeichnung Heidi Colombi, "
            "Foto Philippe Saurbeck"
        ): (
            DESCRIPTION,
            "Bearbeitung: Bildnachweis im Original: HMB, Foto Natascha Jansen; "
            "ABBS, T30617, Zeichnung Heidi Colombi, Foto Philippe Saurbeck",
        ),
    }
)
#: A creator credit that also names a holder. The holder joins the publisher.
ADD_PUBLISHER = {
    (
        "HMB, Foto Natascha Jansen; ABBS, T30617, Zeichnung Heidi Colombi, "
        "Foto Philippe Saurbeck"
    ): "Archäologische Bodenforschung Basel-Stadt",
}
#: Values that the creator field already holds. Drop them from the publisher.
DROPS: dict[str, set[str]] = {CREATOR: set(), PUBLISHER: {"Joe Rohrer, bildebene.ch"}}
#: Fixed link of a label. Checked by hand on the record titles and on Wikidata.
BAUFORSCHUNG = (
    "https://www.bs.ch/bvd/staedtebau-architektur/denkmalpflege/"
    "forschen-inventarisieren-dokumentieren/bauforschung-bei-der-kantonalen-denkmalpflege"
)
LINK_OVERRIDES: dict[str, dict[str, str]] = {
    # Q62098691 is the Basel watercolour painter. Q19214108 is a pastor, d. 1859.
    CREATOR: {
        "Johann Jakob Schneider": "https://www.wikidata.org/wiki/Q62098691",
        "Kantonale Denkmalpflege Basel-Stadt, Bauforschung": BAUFORSCHUNG,
    },
    PUBLISHER: {
        "akg-images": "https://www.akg-images.com/",
        "Kantonale Denkmalpflege Basel-Stadt, Bauforschung": BAUFORSCHUNG,
    },
}
#: Publisher citations. A citation starts with one of these prefixes.
CITATION_PREFIXES = (
    "Jochen Sander, Hans Holbein",
    "Doppelstab, 27. Mai 1987",
    "Ciba-Blätter, Hauszeitschrift",
)
#: Values that stay as they are but the user must look at.
REVIEW_ONLY = {
    "3E, Kontakt Alain Grimm",
    "Foto Comet, Zürich",
    "H. Besson, Basel",
}
#: Links for labels that no record links yet. Checked on Wikidata.
LINK_DEFAULTS: dict[str, dict[str, str]] = {
    CREATOR: {},
    PUBLISHER: {"ETH Zürich": "https://www.wikidata.org/wiki/Q11942"},
}
#: Labels that name different entities under one name. Never unify their links.
NO_UNIFY = {"Johann Jakob Schneider", "akg-images"}


def shape(value: Value) -> Value:
    return {k: value[k] for k in KEYS if value.get(k) not in (None, "")}


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace(" ", " ")
    text = re.sub(r"\s+", " ", text).strip().strip('"').strip()
    text = text.rstrip(",").strip()
    return normalize_abbreviations(text)


def clean_link(link: str) -> str:
    parts = urlsplit(link.strip())
    host = parts.netloc.lower()
    if host in WIKIDATA_HOSTS:
        return urlunsplit(("https", "www.wikidata.org", parts.path, "", ""))
    query = urlencode(
        [(k, v) for k, v in parse_qsl(parts.query) if not TRACKING.match(k)]
    )
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


def is_wikidata(link: str) -> bool:
    """True when the host of the link is Wikidata. A query text does not count."""
    return urlsplit(link).netloc.lower() in WIKIDATA_HOSTS


def is_deep(link: str) -> bool:
    """True for a link to a page or object, not to the home page of a site."""
    parts = urlsplit(link)
    return bool([x for x in parts.path.split("/") if x] or parts.query)


def strip_session(link: str) -> str:
    """Drop session parameters of a search result link."""
    parts = urlsplit(link)
    query = urlencode(
        [(k, v) for k, v in parse_qsl(parts.query) if k not in {"ctx", "idx"}]
    )
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


def label_of(value: Value) -> str:
    return clean_text(value.get("o:label") or value.get("@value") or "")


class Plan:
    """Frequency tables over the whole set. They drive typo and link decisions."""

    def __init__(self, records: list[tuple[str, Value]]) -> None:
        self.label_count: dict[str, Counter[str]] = defaultdict(Counter)
        self.ids_of: dict[str, dict[str, Counter[str]]] = defaultdict(
            lambda: defaultdict(Counter)
        )
        self.labels_of: dict[str, dict[str, Counter[str]]] = defaultdict(
            lambda: defaultdict(Counter)
        )
        for _, record in records:
            for field in (CREATOR, PUBLISHER):
                for value in record.get(field) or []:
                    label = self.canonical(field, label_of(value))
                    self.label_count[field][label] += 1
                    if value.get("@id"):
                        link = clean_link(value["@id"])
                        self.ids_of[field][label][link] += 1
                        self.labels_of[field][link][label] += 1

    @staticmethod
    def canonical(field: str, label: str) -> str:
        return LABELS[field].get(label, label)

    def typo_fix(self, field: str, label: str, link: str | None) -> str:
        """Map a rare label to a frequent one that it nearly equals."""
        count = self.label_count[field][label]
        if re.search(r"d\. [JÄ]\.", label):
            return label  # father and son: never a typo of each other
        if link:
            pool = self.labels_of[field][link]
            best = pool.most_common(1)[0][0]
            if best != label and pool[best] >= 3 * count:
                if difflib.SequenceMatcher(None, label, best).ratio() >= 0.85:
                    return best
        if count > 1:
            return label
        frequent = [x for x, n in self.label_count[field].items() if n >= 3]
        close = difflib.get_close_matches(label, frequent, n=1, cutoff=0.93)
        if close and self.label_count[field][close[0]] >= 3 * count:
            return close[0]
        return label

    def majority_link(self, field: str, label: str, link: str | None) -> str | None:
        """The one link of a label. Keep an own link unless it is a stray."""
        ids = self.ids_of[field].get(label)
        if not ids and link is None:
            return LINK_DEFAULTS[field].get(label)
        if not ids or label in NO_UNIFY:
            return link
        top, top_count = ids.most_common(1)[0]
        if link is None:
            # Promote a literal only when one link clearly owns the label.
            return top if top_count / sum(ids.values()) >= 0.75 else None
        if link == top or ids[link] / sum(ids.values()) > 0.25:
            return link
        both_wikidata = all(is_wikidata(x) for x in (link, top))
        return link if both_wikidata else top


def transform_field(
    plan: Plan, field: str, values: list[Value], promote: bool
) -> tuple[list[tuple[Value, str]], list[tuple[str, Value, str]]]:
    """New values with their reasons, and the text that moves to other fields."""
    out: list[tuple[Value, str]] = []
    moved: list[tuple[str, Value, str]] = []
    for value in values:
        link = clean_link(value["@id"]) if value.get("@id") else None
        label = label_of(value)
        reasons = []
        if label in REVIEW_ONLY:
            out.append((value, "review"))
            continue
        if label in DROPS[field]:
            continue
        if label in ADD_PUBLISHER:
            held = ADD_PUBLISHER[label]
            holder_link = plan.majority_link(PUBLISHER, held, None)
            holder: Value = {"type": "literal", "@value": held, "_add": True}
            if holder_link:
                holder = {
                    "type": "uri",
                    "@id": holder_link,
                    "o:label": held,
                    "_add": True,
                }
            moved.append((PUBLISHER, holder, label))
        if label in MOVES[field] or (
            field == PUBLISHER and label.startswith(CITATION_PREFIXES)
        ):
            where, text = MOVES[field].get(label) or (SOURCE, label)
            moved.append((where, {"type": "literal", "@value": text}, label))
            continue
        if label in PRESERVE[field]:
            where, text = PRESERVE[field][label]
            moved.append((where, {"type": "literal", "@value": text}, label))
        parts = SPLITS.get(label) or [label]
        if len(parts) > 1:
            reasons.append("split")
        for part in parts:
            canon = plan.canonical(field, part)
            canon = plan.typo_fix(field, canon, link if len(parts) == 1 else None)
            if canon != part:
                reasons.append("canonical")
            part_link = link if len(parts) == 1 else None
            forced = LINK_OVERRIDES[field].get(canon)
            if forced:
                if part_link != forced:
                    reasons.append("link")
                part_link = forced
            elif part_link is None and promote:
                stripped = LIFE_DATES.sub("", canon)
                for name in dict.fromkeys((canon, stripped)):
                    found = plan.majority_link(field, name, None)
                    if found and (name == canon or is_wikidata(found)):
                        part_link, canon = found, name
                        reasons.append("promote")
                        break
            elif part_link:
                if is_wikidata(part_link):
                    canon = LIFE_DATES.sub("", canon)
                better = plan.majority_link(field, canon, part_link)
                if better and better != part_link:
                    if is_deep(part_link):
                        moved.append(
                            (
                                SOURCE,
                                {
                                    "type": "uri",
                                    "@id": strip_session(part_link),
                                    "o:label": canon,
                                },
                                label,
                            )
                        )
                    part_link = better
                    reasons.append("link")
            if part_link:
                new = {"type": "uri", "@id": part_link, "o:label": canon}
            else:
                new = {"type": "literal", "@value": canon}
            if shape(new) != shape(value):
                reasons.append("clean")
            if isinstance(value.get("is_public"), bool):
                new["is_public"] = value["is_public"]
            out.append((new, "+".join(dict.fromkeys(reasons)) or "same"))
    return out, moved


def dedupe(values: list[tuple[Value, str]]) -> list[tuple[Value, str]]:
    seen: set[str] = set()
    result = []
    for value, reason in values:
        key = json.dumps(shape(value), sort_keys=True)
        if key not in seen:
            seen.add(key)
            result.append((value, reason))
    return result


def build(
    kind: str, records: list[Value], plan: Plan, promote: bool
) -> tuple[list[Value], list[list[str]]]:
    edits: list[Value] = []
    rows: list[list[str]] = []
    for record in records:
        new_fields: dict[str, list[Value]] = {}
        reasons: dict[str, str] = {}
        extra: dict[str, list[tuple[Value, str]]] = defaultdict(list)
        for field in (CREATOR, PUBLISHER):
            old = record.get(field) or []
            if not old:
                continue
            values, moved = transform_field(plan, field, old, promote)
            values = dedupe(values)
            for target, moved_value, original in moved:
                extra[target].append((moved_value, original))
            if not values and field == CREATOR:
                values = [({"type": "literal", "@value": "Unbekannt"}, "empty")]
            new_fields[field] = [v for v, _ in values]
            reasons[field] = "+".join(
                dict.fromkeys(r for _, r in values if r != "same")
            )
        extra.setdefault(DESCRIPTION, [])
        for target in sorted(extra, key=lambda t: t != PUBLISHER):
            pairs = extra[target]
            current = record.get(target) or []
            texts = [v.get("@value") or "" for v, _ in pairs]
            if target == PUBLISHER:
                have = new_fields.get(PUBLISHER, [shape(v) for v in current])
                known = " ".join(
                    label_of(v).lower() for v in have + list(record.get(SOURCE) or [])
                )
                for value, original in pairs:
                    always = value.pop("_add", False)
                    if always:
                        if label_of(value) not in {label_of(v) for v in have}:
                            have = have + [value]
                    elif not current:
                        have = have + [value]
                    elif "privat" not in known:
                        extra[DESCRIPTION].append(
                            (
                                {
                                    "type": "literal",
                                    "@value": (
                                        "Bearbeitung: Urheber angegeben als "
                                        f"„{original}“"
                                    ),
                                },
                                original,
                            )
                        )
                        known += " privat"
                new_fields[PUBLISHER] = have
            elif target == DESCRIPTION:
                texts = list(dict.fromkeys(texts))
                base = (current[0].get("@value") or "") if current else ""
                texts = [t for t in texts if t not in base]
                if not texts:
                    continue
                text = (base + "\n\n" if base else "") + "\n\n".join(texts)
                new_fields[target] = [
                    {
                        **shape(current[0]),
                        "@value": text,
                        "is_public": current[0].get("is_public", True),
                    }
                    if current
                    else {"type": "literal", "@value": text}
                ] + [
                    {**shape(v), "is_public": v.get("is_public", True)}
                    for v in current[1:]
                ]
            else:
                have = [shape(v) for v in current]
                known_keys = {v.get("@id") or v.get("@value") for v in have} | {
                    label_of(v) for v in have
                }
                add = []
                for value, _ in pairs:
                    key = value.get("@id") or value.get("@value")
                    if key not in known_keys:
                        known_keys.add(key)
                        add.append(value)
                new_fields[target] = have + add
            reasons[target] = "route"
        for field, new in new_fields.items():
            old = record.get(field) or []
            if [shape(v) for v in old] == [shape(v) for v in new]:
                continue
            flags = {v.get("is_public", True) for v in old}
            if len(flags) > 1:
                new = [{**v, "is_public": v.get("is_public", True)} for v in new]
            elif not old and field != DESCRIPTION:
                new = [dict(v) for v in new]
            clean = [
                {k: v for k, v in n.items() if k != "is_public"}
                | (
                    {"is_public": n["is_public"]}
                    if len(flags) > 1 and "is_public" in n
                    else {}
                )
                for n in new
            ]
            edits.append(
                {
                    "kind": kind,
                    "id": record["o:id"],
                    "field": field,
                    "old": [shape(v) for v in old],
                    "new": clean,
                    "why": "creator/publisher " + (reasons.get(field) or "route"),
                }
            )
            ident = (record.get("dcterms:identifier") or [{}])[0].get("@value", "")
            rows.append(
                [
                    kind,
                    str(record["o:id"]),
                    ident,
                    field,
                    reasons.get(field, ""),
                    " | ".join(
                        label_of(v) + (" <link>" if v.get("@id") else "") for v in old
                    ),
                    " | ".join(
                        label_of(v) + (" <link>" if v.get("@id") else "") for v in clean
                    ),
                ]
            )
    return edits, rows


def review_only_rows(kind: str, records: list[Value]) -> list[list[str]]:
    rows = []
    for record in records:
        for field in (CREATOR, PUBLISHER):
            for value in record.get(field) or []:
                if label_of(value) in REVIEW_ONLY:
                    ident = (record.get("dcterms:identifier") or [{}])[0].get(
                        "@value", ""
                    )
                    rows.append(
                        [
                            kind,
                            str(record["o:id"]),
                            ident,
                            field,
                            "REVIEW-ONLY",
                            label_of(value),
                            "",
                        ]
                    )
    return rows


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = [a for a in sys.argv[1:] if a.startswith("--")]
    promote = "--no-promote" not in flags
    out, sheet = Path(args[0]), Path(args[1])
    if "--snapshot" in flags:
        snap = Path(sys.argv[sys.argv.index("--snapshot") + 1])
        items = json.loads((snap / "items_raw.json").read_text(encoding="utf-8"))
        media = json.loads((snap / "media_raw.json").read_text(encoding="utf-8"))
    else:
        from dotenv import load_dotenv

        from sgb_validator.api import Omeka
        from sgb_validator.snapshots import capture_snapshot

        load_dotenv(ROOT / ".env")
        with Omeka(
            os.environ["OMEKA_URL"],
            os.environ["KEY_IDENTITY"],
            os.environ["KEY_CREDENTIAL"],
        ) as api:
            snapshot = capture_snapshot(
                api, int(os.environ.get("ITEM_SET_ID", "10780"))
            )
        items, media = snapshot.items, snapshot.media
    plan = Plan([("items", r) for r in items] + [("media", r) for r in media])
    edits_i, rows_i = build("items", items, plan, promote)
    edits_m, rows_m = build("media", media, plan, promote)
    edits = edits_i + edits_m
    out.write_text(
        json.dumps({"edits": edits}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    with sheet.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["kind", "id", "identifier", "field", "tier", "old", "new"])
        writer.writerows(rows_i + rows_m)
        writer.writerows(
            review_only_rows("items", items) + review_only_rows("media", media)
        )
    counts = Counter((e["kind"], e["field"]) for e in edits)
    print(f"{len(edits)} edits ({dict(counts)}) -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
