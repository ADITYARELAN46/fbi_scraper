import csv, re, time
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

BASE = "https://www.fbi.gov/news/press-releases"

def fetch_html(play, url, wait=1.0):
    browser = play.chromium.launch(headless=True)
    ctx = browser.new_context(
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        )
    )
    page = ctx.new_page()
    page.goto(url, wait_until="domcontentloaded", timeout=45000)
    time.sleep(wait)  # small settle
    html = page.content()
    ctx.close()
    browser.close()
    return html

def normalize_date(raw):
    if not raw:
        return ""
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S",
                "%m.%d.%Y", "%m/%d/%Y", "%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except Exception:
            pass
    return raw

def parse_article(play, url):
    html = fetch_html(play, url)
    soup = BeautifulSoup(html, "html.parser")

    title = ""
    h1 = soup.find("h1")
    if h1: title = h1.get_text(strip=True)
    if not title:
        m = soup.find("meta", property="og:title")
        if m and m.get("content"): title = m["content"].strip()
    if not title and soup.title:
        title = soup.title.get_text(strip=True)

    date_text = None
    t = soup.find("time")
    if t and (t.get("datetime") or t.get_text(strip=True)):
        date_text = t.get("datetime") or t.get_text(strip=True)
    if not date_text:
        m = soup.find("meta", {"property": "article:published_time"})
        if m and m.get("content"): date_text = m["content"].strip()
    if not date_text:
        for key in ("dcterms.date", "DC.date", "date"):
            m = soup.find("meta", {"name": key})
            if m and m.get("content"):
                date_text = m["content"].strip()
                break
    if not date_text:
        text = soup.get_text(" ", strip=True)
        m = re.search(r"\b(\d{2}\.\d{2}\.\d{4})\b", text)
        if m:
            date_text = m.group(1)
        else:
            m2 = re.search(r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},\s+\d{4}",
                           text, flags=re.IGNORECASE)
            if m2: date_text = m2.group(0)

    return normalize_date(date_text or ""), title, url

def parse_listing(play, url):
    html = fetch_html(play, url)
    soup = BeautifulSoup(html, "html.parser")
    urls = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "/news/press-releases/" in href and not href.rstrip("/").endswith("press-releases"):
            urls.append(urljoin(url, href))
    # de-dup preserve order
    seen, out = set(), []
    for u in urls:
        if u not in seen:
            seen.add(u); out.append(u)
    return out

def scrape(max_pages=2, step=20, out_csv="fbi_press_releases.csv"):
    rows = []
    with sync_playwright() as play:
        page_url = BASE
        offset = 0
        seen = set()
        for i in range(max_pages):
            print(f"[{i+1}/{max_pages}] {page_url}")
            links = parse_listing(play, page_url)
            if len(links) > step: links = links[:step]
            for u in links:
                if u in seen: continue
                seen.add(u)
                try:
                    date_str, title, final_url = parse_article(play, u)
                    rows.append((date_str, title, final_url))
                except Exception as e:
                    print("  skip:", u, e)
                time.sleep(0.6)
            offset += step
            sep = "&" if "?" in page_url else "?"
            page_url = (re.sub(r"b_start:int=\d+", f"b_start:int={offset}", page_url)
                        if "b_start:int=" in page_url
                        else f"{BASE}{sep}b_start:int={offset}")
            time.sleep(0.8)

    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["date","title","url"]); w.writerows(rows)
    print(f"Saved {len(rows)} rows to {out_csv}")

if __name__ == "__main__":
    import re
    scrape(max_pages=3, step=20, out_csv="fbi_press_releases.csv")
