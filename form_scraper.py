"""
SportsbetFormScraper — automatically fetches runner form stats from sportsbetform.com.au
No login required. Provides: career win%, track condition stats, distance stats, barrier stats,
spell stats, weight stats, field size stats.
"""

import requests
import re
import json
import sqlite3
import time
import logging
from datetime import datetime, date, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import defaultdict

logger = logging.getLogger(__name__)

FORM_BASE = 'https://www.sportsbetform.com.au'
FORM_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml',
    'Referer': 'https://www.sportsbet.com.au/',
}
CACHE_DB = 'form_cache.db'
CACHE_HOURS = 12   # re-fetch competitor stats after this many hours


# ── helpers ──────────────────────────────────────────────────────────────────

def _norm_meeting(name: str) -> str:
    """Normalise meeting name for fuzzy matching: lowercase, replace punctuation/spaces with _."""
    return re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')


def _parse_pct(text: str) -> float:
    """Parse '33.33%' or '-' → float 0–100."""
    m = re.search(r'([\d.]+)%', text or '')
    return float(m.group(1)) if m else 0.0


def _parse_stats_table(html_fragment: str) -> dict:
    """Parse one <table> fragment into {row_title: {starts, wins, win_rate, place_rate, roi}}."""
    rows = {}
    for tr in re.findall(r'<tr[^>]*>(.*?)</tr>', html_fragment, re.DOTALL):
        tds = re.findall(r'<td[^>]*>(.*?)</td>', tr, re.DOTALL)
        if len(tds) >= 7:
            title = re.sub(r'<[^>]+>', '', tds[0]).strip()
            starts = re.sub(r'<[^>]+>', '', tds[1]).strip()
            wins = re.sub(r'<[^>]+>', '', tds[2]).strip()
            win_r = re.sub(r'<[^>]+>', '', tds[5]).strip()
            plc_r = re.sub(r'<[^>]+>', '', tds[6]).strip()
            roi_td = re.sub(r'<[^>]+>', '', tds[8]).strip() if len(tds) > 8 else ''
            rows[title] = {
                'starts': int(starts) if starts.isdigit() else 0,
                'wins': int(wins) if wins.isdigit() else 0,
                'win_rate': _parse_pct(win_r),
                'place_rate': _parse_pct(plc_r),
                'roi': roi_td,
            }
    return rows


# ── cache ─────────────────────────────────────────────────────────────────────

