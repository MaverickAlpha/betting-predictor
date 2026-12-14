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
- Combines historical win%, place%, and implied odds probability
- Weighted scoring system (40% historical win, 30% place, 30% implied odds)
- Ranks top 3 candidates for each race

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

The app calculates a **Combined Score** for each competitor:

```
Combined Score = (Win% × 0.40) + (Place% × 0.30) + (Implied Odds Probability × 0.30)
```

**Components:**
- **Win %**: Historical percentage of races won
- **Place %**: Historical percentage of races placed (top 3)
- **Implied Odds Probability**: 1/odds × 100 (market prediction)

Top 3 highest-scoring competitors are recommended for each race.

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

- **Prediction weights** (line 187-193): Adjust win%, place%, odds percentages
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
python3 export_json.py        # writes docs/predictions.json (top 3 per race)
```

Enable GitHub Pages (Settings -> Pages -> Deploy from branch -> `main` / `/docs`), open the URL in
Safari, then Share -> Add to Home Screen. Re-run `export_json.py` and commit to refresh the data.

---

**Version:** 1.0  
**Last Updated:** 2026-03-23  
**Platform:** Linux (tested on Kali Linux)
