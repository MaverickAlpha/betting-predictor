# Horse & Greyhound Betting Predictor

A sophisticated desktop application for analyzing Australian horse racing and greyhound racing data to predict top performers.

## Features

✅ **Multi-Site Web Scraping**
- Scrapes data from Sportsbet, TAB, and Betfair
- Collects race information, competitor odds, and historical data
- Updates in real-time

✅ **Historical Performance Tracking**
- Builds profiles for each horse/greyhound and jockey/trainer
- Tracks win rates and place rates by distance
- Analyzes 500m+ short/long distance performance

✅ **Predictive Algorithm**
- Blends recent form, market odds, distance, track condition, barrier and career win rates (weights in "How Predictions Work")
- Discounts small samples and scores missing form as an average runner rather than rewarding or punishing it
- Ranks top 3 candidates for each race, plus the likeliest quinella, exacta and trifecta

✅ **Desktop GUI**
- PyQt5 interface optimized for Kali Linux
- Multi-tab interface: Races, Statistics, Analysis
- Real-time status updates and logging
- Database management tools

## Installation

### 1. Install Dependencies

```bash
cd betting-predictor
pip install -r requirements.txt
```

This installs:
- PyQt5 (GUI framework)
- BeautifulSoup4 (HTML parsing)
- Selenium (JavaScript-heavy site automation)
- Pandas (data analysis)
- Requests (HTTP library)

### 2. Run the Application

```bash
python3 betting_predictor.py
```

## Usage

### Starting the App
```bash
python3 betting_predictor.py
```

### Main Workflow

1. **Click "Scrape All Betting Sites"**
   - Connects to Sportsbet, TAB, and Betfair
   - Extracts race information and competitor odds
   - Stores data in local SQLite database
   - Status updates shown in real-time

2. **View Current Races Tab**
   - Shows upcoming/today's races
   - Displays top 3 predictions for each race
   - Predictions based on historical performance

3. **View Statistics Tab**
   - Lists top 20 historical performers
   - Shows win % and place % for each competitor
   - Sorted by performance rating

4. **View Analysis Tab**
   - Detailed breakdown of top 5 performers
   - Confidence ratings based on statistical significance
   - Historical trends and patterns

### Advanced Features

**Refresh Stats** - Updates all competitor statistics from database

**Clear Database** - Wipes all historical data (use when resetting analysis)

## How Predictions Work

When form stats are available, each runner gets a **Combined Score** (`analyzer.py`):

| Input | Weight |
|---|---|
| Recent form (win % over the last 10 starts) | 0.30 |
| Market (implied probability, 1 ÷ odds) | 0.25 |
| Win % at today's distance | 0.15 |
| Win % in today's track condition | 0.10 |
| Win % from today's barrier/box | 0.10 |
| Career win % | 0.05 |
| Win % after similar spells | 0.05 |

Scores are normalised to add up to 100% across the field, which gives each runner's **win probability**.

- **Small samples are discounted.** Every win rate is pulled towards the field average (100% ÷ runners) by `SHRINK_STARTS` (20) pseudo-starts, so a 1-for-1 debut is not read as a 100% runner.
- **Missing form** - a runner with no form in a field that otherwise has it is scored with the field-average form plus its own odds. Unknown track condition, barrier or distance fall back to the runner's own career rate.
- **Distance** uses the row that covers today's race distance, not the distance the runner has raced most. The live scraper does not report the race distance, so scraped races use the runner's career rate for this part; it only applies where a distance is known (for example the sample data).
- **Momentum** - score x1.10 if the last-10 win % beats the 12-month rate by 5+ points, x0.92 if it trails by 5+.
- **Box 1 bonus** - +5 points, greyhounds only.
- **Repeated rows** - a runner saved more than once (same name and barrier, e.g. after scraping a race again) counts once, using its latest row and odds. Runners named "Unknown" with no barrier can't be told apart, so they are kept separate.
- With no form data anywhere in the race, the score is just the market's implied probability.

Top 3 highest-scoring competitors are recommended for each race.

### Same-race multi-bets

