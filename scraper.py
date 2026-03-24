import requests
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, date
import time
import logging

from form_scraper import SportsbetFormScraper

logger = logging.getLogger(__name__)

NEDS_GQL_URL = "https://api.neds.com.au/gql/router"
HOME_SCREEN_HASH = "77c712df2987b69fb85009665192c9be3140c5ceb0f49bac061632deeccfe691"
WIN_PRODUCT_PREFIX = "940b8704"
PLACE_PRODUCT_PREFIX = "7cf3eea6"

GQL_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/146.0.0.0 Safari/537.36',
    'Accept': 'application/json',
    'Origin': 'https://www.neds.com.au',
    'Referer': 'https://www.neds.com.au/racing/horse-racing',
}

RUNNER_QUERY = """
query GetRaceCard($id: ID!) {
  raceCard: node(id: $id) {
    ... on RacingRaceCard {
      id
      finalField(baseAvailability: true) {
        runnerRows {
          id
          name
          number
          barrier
          jockeyName
          trainerName
          scratchedTimestamp
        }
      }
    }
  }
}
"""

MARKET_QUERY = """
query GetMarket($id: ID!) {
  market: node(id: $id) {
    ... on RacingMarket {
      id
      status
      prices(baseAvailability: true) {
        id
        odds { decimal }
      }
    }
  }
}
"""


NEDSFORM_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'text/html',
}


