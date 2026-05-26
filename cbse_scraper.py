#!/usr/bin/env python3
"""
CBSE Tender Scraper & Parser Utility
Extracts structured tender records from eprocure.gov.in (GeM-CPPP).
Supports local HTML parsing and live multi-page scraping.
"""

import os
import sys
import time
import json
import csv
import logging
import argparse
import base64
import requests
from bs4 import BeautifulSoup

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("TenderScraper")

# Constants
BASE_SEARCH_HASH = "byYXJjaGl2ZWR0ZW5kZXJzQTEzaDFDZW50cmFsIEJvYXJkIG9mIFNlY29uZGFyeSBFZHVjYXRpb25BMTNoMXNlbGVjdEExM2gxbnVsbEExM2gxbnVsbA=="
BASE_URL = f"https://eprocure.gov.in/cppp/tendersearch/cpppdata/{BASE_SEARCH_HASH}"
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5"
}

def parse_html_content(html_content):
    """
    Parses CPPP HTML source code to extract structured tender records.
    Returns a list of dictionaries.
    """
    soup = BeautifulSoup(html_content, "html.parser")
    table = soup.find("table", {"id": "table"})
    if not table:
        logger.warning("No table with id='table' found in the HTML.")
        return []

    records = []
    # In CPPP table layout, rows can be wrapped in individual <tbody> tags or standard <tr> tags
    rows = table.find_all("tr")
    
    for row in rows:
        # Skip header rows
        if row.find("th") or not row.find("td"):
            continue
            
        tds = row.find_all("td")
        if len(tds) < 7:
            continue
            
        # 1. Serial Number
        sl_no_raw = tds[0].get_text(strip=True)
        try:
            sl_no = int(sl_no_raw.rstrip("."))
        except ValueError:
            sl_no = sl_no_raw
            
        # 2. Dates
        e_published_date = tds[1].get_text(strip=True)
        bid_closing_date = tds[2].get_text(strip=True)
        tender_opening_date = tds[3].get_text(strip=True)
        
        # 3. Title/Ref.No./Tender ID
        title_td = tds[4]
        a_tag = title_td.find("a")
        
        title = ""
        detail_url = ""
        ref_no = ""
        tender_id = ""
        
        if a_tag:
            title = a_tag.get_text(strip=True)
            detail_url = a_tag.get("href", "")
            if detail_url and detail_url.startswith("/"):
                detail_url = "https://eprocure.gov.in" + detail_url
                
            # Rest of the text (after <a> tag) contains reference no and tender ID
            # Let's extract full text, remove title text, and clean up
            full_td_text = title_td.get_text(strip=True)
            remaining_text = full_td_text.replace(title, "").strip("/")
            
            # Split remainder by "/"
            parts = [p.strip() for p in remaining_text.split("/") if p.strip()]
            if parts:
                tender_id = parts[-1]
                ref_no = "/".join(parts[:-1]) if len(parts) > 1 else ""
                if not ref_no and len(parts) == 1:
                    ref_no = parts[0]
        else:
            # Fallback if no <a> tag
            raw_text = title_td.get_text(strip=True)
            parts = [p.strip() for p in raw_text.split("/") if p.strip()]
            if parts:
                title = parts[0]
                tender_id = parts[-1]
                ref_no = "/".join(parts[1:-1]) if len(parts) > 2 else ""

        # 4. Organisation Name
        org_name = tds[5].get_text(strip=True)
        
        # 5. Corrigendum Link
        corrigendum_td = tds[6]
        corr_a_tag = corrigendum_td.find("a")
        corrigendum_url = ""
        if corr_a_tag:
            corrigendum_url = corr_a_tag.get("href", "")
            if corrigendum_url and corrigendum_url.startswith("/"):
                corrigendum_url = "https://eprocure.gov.in" + corrigendum_url
        else:
            corrigendum_url = corrigendum_td.get_text(strip=True)
            if corrigendum_url == "--":
                corrigendum_url = None
                
        record = {
            "serial_number": sl_no,
            "title": title,
            "reference_number": ref_no,
            "tender_id": tender_id,
            "e_published_date": e_published_date,
            "bid_submission_closing_date": bid_closing_date,
            "tender_opening_date": tender_opening_date,
            "organisation_name": org_name,
            "detail_url": detail_url,
            "corrigendum_url": corrigendum_url
        }
        records.append(record)
        
    return records

def scrape_live_page(page_num, session=None):
    """
    Downloads and parses a specific page from the live eprocure CPPP portal.
    """
    if session is None:
        session = requests.Session()
        
    url = f"{BASE_URL}?page={page_num}"
    logger.info(f"Fetching live data from: {url}")
    
    try:
        response = session.get(url, headers=DEFAULT_HEADERS, timeout=20)
        if response.status_code == 200:
            records = parse_html_content(response.text)
            logger.info(f"Successfully scraped page {page_num}: Extracted {len(records)} records.")
            return records
        else:
            logger.error(f"Failed to fetch page {page_num}. Status code: {response.status_code}")
            return []
    except Exception as e:
        logger.error(f"Error scraping page {page_num}: {e}")
        return []