class FormCache:
    def __init__(self, db_path=CACHE_DB):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS competitor_stats (
                competitor_id TEXT PRIMARY KEY,
                name TEXT,
                data_json TEXT,
                fetched_at TEXT
            )''')
            conn.execute('''CREATE TABLE IF NOT EXISTS meeting_index (
                fetch_date TEXT PRIMARY KEY,
                data_json TEXT,
                fetched_at TEXT
            )''')

    def get_competitor(self, competitor_id: str):
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                'SELECT data_json, fetched_at FROM competitor_stats WHERE competitor_id=?',
                (competitor_id,)
            ).fetchone()
        if not row:
            return None
        fetched = datetime.fromisoformat(row[1])
        if datetime.now() - fetched > timedelta(hours=CACHE_HOURS):
            return None  # stale
        return json.loads(row[0])

    def set_competitor(self, competitor_id: str, name: str, data: dict):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                'INSERT OR REPLACE INTO competitor_stats (competitor_id, name, data_json, fetched_at) VALUES (?,?,?,?)',
                (competitor_id, name, json.dumps(data), datetime.now().isoformat())
            )

    def get_meeting_index(self, for_date: str):
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                'SELECT data_json, fetched_at FROM meeting_index WHERE fetch_date=?',
                (for_date,)
            ).fetchone()
        if not row:
            return None
        fetched = datetime.fromisoformat(row[1])
        if datetime.now() - fetched > timedelta(minutes=30):
            return None  # refresh meetings every 30min
        return json.loads(row[0])

    def set_meeting_index(self, for_date: str, data: dict):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                'INSERT OR REPLACE INTO meeting_index (fetch_date, data_json, fetched_at) VALUES (?,?,?)',
                (for_date, json.dumps(data), datetime.now().isoformat())
            )


# ── main scraper ──────────────────────────────────────────────────────────────

class SportsbetFormScraper:
    def __init__(self, db_path=CACHE_DB, max_workers=10):
        self.session = requests.Session()
        self.session.headers.update(FORM_HEADERS)
        self.cache = FormCache(db_path)
        self.max_workers = max_workers

    # ── Meeting index ──────────────────────────────────────────────────────

    def get_meeting_index(self, for_date: str | None = None) -> dict:
        """
        Returns {norm_meeting_name: {'meeting_id': str, 'date': str, 'race_ids': [str, ...]}}
        for today (or for_date in YYYYMMDD format).
        """
        if for_date is None:
            for_date = date.today().strftime('%Y%m%d')

        cached = self.cache.get_meeting_index(for_date)
        if cached:
            return cached

        try:
            resp = self.session.get(FORM_BASE + '/', timeout=10)
            resp.raise_for_status()
        except Exception as e:
            logger.error(f'Failed to fetch sportsbetform homepage: {e}')
            return {}

        html = resp.text

        # Extract meetings from PDF links: 20260324_port_macquarie_434035.pdf
        meetings_raw = re.findall(
            r'puntcdn\.com/form-guides-sportsbet/(\d{8})_([a-z_]+)_(\d+)\.pdf', html
        )
        # Deduplicate (each appears twice — PDF + booklet)
        seen = set()
        meetings_info = {}
        for mdate, mname, mid in meetings_raw:
            key = mid
            if key not in seen:
                seen.add(key)
                meetings_info[mid] = {'name': mname, 'date': mdate, 'meeting_id': mid}

        # Extract race links: /434035/3292502/
        race_links = re.findall(r'/(\d{6})/(\d{7})/', html)
        meeting_races: dict[str, list] = defaultdict(list)
        for mid, rid in race_links:
            if mid not in meeting_races or rid not in meeting_races[mid]:
                meeting_races[mid].append(rid)

        # Build normalised index
        index = {}
        for mid, info in meetings_info.items():
            norm = info['name']  # already normalised in the URL (port_macquarie etc.)
            race_ids = sorted(set(meeting_races.get(mid, [])))
            index[norm] = {
                'meeting_id': mid,
                'date': info['date'],
                'race_ids': race_ids,
            }

        self.cache.set_meeting_index(for_date, index)
        return index

    # ── Race page → competitor IDs ─────────────────────────────────────────

    def get_race_competitor_ids(self, meeting_id: str, race_id: str) -> list[dict]:
        """
        Returns [{name, competitor_id}] for all runners in the race page.
        """
        try:
            resp = self.session.get(f'{FORM_BASE}/{meeting_id}/{race_id}/', timeout=10)
            resp.raise_for_status()
        except Exception as e:
            logger.warning(f'Failed race page {meeting_id}/{race_id}: {e}')
            return []

        html = resp.text
        runners = re.findall(r'class="runner-name"[^>]*>\s*([^<]{2,40})\s*<', html)
        comp_ids = re.findall(r'/Competitor/(\d+)/', html)
        # comp_ids appear in order matching runners (each runner has one link)
        unique_ids = list(dict.fromkeys(comp_ids))  # preserve order, deduplicate

        result = []
        for i, name in enumerate(runners):
            cid = unique_ids[i] if i < len(unique_ids) else None
            result.append({'name': name.strip(), 'competitor_id': cid})
        return result

    # ── Competitor stats page ──────────────────────────────────────────────

    def get_competitor_stats(self, competitor_id: str, name: str = '') -> dict:
        """
        Returns full stats dict for a competitor. Uses cache where possible.
        """
        cached = self.cache.get_competitor(competitor_id)
        if cached:
            return cached

        try:
            resp = self.session.get(
                f'{FORM_BASE}/Competitor/{competitor_id}/', timeout=10
            )
            resp.raise_for_status()
        except Exception as e:
            logger.warning(f'Failed competitor {competitor_id}: {e}')
            return {}

        stats = self._parse_competitor_page(resp.text, name)
        self.cache.set_competitor(competitor_id, name, stats)
        return stats

    def _parse_competitor_page(self, html: str, name: str = '') -> dict:
        """Parse the competitor stats HTML into a structured dict."""
        # Split into table blocks by their title header
        tables = re.findall(
            r'<th class="title">([^<]+)<.*?</table>', html, re.DOTALL
        )
        # Each table: (title_text, html)
        table_blocks = re.findall(
            r'<table[^>]*>(.*?)</table>', html, re.DOTALL
        )

        result = {
            'name': name,
            'career': {},
            'last_12m': {},
            'last_10': {},
            'track_conditions': {},   # {'Good': {win_rate, place_rate, starts}, ...}
            'distance': {},           # {'0 - 1000m': {...}, ...}
            'barrier': {},
            'spells': {},             # {'First Up': {...}, ...}
            'weight': {},
            'field_size': {},
        }

        # Map section headers to result keys
        section_map = {
            'overall stats': None,   # handled specially
            'track conditions': 'track_conditions',
            'track types': None,     # skip
            'distance': 'distance',
            'barrier': 'barrier',
            'spells': 'spells',
            'weight': 'weight',
            'field size': 'field_size',
            'prize money': None,     # skip
            'monthly breakdown': None,
            'yearly breakdown': None,
        }

        for block_html in table_blocks:
            # Get title
            title_m = re.search(r'<th class="title">([^<\n]+)', block_html)
            if not title_m:
                continue
            title = title_m.group(1).strip().lower()

            # Determine subtitle (Career / Last 12 Months)
            subtitle_m = re.search(r'<span class="subtitle">([^<]*)</span>', block_html)
            subtitle = subtitle_m.group(1).strip().lower() if subtitle_m else ''

            rows = _parse_stats_table(block_html)

            if 'overall stats' in title:
                if 'career' in subtitle or subtitle == '':
                    result['career'] = rows.get('Career', {})
                    result['last_12m'] = rows.get('12 Months', {})
                    result['last_10'] = rows.get('Last 10', {})
            else:
                dest_key = None
                for k, v in section_map.items():
                    if k in title and v:
                        dest_key = v
                        break

                if dest_key and 'career' in subtitle:
                    result[dest_key] = rows

        return result

    # ── Match Neds race to Sportsbet meeting ──────────────────────────────

    def match_meeting(self, neds_meeting_name: str, index: dict) -> tuple[str | None, dict | None]:
        """
        Try to find the sportsbetform meeting entry matching a Neds meeting name.
        Returns (norm_name, meeting_info) or (None, None).
        """
        norm = _norm_meeting(neds_meeting_name)

        # Exact match first
        if norm in index:
            return norm, index[norm]

        # Partial match — if one side contains the other
        for key, info in index.items():
            if norm in key or key in norm:
                return key, info

        # Word-overlap match (≥1 word in common)
        norm_words = set(norm.split('_'))
        best_match = None
        best_overlap = 0
        for key, info in index.items():
            key_words = set(key.split('_'))
            overlap = len(norm_words & key_words)
            if overlap > best_overlap:
                best_overlap = overlap
                best_match = (key, info)

        if best_overlap >= 1 and best_match:
            return best_match

        return None, None

    # ── Main enrichment entry point ────────────────────────────────────────

    def enrich_races(self, races: list[dict]) -> None:
        """
        Mutates each race dict to add 'form_stats' on each competitor.
        form_stats = {competitor_id, career, last_12m, track_conditions, distance, barrier, spells}
        """
        today_str = date.today().strftime('%Y%m%d')
        index = self.get_meeting_index(today_str)
        if not index:
            logger.warning('Could not fetch sportsbetform meeting index — no form enrichment')
            return

        # Build list of (race, meeting_info, race_id) to process
        tasks = []
        for race in races:
            meeting_name = race.get('track', '')
            race_num = race.get('race_number')
            _, meeting_info = self.match_meeting(meeting_name, index)
            if not meeting_info:
                continue
            race_ids = meeting_info.get('race_ids', [])
            try:
                idx = int(race_num) - 1
                if 0 <= idx < len(race_ids):
                    tasks.append((race, meeting_info['meeting_id'], race_ids[idx]))
            except (TypeError, ValueError):
                pass

        logger.info(f'Form enrichment: {len(tasks)}/{len(races)} races matched to sportsbetform')

        # Fetch race pages in parallel to get competitor IDs
        race_competitor_map: dict[int, list] = {}

        def fetch_race(task):
            race, mid, rid = task
            return id(race), self.get_race_competitor_ids(mid, rid)

        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {pool.submit(fetch_race, t): t for t in tasks}
            for fut in as_completed(futures):
                try:
                    race_id_key, competitors = fut.result()
                    race_competitor_map[race_id_key] = competitors
                except Exception as e:
                    logger.error(f'Race fetch error: {e}')

        # Match competitor IDs to Neds runner names
        # Build: {race_id_key: {runner_name_lower: competitor_id}}
        race_cid_lookup: dict[int, dict] = {}
        for task in tasks:
            race, mid, rid = task
            key = id(race)
            form_comps = race_competitor_map.get(key, [])
            lookup = {fc['name'].lower(): fc['competitor_id'] for fc in form_comps if fc['competitor_id']}
            race_cid_lookup[key] = lookup

        # Collect all unique competitor IDs to fetch
        all_cids: dict[str, str] = {}  # cid -> runner_name
        for task in tasks:
            race = task[0]
            lookup = race_cid_lookup.get(id(race), {})
            for comp in race.get('competitors', []):
                cname = comp.get('name', '')
                cid = lookup.get(cname.lower())
                if cid and cid not in all_cids:
                    all_cids[cid] = cname

        logger.info(f'Form enrichment: fetching stats for {len(all_cids)} competitors')

        # Fetch all competitor stats in parallel
        stats_map: dict[str, dict] = {}

        def fetch_stats(cid_name):
            cid, name = cid_name
            return cid, self.get_competitor_stats(cid, name)

        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {pool.submit(fetch_stats, item): item for item in all_cids.items()}
            for fut in as_completed(futures):
                try:
                    cid, stats = fut.result()
                    stats_map[cid] = stats
                except Exception as e:
                    logger.error(f'Competitor stats error: {e}')

        # Write form_stats back onto each competitor
        for task in tasks:
            race = task[0]
            lookup = race_cid_lookup.get(id(race), {})
            for comp in race.get('competitors', []):
                cname = comp.get('name', '')
                cid = lookup.get(cname.lower())
                if cid and cid in stats_map:
                    comp['form_stats'] = stats_map[cid]
                    comp['form_stats']['competitor_id'] = cid
