#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import csv
import json
import os
import re
import sqlite3
import sys
import time
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

SOURCE_URL = "https://www.animationguild.ir/user"
SOURCE_NAME = "انجمن صنفی فیلم‌سازان انیمیشن ایران"
USER_AGENT = "CGVoteMemberImporter/1.0 (public directory import)"
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")


def clean_text(value):
    value = unicodedata.normalize("NFC", value or "")
    value = value.replace("\u200c", "‌")
    return re.sub(r"\s+", " ", value).strip()


def normalized_name(value):
    value = unicodedata.normalize("NFKC", clean_text(value)).lower()
    value = re.sub(r"[\u0640\u200c\u200d\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", value)
    translation = {
        "ي": "ی", "ى": "ی", "ئ": "ی",
        "ك": "ک",
        "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
        "ؤ": "و", "ة": "ه"
    }
    value = value.translate(str.maketrans(translation))
    value = re.sub(r"[\u0653-\u065f\u0670]", "", value)
    value = re.sub(r"[^\w\u0600-\u06ff]+", " ", value, flags=re.UNICODE)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def get_soup(session, url):
    response = session.get(url, timeout=30)
    response.raise_for_status()
    response.encoding = response.apparent_encoding or "utf-8"
    return BeautifulSoup(response.text, "html.parser")


def parse_directory(session):
    soup = get_soup(session, SOURCE_URL)
    records = []
    seen_source_urls = set()

    for anchor in soup.select("a[href]"):
        name = clean_text(anchor.get_text(" ", strip=True))
        href = anchor.get("href", "").strip()
        profile_url = urljoin(SOURCE_URL, href)

        if not name or not href:
            continue
        if "/qr/" not in profile_url:
            continue
        if "animationguild.ir" not in profile_url:
            continue
        if profile_url in seen_source_urls:
            continue

        seen_source_urls.add(profile_url)
        records.append({
            "source_record_id": "guild-" + str(len(records) + 1).zfill(4),
            "name": name,
            "normalized_name": normalized_name(name),
            "source_organization": SOURCE_NAME,
            "source_directory_url": SOURCE_URL,
            "source_profile_url": profile_url,
            "source_status": "listed",
            "profile_details_status": "not_fetched",
            "profile_text": None,
            "education": [],
            "work_history": [],
            "projects": [],
            "photo_url": None,
            "identity_verified_by_cgvote": False,
            "owner_claimed": False,
            "imported_at": datetime.now(timezone.utc).isoformat(),
        })

    return records



def extract_section(lines, heading, end_headings):
    try:
        start = lines.index(heading) + 1
    except ValueError:
        return []
    end = len(lines)
    for index in range(start, len(lines)):
        if lines[index] in end_headings:
            end = index
            break
    return [line for line in lines[start:end] if line]

def extract_profile_photo(soup, profile_url, member_name, qrc):
    candidates = []
    for image in soup.select("img"):
        attrs = image.attrs
        raw_url = attrs.get("src") or attrs.get("data-src") or attrs.get("data-original")
        if not raw_url and attrs.get("srcset"):
            raw_url = attrs.get("srcset").split(",")[0].strip().split(" ")[0]
        if not raw_url:
            continue
        image_url = urljoin(profile_url, raw_url.strip())
        if not image_url.startswith(("http://", "https://")):
            continue
        if image_url.lower().endswith(".svg") or image_url.startswith("data:"):
            continue
        alt = clean_text(attrs.get("alt", ""))
        title = clean_text(attrs.get("title", ""))
        classes = attrs.get("class", [])
        if isinstance(classes, str):
            classes = classes.split()
        class_text = " ".join(classes).lower()
        score = 0
        lower_url = image_url.lower()
        if qrc and qrc.lower() in lower_url:
            score += 100
        if "avatar" in lower_url or "profile" in lower_url or "user" in lower_url:
            score += 35
        if "avatar" in class_text or "profile" in class_text or "user" in class_text:
            score += 25
        if alt and alt == member_name:
            score += 50
        if title and title == member_name:
            score += 40
        if score:
            candidates.append((score, image_url, alt))
    candidates.sort(key=lambda item: item[0], reverse=True)
    if candidates:
        return candidates[0][1], candidates[0][2], [item[1] for item in candidates]
    return None, "", []


def value_after_label(lines, label):
    try:
        index = lines.index(label)
    except ValueError:
        return ""
    if index + 1 < len(lines):
        return lines[index + 1]
    return ""


def enrich_profiles(session, records, delay):
    for index, record in enumerate(records):
        try:
            soup = get_soup(session, record["source_profile_url"])
            lines = [
                clean_text(line)
                for line in soup.get_text("\n").splitlines()
            ]
            lines = [line for line in lines if line]
            record["profile_text"] = "\n".join(lines)
            record["profile_details_status"] = "public_page_fetched"
            match = re.search(r"[?&]qrc=([a-fA-F0-9]+)", record["source_profile_url"])
            qrc = match.group(1) if match else ""
            photo_url, photo_alt, photo_candidates = extract_profile_photo(
                soup, record["source_profile_url"], record["name"], qrc
            )
            record["photo_url"] = photo_url
            record["photo_alt"] = photo_alt
            record["photo_candidates"] = photo_candidates
            record["photo_status"] = "found_in_profile_html" if photo_url else "not_found_in_profile_html"
            record["membership_start"] = value_after_label(lines, "تاریخ شروع عضویت")
            record["membership_status"] = value_after_label(lines, "وضعیت")
            record["education"] = extract_section(lines, "اطلاعات تحصیلی", ("شرکت در جشنواره هاو فستیوال ها", "سوابق کاری"))
            record["festivals"] = extract_section(lines, "شرکت در جشنواره هاو فستیوال ها", ("سوابق کاری",))
            record["work_history"] = extract_section(lines, "سوابق کاری", ("اشتراک در خبرنامه", "تماس با ما"))
            record["projects"] = parse_projects(record["work_history"])
        except requests.RequestException as exc:
            record["profile_details_status"] = "fetch_error"
            record["profile_fetch_error"] = str(exc)[:300]

        if index + 1 < len(records):
            time.sleep(delay)