def save_records(records, output_dir, file_prefix, formats):
    """
    Saves records to CSV and/or JSON files in the specified directory.
    """
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
        
    if "json" in formats or "both" in formats:
        json_path = os.path.join(output_dir, f"{file_prefix}.json")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(records, f, indent=4, ensure_ascii=False)
        logger.info(f"Saved {len(records)} records to JSON: {json_path}")
        
    if "csv" in formats or "both" in formats:
        csv_path = os.path.join(output_dir, f"{file_prefix}.csv")
        if records:
            keys = records[0].keys()
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=keys)
                writer.writeheader()
                writer.writerows(records)
            logger.info(f"Saved {len(records)} records to CSV: {csv_path}")

def display_summary_stats(records):
    """
    Displays a beautiful terminal-based statistical summary of the extracted records.
    """
    if not records:
        print("\nNo records found to display statistics.")
        return

    print("\n" + "="*80)
    print("                      CBSE TENDER DATA EXTRACTION SUMMARY")
    print("="*80)
    print(f"Total Tenders Extracted : {len(records)}")
    
    # Range of dates
    print("\nTender Publication Windows:")
    pub_dates = [r["e_published_date"] for r in records if r["e_published_date"]]
    if pub_dates:
        print(f"  First Published : {pub_dates[-1]}")
        print(f"  Latest Published: {pub_dates[0]}")
        
    # Analyze by Categories or Keywords in Titles
    keywords = ["VEHICLE", "CAR", "MAINTENANCE", "CIVIL", "MEMENTO", "SCANNING", "BIOMETRIC", "AMC"]
    keyword_counts = {kw: 0 for kw in keywords}
    keyword_counts["OTHER"] = 0
    
    for r in records:
        title_upper = r["title"].upper()
        matched = False
        for kw in keywords:
            if kw in title_upper:
                keyword_counts[kw] += 1
                matched = True
        if not matched:
            keyword_counts["OTHER"] += 1
            
    print("\nTender Category Breakdown (based on keywords):")
    for kw, count in sorted(keyword_counts.items(), key=lambda x: x[1], reverse=True):
        if count > 0:
            percentage = (count / len(records)) * 100
            print(f"  - {kw:<15} : {count:>3} ({percentage:.1f}%)")
            
    print("\nSample Extracted Records (Top 3):")
    for i, r in enumerate(records[:3]):
        print(f"\n  [{i+1}] Title      : {r['title']}")
        print(f"      Ref No     : {r['reference_number']}")
        print(f"      Tender ID  : {r['tender_id']}")
        print(f"      Published  : {r['e_published_date']}")
        print(f"      Closing    : {r['bid_submission_closing_date']}")
    print("="*80 + "\n")

def main():
    parser = argparse.ArgumentParser(description="CBSE Tender Scraper & Parser Utility")
    
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--parse-local", type=str, help="Path to local HTML file to parse")
    group.add_argument("--scrape-live", action="store_true", help="Scrape live pages from eprocure.gov.in")
    
    # Scraper config arguments
    parser.add_argument("--start-page", type=int, default=0, help="Drupal page index to start scraping (default: 0 = Page 1)")
    parser.add_argument("--end-page", type=int, default=58, help="Drupal page index to end scraping (default: 58 = Page 59)")
    parser.add_argument("--delay", type=float, default=1.0, help="Polite delay in seconds between page requests (default: 1.0)")
    
    # General output config
    parser.add_argument("--output-dir", type=str, default=".", help="Directory to save CSV/JSON files (default: '.')")
    parser.add_argument("--file-prefix", type=str, default="cbse_tenders", help="Prefix for output filenames")
    parser.add_argument("--format", type=str, choices=["csv", "json", "both"], default="both", help="Export format (default: 'both')")
    
    args = parser.parse_args()
    
    all_records = []
    
    if args.parse_local:
        logger.info(f"Parsing local file: {args.parse_local}")
        if not os.path.exists(args.parse_local):
            logger.error(f"Local file does not exist: {args.parse_local}")
            sys.exit(1)
            
        with open(args.parse_local, "r", encoding="utf-8") as f:
            html_content = f.read()
            
        all_records = parse_html_content(html_content)
        logger.info(f"Extracted {len(all_records)} records from local HTML.")
        
    elif args.scrape_live:
        logger.info(f"Starting live scrape from page {args.start_page} to {args.end_page}...")
        session = requests.Session()
        
        for p in range(args.start_page, args.end_page + 1):
            page_records = scrape_live_page(p, session)
            if page_records:
                all_records.extend(page_records)
            else:
                # If a page returns empty, we might have hit the end of pagination or a transient issue
                logger.info(f"No records found or error on page {p}. Stopping.")
                break
                
            if p < args.end_page:
                logger.debug(f"Sleeping for {args.delay} seconds...")
                time.sleep(args.delay)
                
        logger.info(f"Completed live scraping. Total records extracted: {len(all_records)}")
        
    if all_records:
        # Sort records by serial number descending to keep them ordered
        try:
            all_records.sort(key=lambda x: x.get("serial_number", 0) if isinstance(x.get("serial_number"), int) else 0, reverse=True)
        except Exception:
            pass
            
        save_records(all_records, args.output_dir, args.file_prefix, args.format)
        display_summary_stats(all_records)
    else:
        logger.warning("No records extracted. Nothing to save.")

if __name__ == "__main__":
    main()
