#!/usr/bin/env python3
"""
Extract Pāli nouns from DPD SQLite and assign rough declension classes.

Usage:
    python extract_dpd_nouns_verbose.py /path/to/dpd.db
"""

import sqlite3
import json
import csv
import re
import sys
import time
from pathlib import Path


DB_PATH = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("dpd.db")

TABLE_CANDIDATES = [
    "dpd_headwords",
    "headwords",
    "words",
    "dictionary",
]

FIELD_CANDIDATES = {
    "lemma": ["lemma_1", "lemma", "headword", "pali_1", "word"],
    "pos": ["pos", "grammar", "word_class"],
    "gender": ["gender", "construction", "grammar"],
}

PALI_FINALS = ["ā", "ī", "ū", "a", "i", "u", "o", "e", "ar", "an", "ant", "in"]


def normalize(text):
    if text is None:
        return ""
    return str(text).strip().lower()


def get_tables(conn):
    cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    return [row[0] for row in cur.fetchall()]


def get_columns(conn, table):
    cur = conn.execute(f"PRAGMA table_info({table})")
    return [row[1] for row in cur.fetchall()]


def pick_table(conn):
    tables = get_tables(conn)

    print("Available tables:")
    for table in tables:
        print(f"    {table}")
    print()

    for candidate in TABLE_CANDIDATES:
        if candidate in tables:
            print(f"Selected table from known candidates: {candidate}")
            return candidate

    print("Could not find expected table.")
    raise SystemExit(1)


def pick_field(columns, choices, required=True):
    for c in choices:
        if c in columns:
            return c

    if required:
        raise ValueError(f"Could not find any of these fields: {choices}")

    return None


def detect_gender(text):
    t = normalize(text)

    if re.search(r"\b(m|masc|masculine)\b", t):
        return "m"
    if re.search(r"\b(f|fem|feminine)\b", t):
        return "f"
    if re.search(r"\b(nt|n|neut|neuter)\b", t):
        return "nt"

    return ""


def is_noun(pos_text, gender_text):
    pos = normalize(pos_text)
    gender = detect_gender(gender_text)

    noun_markers = [
        "noun",
        "masc",
        "fem",
        "neut",
        "m.",
        "f.",
        "nt.",
    ]

    return bool(gender or any(marker in pos for marker in noun_markers))


def detect_ending(lemma):
    lemma = normalize(lemma)

    endings = sorted(PALI_FINALS, key=len, reverse=True)

    for ending in endings:
        if lemma.endswith(ending):
            return ending

    return "consonant"


def assign_declension_class(lemma, gender):
    ending = detect_ending(lemma)

    irregulars = {
        "go": "irregular_go",
        "rājā": "irregular_rājan",
        "brahmā": "irregular_brahman",
        "attā": "irregular_attan",
        "sakhā": "irregular_sakhan",
        "pumā": "irregular_puman",
    }

    if lemma in irregulars:
        return irregulars[lemma], ending

    if not gender:
        return f"unknown_{ending}", ending

    class_map = {
        ("m", "a"): "m_a_regular",
        ("m", "i"): "m_i_regular",
        ("m", "ī"): "m_ī_regular",
        ("m", "u"): "m_u_regular",
        ("m", "ū"): "m_ū_regular",
        ("m", "ā"): "m_ā_irregular_or_contract",
        ("m", "ant"): "m_ant_stem",
        ("m", "in"): "m_in_stem",
        ("m", "an"): "m_an_stem",
        ("m", "ar"): "m_ar_stem",

        ("f", "ā"): "f_ā_regular",
        ("f", "i"): "f_i_regular",
        ("f", "ī"): "f_ī_regular",
        ("f", "u"): "f_u_regular",
        ("f", "ū"): "f_ū_regular",

        ("nt", "a"): "nt_a_regular",
        ("nt", "i"): "nt_i_regular",
        ("nt", "u"): "nt_u_regular",
        ("nt", "ant"): "nt_ant_stem",
        ("nt", "in"): "nt_in_stem",
    }

    return class_map.get((gender, ending), f"{gender}_{ending}_needs_review"), ending