class AustralianBettingScraper:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(GQL_HEADERS)
        self.max_races = 80  # cap to avoid too many requests
        self._distance_cache = {}  # race_uuid -> distance string e.g. "340m"
        self.form_scraper = SportsbetFormScraper()

    def _get_race_distance(self, race_uuid):
        """Fetch race distance from nedsform.com.au. Returns e.g. '340m' or ''."""
        if race_uuid in self._distance_cache:
            return self._distance_cache[race_uuid]
        try:
            resp = requests.get(
                f'https://nedsform.com.au/form/{race_uuid}',
                headers=NEDSFORM_HEADERS,
                timeout=8,
            )
            if resp.status_code == 200:
                # Distance appears as escaped JSON: \"Distance\":340
                m = re.search(r'\\?"Distance\\?":\s*(\d+)', resp.text)
                if m:
                    dist = f"{m.group(1)}m"
                    self._distance_cache[race_uuid] = dist
                    return dist
        except Exception:
            pass
        self._distance_cache[race_uuid] = ''
        return ''

    def _get_today_meetings(self):
        """Fetch all today's Australian domestic meetings and races via persisted GQL query."""
        today = date.today().isoformat()
        variables = {
            "date": today,
            "horse": True,
            "greyhound": True,
            "harness": True,
            "regions": ["DOMESTIC"]
        }
        params = {
            "variables": json.dumps(variables, separators=(',', ':')),
            "operationName": "RacingHomeScreenWeb",
            "extensions": json.dumps({
                "persistedQuery": {"version": 1, "sha256Hash": HOME_SCREEN_HASH}
            }, separators=(',', ':'))
        }
        try:
            resp = self.session.get(NEDS_GQL_URL, params=params, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            return data.get("data", {})
        except Exception as e:
            logger.error(f"Error fetching home screen: {e}")
            return {}

    def _get_runners(self, race_uuid):
        """Get runner rows for a race via GQL POST."""
        variables = {"id": f"RacingRaceCard:{race_uuid}"}
        try:
            resp = self.session.post(
                NEDS_GQL_URL,
                json={"query": RUNNER_QUERY, "variables": variables},
                headers={**GQL_HEADERS, 'Content-Type': 'application/json'},
                timeout=10
            )
            resp.raise_for_status()
            data = resp.json()
            race_card = (data.get("data") or {}).get("raceCard") or {}
            final_field = race_card.get("finalField") or {}
            return final_field.get("runnerRows") or []
        except Exception as e:
            logger.error(f"Error fetching runners for {race_uuid}: {e}")
            return []

    def _get_market_odds(self, market_uuid):
        """Get WIN/PLACE odds for all entrants in a market."""
        variables = {"id": f"RacingMarket:{market_uuid}"}
        win_odds = {}   # entrant_uuid -> decimal odds
        place_odds = {}
        try:
            resp = self.session.post(
                NEDS_GQL_URL,
                json={"query": MARKET_QUERY, "variables": variables},
                headers={**GQL_HEADERS, 'Content-Type': 'application/json'},
                timeout=10
            )
            resp.raise_for_status()
            data = resp.json()
            market = (data.get("data") or {}).get("market") or {}
            for price in market.get("prices") or []:
                price_id = price.get("id", "")
                parts = price_id.split(":")
                if len(parts) < 2:
                    continue
                entrant_uuid = parts[0]
                product_prefix = parts[1][:8] if len(parts[1]) >= 8 else ""
                odds_val = (price.get("odds") or {}).get("decimal")
                if odds_val is None:
                    continue
                if product_prefix == WIN_PRODUCT_PREFIX:
                    win_odds[entrant_uuid] = float(odds_val)
                elif product_prefix == PLACE_PRODUCT_PREFIX:
                    place_odds[entrant_uuid] = float(odds_val)
        except Exception as e:
            logger.error(f"Error fetching market {market_uuid}: {e}")
        return win_odds, place_odds

    def _build_race(self, meeting_name, category, race_node):
        """Build a race dict from a race node (includes runner + odds fetching)."""
        race_id_full = race_node.get("id", "")          # e.g. "RacingRace:<uuid>"
        race_uuid = race_id_full.split(":")[-1] if ":" in race_id_full else race_id_full
        race_number = race_node.get("number", "?")
        adv_start = race_node.get("advertisedStart", "")
        market_node = race_node.get("finalFieldMarket") or {}
        market_id_full = market_node.get("id", "")
        market_uuid = market_id_full.split(":")[-1] if ":" in market_id_full else ""

        # Parse advertised start time
        try:
            dt = datetime.fromisoformat(adv_start.replace("Z", "+00:00"))
            race_time = dt.astimezone().strftime("%I:%M %p")
        except Exception:
            race_time = adv_start

        # Map category to race type
        cat = (category or "").lower()
        if cat == "greyhound":
            race_type = "Greyhound"
        elif cat == "harness":
            race_type = "Harness Racing"
        else:
            race_type = "Horse Racing"

        runners_raw = self._get_runners(race_uuid)
        win_odds, place_odds = ({}, {})
        if market_uuid:
            win_odds, place_odds = self._get_market_odds(market_uuid)

        competitors = []
        for runner in runners_raw:
            if runner.get("scratchedTimestamp"):
                continue  # skip scratched runners
            entrant_id_full = runner.get("id", "")
            entrant_uuid = entrant_id_full.split(":")[-1] if ":" in entrant_id_full else entrant_id_full
            w_odds = win_odds.get(entrant_uuid)
            p_odds = place_odds.get(entrant_uuid)
            jockey = (runner.get("jockeyName") or "").removeprefix("J: ").strip() or None
            trainer = (runner.get("trainerName") or "").removeprefix("T: ").strip() or None
            competitors.append({
                "name": runner.get("name", "Unknown"),
                "number": runner.get("number"),
                "barrier": runner.get("barrier"),
                "jockey": jockey,
                "trainer": trainer,
                "odds": w_odds,          # WIN decimal odds
                "place_odds": p_odds,    # PLACE decimal odds
            })

        # Sort by runner number
        competitors.sort(key=lambda c: c.get("number") or 99)

        return {
            "type": race_type,
            "title": f"{meeting_name} Race {race_number}",
            "track": meeting_name,
            "time": race_time,
            "distance": "",
            "race_uuid": race_uuid,
            "race_number": race_number,
            "competitors": competitors,
        }

    def scrape_all_races(self):
        """Main method: fetch all today's Australian races with full runner/odds data."""
        meetings_data = self._get_today_meetings()
        if not meetings_data:
            return []

        race_tasks = []  # list of (meeting_name, category, race_node)
        now = datetime.now().astimezone()

        for category_key in ("horse", "greyhound", "harness"):
            for meeting in (meetings_data.get(category_key) or {}).get("nodes") or []:
                if meeting.get("isAbandoned"):
                    continue
                meeting_name = meeting.get("name", "Unknown")
                category = meeting.get("category", category_key)
                for race_node in (meeting.get("races") or {}).get("nodes") or []:
                    # Only include races that haven't yet started (within next 12 hours)
                    adv_start = race_node.get("advertisedStart", "")
                    try:
                        dt = datetime.fromisoformat(adv_start.replace("Z", "+00:00"))
                        if dt < now:
                            continue  # skip past races
                    except Exception:
                        pass
                    race_tasks.append((meeting_name, category, race_node))

        # Limit to max_races to keep runtime reasonable
        race_tasks = race_tasks[:self.max_races]

        races = []
        for i, (meeting_name, category, race_node) in enumerate(race_tasks):
            logger.debug(f"Fetching race {i+1}/{len(race_tasks)}: {meeting_name}")
            try:
                race = self._build_race(meeting_name, category, race_node)
                if race["competitors"]:
                    races.append(race)
            except Exception as e:
                logger.error(f"Error building race: {e}")
            # Small delay to be polite to the API
            if i > 0 and i % 10 == 0:
                time.sleep(0.5)

        # Enrich races with distance (parallel fetch from nedsform.com.au)
        if races:
            def fetch_dist(race):
                uuid = race.get('race_uuid', '')
                return race, self._get_race_distance(uuid) if uuid else ''

            with ThreadPoolExecutor(max_workers=10) as pool:
                futures = {pool.submit(fetch_dist, r): r for r in races}
                for fut in as_completed(futures):
                    try:
                        race, dist = fut.result()
                        if dist:
                            race['distance'] = dist
                            race['title'] = f"{race['track']} Race {race['race_number']} ({dist})"
                    except Exception as e:
                        logger.error(f"Distance fetch error: {e}")

        # Enrich runners with Sportsbet form stats (career, conditions, distance, barrier, spells)
        try:
            self.form_scraper.enrich_races(races)
        except Exception as e:
            logger.error(f"Form enrichment error: {e}")

        return races

    # --- Backward-compatible shim methods for betting_predictor.py ---

    def scrape_sportsbet_races(self):
        """Returns all today's races (fetches from Neds on first call, cached after)."""
        if not hasattr(self, '_cached_races'):
            self._cached_races = self.scrape_all_races()
        return self._cached_races

    def scrape_tab_races_direct(self):
        """Shim — data already fetched in scrape_sportsbet_races."""
        return []

    def scrape_betfair_races(self):
        """Shim — data already fetched in scrape_sportsbet_races."""
        return []

    def close(self):
        self.session.close()
