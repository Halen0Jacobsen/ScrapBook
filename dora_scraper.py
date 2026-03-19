"""
Web scraper for Colorado DORA EFI Document Search
Endpoint: https://www.dora.state.co.us/pls/efi/EFI_SEARCH_UI.getDocumentResults
"""
import requests
from bs4 import BeautifulSoup
import csv
import json
import os
import re
from datetime import datetime
from urllib.parse import urljoin, urlparse
BASE_URL = "https://www.dora.state.co.us/pls/efi/EFI_SEARCH_UI.getDocumentResults"
PARAMS = {
    "p_title": "Comanche",
    "p_sort": "FILING_DATE",
    "p_direction": "DESC",
}
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Referer": "https://www.dora.state.co.us/",
}
def fetch_results(params=PARAMS) -> BeautifulSoup | None:
    """Fetch the search results page and return a BeautifulSoup object."""
    try:
        resp = requests.get(BASE_URL, params=params, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        print(f"[OK] Status {resp.status_code} — URL: {resp.url}")
        return BeautifulSoup(resp.text, "html.parser")
    except requests.exceptions.HTTPError as e:
        print(f"[ERROR] HTTP error: {e}")
    except requests.exceptions.ConnectionError as e:
        print(f"[ERROR] Connection error: {e}")
    except requests.exceptions.Timeout:
        print("[ERROR] Request timed out.")
    except requests.exceptions.RequestException as e:
        print(f"[ERROR] Request failed: {e}")
    return None
def parse_results(soup: BeautifulSoup) -> list[dict]:
    """
    Parse document results from the HTML response.
    Adjust the selectors below to match the actual table structure of the page.
    """
    records = []
    # --- Locate the results table ---
    # Common patterns for Oracle-generated pages; adjust tag/class/id as needed.
    table = (
        soup.find("table", {"id": "results"})
        or soup.find("table", class_="results")
        or soup.find("table")          # fallback: first table on the page
    )
    if not table:
        print("[WARN] No table found in the response. Check the page structure.")
        return records
    rows = table.find_all("tr")
    if not rows:
        print("[WARN] Table found but contains no rows.")
        return records
    # Extract headers from the first row
    headers = [th.get_text(strip=True) for th in rows[0].find_all(["th", "td"])]
    print(f"[INFO] Columns detected: {headers}")
    # Extract data rows
    for row in rows[1:]:
        cells = row.find_all("td")
        if not cells:
            continue
        record = {}
        for i, cell in enumerate(cells):
            col_name = headers[i] if i < len(headers) else f"col_{i}"
            # Capture both text and any href links within the cell
            link = cell.find("a")
            record[col_name] = cell.get_text(strip=True)
            if link and link.get("href"):
                record[f"{col_name}_url"] = link["href"]
        records.append(record)
    print(f"[INFO] Parsed {len(records)} record(s).")
    return records
def save_csv(records: list[dict], filename: str = None) -> str:
    """Save records to a CSV file."""
    if not records:
        print("[WARN] No records to save.")
        return ""
    filename = filename or f"dora_results_{datetime.now():%Y%m%d_%H%M%S}.csv"
    fieldnames = list(records[0].keys())
    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)
    print(f"[OK] Saved {len(records)} record(s) to '{filename}'.")
    return filename
def save_json(records: list[dict], filename: str = None) -> str:
    """Save records to a JSON file."""
    if not records:
        print("[WARN] No records to save.")
        return ""
    filename = filename or f"dora_results_{datetime.now():%Y%m%d_%H%M%S}.json"
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, ensure_ascii=False)
    print(f"[OK] Saved {len(records)} record(s) to '{filename}'.")
    return filename
def download_documents(records: list[dict], download_dir: str = "documents") -> list[dict]:
    """
    For each record that has a *_url field, download the linked document and
    save it to download_dir.  Adds a 'local_path' key to each record for every
    downloaded file.
    """
    os.makedirs(download_dir, exist_ok=True)
    for record in records:
        url_keys = [k for k in record if k.endswith("_url")]
        for url_key in url_keys:
            raw_url = record[url_key]
            # Resolve relative URLs against the base
            doc_url = urljoin(BASE_URL, raw_url)
            try:
                resp = requests.get(doc_url, headers=HEADERS, timeout=60)
                resp.raise_for_status()
                # Determine filename from Content-Disposition or URL path
                disposition = resp.headers.get("Content-Disposition", "")
                fname_match = re.search(r'filename="?([^";]+)"?', disposition)
                if fname_match:
                    filename = fname_match.group(1).strip()
                else:
                    filename = os.path.basename(urlparse(doc_url).path) or "document"
                    if not os.path.splitext(filename)[1]:
                        ct = resp.headers.get("Content-Type", "")
                        ext = ".pdf" if "pdf" in ct else ".html" if "html" in ct else ".bin"
                        filename += ext
                # Avoid collisions by prefixing with a timestamp if file exists
                dest = os.path.join(download_dir, filename)
                if os.path.exists(dest):
                    base, ext = os.path.splitext(filename)
                    dest = os.path.join(download_dir, f"{base}_{datetime.now():%Y%m%d_%H%M%S}{ext}")
                with open(dest, "wb") as fh:
                    fh.write(resp.content)
                local_key = url_key.replace("_url", "_local_path")
                record[local_key] = dest
                print(f"[OK] Downloaded '{filename}' → '{dest}'")
            except requests.exceptions.RequestException as e:
                print(f"[ERROR] Failed to download {doc_url}: {e}")
    return records


def scrape(params=PARAMS, output="csv", download_docs: bool = False) -> list[dict]:
    """Main entry point: fetch, parse, and optionally save results."""
    print(f"[INFO] Fetching results for params: {params}")
    soup = fetch_results(params)
    if not soup:
        return []
    records = parse_results(soup)
    if download_docs:
        records = download_documents(records)
    if output == "csv":
        save_csv(records)
    elif output == "json":
        save_json(records)
    elif output == "both":
        save_csv(records)
        save_json(records)
    return records
# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    results = scrape(output="csv", download_docs=True)
    # Quick preview of the first 3 records
    for r in results[:3]:
        print(r)