def parse_projects(work_history):
    projects = []
    current = []

    def is_period_line(value):
        return bool(re.search(r"(?:13|14|20)\\d{2}|\\d{4}\\s*[-–/]\\s*(?:(?:13|14|20)\\d{2}|\\d{2})|درحال ساخت|در حال ساخت|تولید", value))

    for line in work_history:
        current.append(line)
        if is_period_line(line):
            block = current[:]
            current = []
            if block:
                projects.append({
                    "title": block[0],
                    "role": block[1] if len(block) > 1 else "",
                    "organization": block[2] if len(block) > 2 else "",
                    "credits": block[3:-1] if len(block) > 4 else [],
                    "period": block[-1] if len(block) > 1 else "",
                    "source_lines": block,
                })

    if current:
        projects.append({
            "title": current[0],
            "role": current[1] if len(current) > 1 else "",
            "organization": current[2] if len(current) > 2 else "",
            "credits": current[3:] if len(current) > 3 else [],
            "period": "",
            "source_lines": current,
        })

    return projects


def write_outputs(records):
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    json_path = os.path.join(OUTPUT_DIR, "members.json")
    search_index_path = os.path.join(OUTPUT_DIR, "search-index.json")
    csv_path = os.path.join(OUTPUT_DIR, "members.csv")
    db_path = os.path.join(OUTPUT_DIR, "members.sqlite3")

    payload = {
        "source": SOURCE_URL,
        "source_organization": SOURCE_NAME,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "record_count": len(records),
        "records": records,
    }

    with open(json_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)

    search_payload = {
        "source": SOURCE_URL,
        "count": len(records),
        "records": [
            {
                "id": record["source_record_id"],
                "name": record["name"],
                "url": record["source_profile_url"],
                "normalized_name": normalized_name(record["name"]),
            }
            for record in records
        ],
    }
    with open(search_index_path, "w", encoding="utf-8") as handle:
        json.dump(search_payload, handle, ensure_ascii=False, indent=2)

    fields = [
        "source_record_id", "name", "normalized_name",
        "source_organization", "source_profile_url",
        "source_status", "profile_details_status",
        "identity_verified_by_cgvote", "owner_claimed",
    ]
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for record in records:
            writer.writerow({key: record.get(key) for key in fields})

    connection = sqlite3.connect(db_path)
    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS imported_members (
                source_record_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                normalized_name TEXT NOT NULL,
                source_organization TEXT NOT NULL,
                source_directory_url TEXT NOT NULL,
                source_profile_url TEXT NOT NULL UNIQUE,
                source_status TEXT NOT NULL,
                profile_details_status TEXT NOT NULL,
                profile_text TEXT,
                education_json TEXT NOT NULL,
                work_history_json TEXT NOT NULL,
                projects_json TEXT NOT NULL,
                photo_url TEXT,
                identity_verified_by_cgvote INTEGER NOT NULL DEFAULT 0,
                owner_claimed INTEGER NOT NULL DEFAULT 0,
                imported_at TEXT NOT NULL
            )
        """)
        connection.execute("DELETE FROM imported_members")
        for record in records:
            connection.execute("""
                INSERT INTO imported_members VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
            """, (
                record["source_record_id"],
                record["name"],
                record["normalized_name"],
                record["source_organization"],
                record["source_directory_url"],
                record["source_profile_url"],
                record["source_status"],
                record["profile_details_status"],
                record.get("profile_text"),
                json.dumps(record.get("education", []), ensure_ascii=False),
                json.dumps(record.get("work_history", []), ensure_ascii=False),
                json.dumps(record.get("projects", []), ensure_ascii=False),
                record.get("photo_url"),
                int(record.get("identity_verified_by_cgvote", False)),
                int(record.get("owner_claimed", False)),
                record["imported_at"],
            ))
        connection.commit()
    finally:
        connection.close()

    print("Imported source records: {0}".format(len(records)))
    print("JSON: {0}".format(json_path))
    print("CSV: {0}".format(csv_path))
    print("SQLite: {0}".format(db_path))


def main():
    parser = argparse.ArgumentParser(
        description="Import public Animation Guild directory entries."
    )
    parser.add_argument(
        "--details",
        action="store_true",
        help="Fetch each public QR profile page as well as the directory."
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.8,
        help="Seconds between profile requests when --details is enabled."
    )
    args = parser.parse_args()

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    try:
        records = parse_directory(session)
        if args.details:
            enrich_profiles(session, records, max(0.5, args.delay))
        write_outputs(records)
    except requests.RequestException as exc:
        print("Source fetch failed: {0}".format(exc), file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
