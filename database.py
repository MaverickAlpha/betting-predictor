import sqlite3
import json
from datetime import datetime

class BettingDatabase:
    def __init__(self, db_path='betting_data.db'):
        self.db_path = db_path
        self.init_database()
    
    def init_database(self):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        
        c.execute('''CREATE TABLE IF NOT EXISTS races
                     (id INTEGER PRIMARY KEY AUTOINCREMENT,
                      race_id TEXT UNIQUE,
                      track TEXT,
                      race_type TEXT,
                      distance INTEGER,
                      date TEXT,
                      race_time TEXT,
                      race_number INTEGER,
                      fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
        
        c.execute('''CREATE TABLE IF NOT EXISTS competitors
                     (id INTEGER PRIMARY KEY AUTOINCREMENT,
                      race_id TEXT,
                      competitor_name TEXT,
                      competitor_type TEXT,
                      barrier INTEGER,
                      odds REAL,
                      finishing_position INTEGER,
                      win BOOLEAN,
                      place BOOLEAN,
                      jockey_name TEXT,
                      trainer_name TEXT,
                      is_scratched BOOLEAN DEFAULT 0,
                      FOREIGN KEY(race_id) REFERENCES races(race_id))''')
        
        c.execute('''CREATE TABLE IF NOT EXISTS competitor_stats
                     (id INTEGER PRIMARY KEY AUTOINCREMENT,
                      competitor_name TEXT UNIQUE,
                      competitor_type TEXT,
                      total_races INTEGER DEFAULT 0,
                      wins INTEGER DEFAULT 0,
                      places INTEGER DEFAULT 0,
                      win_percentage REAL DEFAULT 0,
                      place_percentage REAL DEFAULT 0,
                      short_distance_wins INTEGER DEFAULT 0,
                      short_distance_races INTEGER DEFAULT 0,
                      long_distance_wins INTEGER DEFAULT 0,
                      long_distance_races INTEGER DEFAULT 0,
                      last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
        
        c.execute('''CREATE TABLE IF NOT EXISTS jockey_trainer_stats
                     (id INTEGER PRIMARY KEY AUTOINCREMENT,
                      person_name TEXT,
                      person_type TEXT,
                      competitor_name TEXT,
                      wins INTEGER DEFAULT 0,
                      places INTEGER DEFAULT 0,
                      total_races INTEGER DEFAULT 0,
                      win_percentage REAL DEFAULT 0,
                      place_percentage REAL DEFAULT 0,
                      UNIQUE(person_name, person_type, competitor_name))''')
        
        conn.commit()
        conn.close()
    
    def add_race(self, race_id, track, race_type, distance, date, race_number, race_time=None):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        try:
            c.execute('''INSERT INTO races (race_id, track, race_type, distance, date, race_time, race_number)
                         VALUES (?, ?, ?, ?, ?, ?, ?)''',
                     (race_id, track, race_type, distance, date, race_time, race_number))
            conn.commit()
        except sqlite3.IntegrityError:
            pass
        finally:
            conn.close()
    
    def add_competitor(self, race_id, name, comp_type, barrier, odds, position, win, place, jockey, trainer):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        # A runner already saved for this race (the race was scraped again) is refreshed in place
        # instead of getting a second row. Missing details never erase known ones, and any
        # recorded result (position, win, place) is left alone. Rows called "Unknown" with no
        # barrier (the scraper's placeholders) can't be told apart, so each one is added.
        updated = 0
        if not (name == 'Unknown' and barrier is None):
            c.execute('''UPDATE competitors
                         SET barrier = COALESCE(?, barrier),
                             odds = COALESCE(?, odds),
                             jockey_name = COALESCE(NULLIF(?, 'Unknown'), jockey_name),
                             trainer_name = COALESCE(NULLIF(?, 'Unknown'), trainer_name)
                         WHERE race_id = ? AND competitor_name = ?''',
                     (barrier, odds, jockey, trainer, race_id, name))
            updated = c.rowcount
        if updated == 0:
            c.execute('''INSERT INTO competitors 
                         (race_id, competitor_name, competitor_type, barrier, odds, finishing_position, win, place, jockey_name, trainer_name)
                         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                     (race_id, name, comp_type, barrier, odds, position, win, place, jockey, trainer))
        conn.commit()
        conn.close()
    
    def update_competitor_stats(self, name, comp_type):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        
        c.execute('''SELECT COUNT(*) as total_races, 
                     SUM(CASE WHEN win THEN 1 ELSE 0 END) as wins,
                     SUM(CASE WHEN place THEN 1 ELSE 0 END) as places
                     FROM competitors WHERE competitor_name = ?''', (name,))
        
        row = c.fetchone()
        total = row[0] if row[0] else 0
        wins = row[1] if row[1] else 0
        places = row[2] if row[2] else 0
        
        win_pct = (wins / total * 100) if total > 0 else 0
        place_pct = (places / total * 100) if total > 0 else 0
        
        c.execute('''INSERT OR REPLACE INTO competitor_stats 
                     (competitor_name, competitor_type, total_races, wins, places, win_percentage, place_percentage)
                     VALUES (?, ?, ?, ?, ?, ?, ?)''',
                 (name, comp_type, total, wins, places, win_pct, place_pct))
        
        conn.commit()
        conn.close()
    
    def get_competitor_stats(self, name):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute('SELECT * FROM competitor_stats WHERE competitor_name = ?', (name,))
        result = c.fetchone()
        conn.close()
        return result
    
    def get_all_stats(self):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute('SELECT * FROM competitor_stats ORDER BY win_percentage DESC')
        results = c.fetchall()
        conn.close()
        return results
    
    def mark_scratched(self, competitor_name, race_id):
        """Mark a competitor as scratched"""
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute('UPDATE competitors SET is_scratched = 1 WHERE competitor_name = ? AND race_id = ?',
                 (competitor_name, race_id))
        conn.commit()
        conn.close()
    
    def unmark_scratched(self, competitor_name, race_id):
        """Unmark a competitor as scratched"""
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute('UPDATE competitors SET is_scratched = 0 WHERE competitor_name = ? AND race_id = ?',
                 (competitor_name, race_id))
        conn.commit()
        conn.close()
    
    def get_scratched_competitors(self):
        """Get all scratched competitors"""
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute('SELECT competitor_name, race_id FROM competitors WHERE is_scratched = 1')
        results = c.fetchall()
        conn.close()
        return results