`multibets.py` turns the win probabilities into quinella, exacta and trifecta probabilities with the Harville model: the winner is drawn in proportion to win probability, then 2nd and 3rd from the runners left. A runner that places more often than it wins gets a bigger share of the 2nd/3rd places (`place_strength` is half win probability, half shrunk place rate; `PLACE_WEIGHT` sets the split).

Each combination shows its probability and a **fair price** (1 ÷ probability) to compare with the dividend on offer. The Analysis tab and the mobile page list the three likeliest of each, and the Analysis tab adds an equal-return "cover the top 3 to win" split with its break-even chance. A combination, or the cover bet, is only shown when at least one runner is left out of it.

These are model estimates and have **not** been checked against real results (the repo has none). In a synthetic simulation - 25,000 races of 6-8 runners, bookmaker odds = true chance plus noise and margin, form stats sampled from the true chances - the current scoring picked the exact quinella 16.3% of the time, against 13.5% for the previous scoring and 16.8% for the market's own implied probabilities (exacta 8.5% / 7.2% / 9.1%, trifecta 2.7% / 2.2% / 3.1%). Treat the numbers as a guide, not an edge.

## Database Structure

The app uses SQLite with the following tables:

- **races** - Race metadata (track, type, distance, date)
- **competitors** - Race entries (odds, finishing position, result)
- **competitor_stats** - Aggregated win/place percentages
- **jockey_trainer_stats** - Coach performance tracking (future)

Database file: `betting_data.db` (auto-created on first run)

## Data Sources

- **Sportsbet** (https://www.sportsbet.com.au/betting/racing)
- **TAB** (https://www.tab.com.au/racing)
- **Betfair** (https://www.betfair.com.au/betting/racing)

Scraping is non-intrusive and follows standard web practices. No login required.

## Troubleshooting

### "Module not found" errors
```bash
pip install PyQt5 beautifulsoup4 selenium requests webdriver-manager pandas
```

### Scraping returns 0 races
- Australian betting sites may have changed HTML structure
- Check internet connection
- Try "Refresh Stats" to use existing database data

### Slow performance
- First scrape takes 2-5 minutes (downloads large pages)
- Subsequent runs use cached database data
- Use "Clear Database" if database becomes slow

### GUI doesn't appear
- Ensure X11/display is available: `echo $DISPLAY`
- Try: `python3 betting_predictor.py`

## Advanced Configuration

Edit `betting_predictor.py` to customize:

- **Prediction weights**: the scoring weights are in `calculate_predictions` in `analyzer.py`; `SHRINK_STARTS`, `PLACE_WEIGHT` and `BOX1_GREYHOUND_BONUS` are constants at the top of that file
- **Number of races** (line 147): Change `races[:20]` to scrape more/fewer races
- **Top performers count** (line 154): Change limit in `get_top_performers(20)`

## Legal Notice

This tool is for educational and analytical purposes. Always gamble responsibly and within local laws.

## Performance Tips

1. Let first scrape complete fully (2-5 minutes)
2. Subsequent scrapes use incremental updates
3. Database grows ~0.5-1 MB per 100 races tracked
4. Predictions improve with more historical data

---

## Mobile web view

A phone-friendly, installable page lives in `docs/` and reads `docs/predictions.json`.

```bash
python3 load_sample_data.py   # or populate betting_data.db via the desktop app
python3 export_json.py        # writes docs/predictions.json (top 3 per race + likeliest quinella/exacta/trifecta)
```

Enable GitHub Pages (Settings -> Pages -> Deploy from branch -> `main` / `/docs`), open the URL in
Safari, then Share -> Add to Home Screen. Re-run `export_json.py` and commit to refresh the data.

The page is built from the saved database, which keeps odds and barriers but not form stats, so its
picks and combinations come from the odds alone. The desktop Analysis tab also uses form when the live scrape has it.

## Tests

```bash
python3 -m unittest discover -s tests
```

---

**Version:** 1.0  
**Last Updated:** 2026-03-23  
**Platform:** Linux (tested on Kali Linux)