def main():
    overall_start = time.time()

    print("=" * 70)
    print("DPD NOUN EXTRACTOR")
    print("=" * 70)
    print()

    print("Opening database:")
    print(f"    {DB_PATH}")

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    print("Connection successful.")
    print()

    table = pick_table(conn)

    print("Using table:")
    print(f"    {table}")
    print()

    columns = get_columns(conn, table)

    print("Available columns:")
    for column in columns:
        print(f"    {column}")
    print()

    lemma_field = pick_field(columns, FIELD_CANDIDATES["lemma"])
    pos_field = pick_field(columns, FIELD_CANDIDATES["pos"], required=False)
    gender_field = pick_field(columns, FIELD_CANDIDATES["gender"], required=False)

    print("Detected fields:")
    print(f"    Lemma field : {lemma_field}")
    print(f"    POS field   : {pos_field}")
    print(f"    Gender field: {gender_field}")
    print()

    print("Loading database rows...")

    load_start = time.time()
    rows = conn.execute(f"SELECT * FROM {table}").fetchall()
    load_time = time.time() - load_start

    print(f"Loaded {len(rows):,} rows.")
    print(f"Took {load_time:.2f} seconds.")
    print()

    output = []

    noun_count = 0
    skip_count = 0
    blank_lemma_count = 0
    unknown_gender = 0
    class_counts = {}

    print("Beginning extraction...")
    print("First ten extracted entries will be shown below.")
    print()

    extract_start = time.time()

    for index, row in enumerate(rows, start=1):
        if index % 1000 == 0:
            percent = index / len(rows) * 100 if rows else 100
            print(
                f"[{index:,}/{len(rows):,}] "
                f"{percent:5.1f}% complete   "
                f"Nouns found: {noun_count:,}   "
                f"Skipped: {skip_count:,}",
                end="\r",
                flush=True,
            )

        lemma = normalize(row[lemma_field])

        if not lemma:
            blank_lemma_count += 1
            skip_count += 1
            continue

        pos_text = row[pos_field] if pos_field else ""
        gender_text = row[gender_field] if gender_field else ""

        if not is_noun(pos_text, gender_text):
            skip_count += 1
            continue

        gender = detect_gender(gender_text) or detect_gender(pos_text)

        if gender == "":
            unknown_gender += 1

        declension_class, ending = assign_declension_class(lemma, gender)

        entry = {
            "lemma": lemma,
            "pos": "noun",
            "gender": gender,
            "ending": ending,
            "declension_class": declension_class,
        }

        output.append(entry)

        noun_count += 1

        class_counts.setdefault(declension_class, 0)
        class_counts[declension_class] += 1

        if noun_count <= 10:
            print(
                f"Example {noun_count}: "
                f"{lemma:25} "
                f"gender={gender or 'unknown':8} "
                f"ending={ending:10} "
                f"class={declension_class}"
            )

    extract_time = time.time() - extract_start

    print()
    print()
    print("Extraction complete.")
    print(f"Extraction took {extract_time:.2f} seconds.")
    print(f"{noun_count:,} noun entries found.")
    print()

    print("Sorting output...")
    output = sorted(output, key=lambda x: x["lemma"])

    json_path = "dpd_noun_classes.json"
    csv_path = "dpd_noun_classes.csv"

    print(f"Writing JSON: {json_path}")

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Writing CSV: {csv_path}")

    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "lemma",
                "pos",
                "gender",
                "ending",
                "declension_class",
            ],
        )
        writer.writeheader()
        writer.writerows(output)

    elapsed = time.time() - overall_start

    print()
    print("=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"Rows processed      : {len(rows):,}")
    print(f"Nouns extracted     : {noun_count:,}")
    print(f"Skipped             : {skip_count:,}")
    print(f"Blank lemmas        : {blank_lemma_count:,}")
    print(f"Unknown genders     : {unknown_gender:,}")
    print(f"Total time          : {elapsed:.2f} seconds")
    print()

    print("Declension classes:")
    print("-" * 70)

    for cls in sorted(class_counts):
        print(f"{cls:35} {class_counts[cls]:8,}")

    print()
    print("Files written:")
    print(f"    JSON -> {json_path}")
    print(f"    CSV  -> {csv_path}")
    print()
    print("Done.")


if __name__ == "__main__":
    main()