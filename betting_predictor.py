import sys
import re
import itertools
from datetime import datetime, timedelta
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                             QPushButton, QLabel, QTableWidget, QTableWidgetItem,
                             QTabWidget, QTextEdit, QMessageBox, QHeaderView, QLineEdit,
                             QDialog, QDialogButtonBox, QSplitter, QScrollArea, QFrame)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt5.QtGui import QColor, QPalette

from scraper import AustralianBettingScraper
from database import BettingDatabase
from analyzer import RacingAnalyzer, distinct_runners
import multibets


class ScraperThread(QThread):
    progress = pyqtSignal(str)
    finished = pyqtSignal(list)
    error = pyqtSignal(str)

    def run(self):
        try:
            self.progress.emit("Connecting to Neds Racing API...")
            scraper = AustralianBettingScraper()
            self.progress.emit("Fetching today's races...")
            races = scraper.scrape_sportsbet_races()
            self.progress.emit(f"Found {len(races)} races")
            scraper.close()
            self.finished.emit(races)
        except Exception as e:
            self.error.emit(str(e))


class RunnerStatsDialog(QDialog):
    """Popup showing recent starts and career stats for a runner."""
    def __init__(self, runner_name, form_data, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"📊 {runner_name} — Form Stats")
        self.setMinimumSize(600, 520)
        layout = QVBoxLayout(self)

        # Header
        hdr = QLabel(f"<b style='font-size:15px'>{runner_name}</b>")
        layout.addWidget(hdr)

        fd = form_data or {}

        # Summary bar
        parts = []
        if fd.get('trainer'):
            parts.append(f"T: {fd['trainer']}")
        if fd.get('bio'):
            parts.append(fd['bio'])
        if fd.get('weight'):
            parts.append(f"Weight: {fd['weight']}")
        if fd.get('sb_rating'):
            parts.append(f"SB Rating: {fd['sb_rating']}")
        if parts:
            info = QLabel("  |  ".join(parts))
            info.setStyleSheet("color:#aaa;font-size:11px")
            layout.addWidget(info)

        # Career stats row
        career_parts = []
        if fd.get('career'):
            career_parts.append(f"Career: {fd['career']}")
        if fd.get('win_pct'):
            career_parts.append(f"Win: {fd['win_pct']}")
        if fd.get('place_pct'):
            career_parts.append(f"Place: {fd['place_pct']}")
        if fd.get('days_since'):
            career_parts.append(f"Last race: {fd['days_since']}")
        if career_parts:
            cstats = QLabel("   ".join(career_parts))
            cstats.setStyleSheet("color:#FFD700;font-size:12px;font-weight:bold")
            layout.addWidget(cstats)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("color:#444")
        layout.addWidget(sep)

        # Recent starts table
        starts = fd.get('recent_starts', [])
        if starts:
            tbl = QTableWidget(len(starts), 10)
            tbl.setHorizontalHeaderLabels(
                ['Date', 'Track', 'Dist', 'Pos', 'Box', 'SP', 'Margin', 'Split', 'Grade', '1st/2nd']
            )
            tbl.verticalHeader().setVisible(False)
            tbl.setAlternatingRowColors(True)
            tbl.setEditTriggers(QTableWidget.NoEditTriggers)
            hdr2 = tbl.horizontalHeader()
            hdr2.setSectionResizeMode(QHeaderView.ResizeToContents)
            hdr2.setSectionResizeMode(8, QHeaderView.Stretch)  # Grade stretches

            pos_colors = {1: '#FFD700', 2: '#C0C0C0', 3: '#CD7F32'}
            for r, s in enumerate(starts):
                pos = s.get('position', '')
                tbl.setItem(r, 0, QTableWidgetItem(s.get('date', '')))
                tbl.setItem(r, 1, QTableWidgetItem(s.get('track', '')))
                tbl.setItem(r, 2, QTableWidgetItem(str(s.get('distance', ''))))
                pos_item = QTableWidgetItem(pos)
                try:
                    pnum = int(pos.replace('th','').replace('st','').replace('nd','').replace('rd',''))
                    if pnum in pos_colors:
                        pos_item.setForeground(QColor(pos_colors[pnum]))
                    elif pnum >= 6:
                        pos_item.setForeground(QColor('#ff6b6b'))
                except Exception:
                    pass
                tbl.setItem(r, 3, pos_item)
                tbl.setItem(r, 4, QTableWidgetItem(str(s.get('box', ''))))
                sp = s.get('sp', '')
                tbl.setItem(r, 5, QTableWidgetItem(sp))
                tbl.setItem(r, 6, QTableWidgetItem(s.get('margin', '')))
                split = s.get('split', '')
                win_t = s.get('win_time', '')
                split_str = f"{split}" + (f" / {win_t}" if win_t else '')
                tbl.setItem(r, 7, QTableWidgetItem(split_str))
                tbl.setItem(r, 8, QTableWidgetItem(s.get('grade', '')))
                tbl.setItem(r, 9, QTableWidgetItem(s.get('first_second', '')))
            layout.addWidget(tbl)
        else:
            no_data = QLabel("No recent starts available.\nPaste form data using '📋 Import Form Data' in the Analysis tab.")
            no_data.setStyleSheet("color:#aaa;font-size:12px;padding:20px")
            no_data.setAlignment(Qt.AlignCenter)
            layout.addWidget(no_data)

        btn = QPushButton("Close")
        btn.clicked.connect(self.accept)
        layout.addWidget(btn)


class BettingPredictorApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.db = BettingDatabase('betting_data.db')
        self.analyzer = RacingAnalyzer(self.db)
        self.current_races = []
        self.scraper_thread = None
        self._race_row_map = {}
        self._current_race = None
        self.form_data = {}  # runner_name (lower) -> parsed form dict
        self.initUI()

    def initUI(self):
        self.setWindowTitle('Horse & Greyhound Betting Predictor')
        self.setGeometry(100, 100, 1400, 900)

        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        main_layout = QVBoxLayout(main_widget)

        # Control bar
        ctrl = QHBoxLayout()
        self.scrape_btn = QPushButton('🔄 Scrape Betting Sites')
        self.scrape_btn.setMinimumHeight(40)
        self.scrape_btn.setStyleSheet('QPushButton{background:#2196F3;color:white;font-weight:bold;border-radius:5px;padding:8px 16px}QPushButton:hover{background:#1976D2}QPushButton:disabled{background:#666}')
        self.scrape_btn.clicked.connect(self.start_scraping)

        self.refresh_btn = QPushButton('📊 Refresh Stats')
        self.refresh_btn.setMinimumHeight(40)
        self.refresh_btn.setStyleSheet('QPushButton{background:#4CAF50;color:white;font-weight:bold;border-radius:5px;padding:8px 16px}QPushButton:hover{background:#388E3C}')
        self.refresh_btn.clicked.connect(self.refresh_stats)

        self.clear_btn = QPushButton('🗑️ Clear Database')
        self.clear_btn.setMinimumHeight(40)
        self.clear_btn.setStyleSheet('QPushButton{background:#f44336;color:white;font-weight:bold;border-radius:5px;padding:8px 16px}QPushButton:hover{background:#d32f2f}')
        self.clear_btn.clicked.connect(self.clear_database)

        self.status_label = QLabel('Ready')
        self.status_label.setStyleSheet('color:#aaa;font-style:italic')

        ctrl.addWidget(self.scrape_btn)
        ctrl.addWidget(self.refresh_btn)
        ctrl.addWidget(self.clear_btn)
        ctrl.addStretch()
        ctrl.addWidget(self.status_label)
        main_layout.addLayout(ctrl)

        # Tabs
        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs)

        # Tab 1 — Current Races
        t1 = QWidget()
        t1l = QVBoxLayout(t1)
        self.races_table = QTableWidget()
        self.races_table.setColumnCount(7)
        self.races_table.setHorizontalHeaderLabels(['Race','Type','🥇 Top Pick','🥈 2nd Pick','🥉 3rd Pick','Time','⏱️'])
        rh = self.races_table.horizontalHeader()
        rh.setSectionResizeMode(QHeaderView.Stretch)
        rh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        rh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        rh.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.races_table.setAlternatingRowColors(True)
        self.races_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.races_table.clicked.connect(self.on_race_clicked)
        t1l.addWidget(QLabel("Today's Upcoming Races — Top 3 Predictions:"))
        t1l.addWidget(self.races_table)
        self.tabs.addTab(t1, '🏇 Current Races')

        # Tab 2 — Statistics
        t2 = QWidget()
        t2l = QVBoxLayout(t2)
        self.stats_label = QLabel("Today's Runners — sorted by WIN odds (market favorites first):")
        self.stats_label.setStyleSheet('color:#aaa;padding:4px')
        t2l.addWidget(self.stats_label)
        self.stats_table = QTableWidget()
        self.stats_table.setColumnCount(7)
        self.stats_table.setHorizontalHeaderLabels(['Race','Runner','Jockey','Trainer','WIN Odds','PLACE Odds','Pred. Rank'])
        sh = self.stats_table.horizontalHeader()
        sh.setSectionResizeMode(QHeaderView.Stretch)
        sh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        sh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        sh.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.stats_table.setAlternatingRowColors(True)
        self.stats_table.setSortingEnabled(True)
        t2l.addWidget(self.stats_table)
        self.tabs.addTab(t2, '📊 Statistics')

        # Tab 3 — Analysis
        t3 = QWidget()
        t3l = QVBoxLayout(t3)

        analysis_toolbar = QHBoxLayout()
        analysis_toolbar.addWidget(QLabel('Race Analysis:'))
        analysis_toolbar.addStretch()
        self.form_status_label = QLabel('No form data loaded')
        self.form_status_label.setStyleSheet('color:#888;font-size:12px')
        analysis_toolbar.addWidget(self.form_status_label)
        import_btn = QPushButton('📋 Import Form Data')
        import_btn.setToolTip('Paste form data from Sportsbet/TAB for selected race runners')
        import_btn.clicked.connect(self.open_form_paste_dialog)
        analysis_toolbar.addWidget(import_btn)
        clear_btn = QPushButton('🗑️ Clear Form')
        clear_btn.clicked.connect(self.clear_form_data)
        clear_btn.setToolTip('Clear all pasted form data')
        analysis_toolbar.addWidget(clear_btn)
        t3l.addLayout(analysis_toolbar)

        self.analysis_text = QTextEdit()
        self.analysis_text.setReadOnly(True)
        self.analysis_text.setStyleSheet('font-family:monospace;font-size:13px')
        self.analysis_text.setPlaceholderText('Click a race to see full analysis...')
        t3l.addWidget(self.analysis_text)
        self.tabs.addTab(t3, '🔍 Analysis')

        # Tab 4 — God Mode
        t4 = QWidget()
        t4l = QVBoxLayout(t4)
        self.god_label = QLabel('Select a race to see all runners with live odds')
        self.god_label.setStyleSheet('font-weight:bold;font-size:14px')
        self.god_table = QTableWidget()
        self.god_table.setColumnCount(8)
        self.god_table.setHorizontalHeaderLabels(['#','Runner','Barrier','Jockey','Trainer','WIN $','PLACE $','Score %'])
        gh = self.god_table.horizontalHeader()
        gh.setSectionResizeMode(QHeaderView.Stretch)
        gh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        gh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        gh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        gh.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        gh.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        self.god_table.setAlternatingRowColors(True)
        self.god_table.setSortingEnabled(True)
        self.god_table.cellDoubleClicked.connect(self._on_god_runner_clicked)
        hint = QLabel("💡 Double-click a runner name to view form stats")
        hint.setStyleSheet("color:#888;font-size:11px;padding:2px 4px")
        t4l.addWidget(self.god_label)
        t4l.addWidget(hint)
        t4l.addWidget(self.god_table)
        self.tabs.addTab(t4, '👁️ God Mode')

        # Tab 5 — Variations
        t5 = QWidget()
        t5l = QVBoxLayout(t5)

        var_input_row = QHBoxLayout()
        var_input_row.addWidget(QLabel('Runner numbers (e.g. 5217 = runners 5,2,1,7):'))
        self.var_input = QLineEdit()
        self.var_input.setPlaceholderText('e.g. 5217')
        self.var_input.setMaximumWidth(160)
        self.var_input.setStyleSheet('font-size:15px;padding:4px')
        self.var_input.returnPressed.connect(self.calculate_variations)
        var_input_row.addWidget(self.var_input)
        var_btn = QPushButton('Generate')
        var_btn.clicked.connect(self.calculate_variations)
        var_input_row.addWidget(var_btn)
        var_input_row.addStretch()
        t5l.addLayout(var_input_row)

        self.var_count_label = QLabel('')
        self.var_count_label.setStyleSheet('font-size:13px;color:#aaa;padding:4px 0')
        t5l.addWidget(self.var_count_label)

        self.var_table = QTableWidget()
        self.var_table.setAlternatingRowColors(True)
        vh = self.var_table.horizontalHeader()
        vh.setSectionResizeMode(QHeaderView.Stretch)
        t5l.addWidget(self.var_table)
        self.tabs.addTab(t5, '🔀 Variations')

        # Tab 6 — Higher Odds (small fields ≤6 runners)
        t6 = QWidget()
        t6l = QVBoxLayout(t6)
        self.small_field_label = QLabel('Races with 6 or fewer runners — better odds, less competition:')
        self.small_field_label.setStyleSheet('color:#FFD700;font-weight:bold;padding:4px')
        t6l.addWidget(self.small_field_label)
        self.small_field_table = QTableWidget()
        self.small_field_table.setColumnCount(9)
        self.small_field_table.setHorizontalHeaderLabels([
            'Race', 'Type', 'Track', 'Runners', '🥇 Top Pick', '🥈 2nd Pick', '🥉 3rd Pick', 'Time', '⏱️'
        ])
        sfh = self.small_field_table.horizontalHeader()
        sfh.setSectionResizeMode(QHeaderView.Stretch)
        sfh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        sfh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        sfh.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        sfh.setSectionResizeMode(8, QHeaderView.ResizeToContents)
        self.small_field_table.setAlternatingRowColors(True)
        self.small_field_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.small_field_table.setStyleSheet('QTableWidget { gridline-color: #3a3a3a; }')
        self.small_field_table.clicked.connect(self.on_small_field_race_clicked)
        t6l.addWidget(self.small_field_table)
        self.tabs.addTab(t6, '🎯 Higher Odds')

        # Tab 7 — Log
        t7 = QWidget()
        t7l = QVBoxLayout(t7)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setStyleSheet('font-family:monospace;font-size:12px;background:#1e1e1e;color:#d4d4d4')
        t7l.addWidget(QLabel('Activity Log:'))
        t7l.addWidget(self.log_text)
        self.tabs.addTab(t7, '📋 Log')

        # Timers
        QTimer(self, timeout=self.update_all_countdowns, interval=60000).start()
        QTimer(self, timeout=self.check_for_scratches, interval=900000).start()

        self.log("✅ Betting Predictor started. Click 'Scrape Betting Sites' to load today's races.")
        self.refresh_stats()

    def log(self, msg):
        ts = datetime.now().strftime('%H:%M:%S')
        self.log_text.append(f'[{ts}] {msg}')
        self.status_label.setText(msg[:90])
        QApplication.processEvents()

    def start_scraping(self):
        self.scrape_btn.setEnabled(False)
        self.log("Starting data collection from Neds Racing API...")
        self.scraper_thread = ScraperThread()
        self.scraper_thread.progress.connect(self.log)
        self.scraper_thread.finished.connect(self.on_scraping_finished)
        self.scraper_thread.error.connect(self.on_scraping_error)
        self.scraper_thread.start()

    def on_scraping_finished(self, races):
        self.current_races = races
        if not races:
            self.log("⚠️ No upcoming races found — loading from database...")
            self._load_races_from_db()
        else:
            self.log(f"✅ Scraping complete! Found {len(races)} live races.")
            self._save_races_to_db(races)
        self.show_predictions()
        self.show_small_field_races()
        self.refresh_stats()
        self.scrape_btn.setEnabled(True)

    def on_scraping_error(self, error):
        self.log(f"❌ Scraping error: {error}")
        self.scrape_btn.setEnabled(True)
        QMessageBox.warning(self, "Scraping Error", f"Error:\n{error}")

    def _load_races_from_db(self):
        import sqlite3, os
        try:
            conn = sqlite3.connect(os.path.join(os.path.dirname(__file__), 'betting_data.db'))
            c = conn.cursor()
            c.execute('SELECT race_id, race_type, distance, date, race_time FROM races')
            self.current_races = []
            for race_id, rtype, dist, date, rtime in c.fetchall():
                c.execute('SELECT competitor_name, barrier, odds FROM competitors WHERE race_id=? ORDER BY id', (race_id,))
                # A race saved more than once leaves repeat rows; count each runner once, at its latest odds.
                comps = distinct_runners([{'name': n, 'barrier': b, 'odds': o or 10.0} for n, b, o in c.fetchall()])
                self.current_races.append({'title': race_id, 'type': rtype or 'Horse Racing',
                                           'distance': dist or 0, 'time': rtime or '', 'track': race_id,
                                           'competitors': comps})
            conn.close()
            self.log(f"Loaded {len(self.current_races)} races from database")
        except Exception as e:
            self.log(f"DB load error: {e}")

    def _save_races_to_db(self, races):
        errors = 0
        for race in races:
            try:
                rid = race.get('title', 'Unknown')
                rtype = race.get('type', 'Unknown')
                self.db.add_race(rid, race.get('track', 'Australia'), rtype,
                                 race.get('distance', 0) or 0,
                                 datetime.now().strftime('%Y-%m-%d'), 0,
                                 race.get('time', ''))
                for i, c in enumerate(race.get('competitors', [])[:15]):
                    self.db.add_competitor(rid, c.get('name', f'Runner{i+1}'), rtype,
                                           c.get('barrier', i+1), c.get('odds', 10.0),
                                           None, False, False,
                                           c.get('jockey') or 'Unknown',
                                           c.get('trainer') or 'Unknown')
                    self.db.update_competitor_stats(c.get('name', ''), rtype)
            except Exception:
                errors += 1
        if errors:
            self.log(f"⚠️ {errors} races not saved to DB (disk space). Predictions still shown.")

    def show_predictions(self):
        self.races_table.setRowCount(0)
        self._race_row_map = {}  # table_row -> race object (None for divider rows)
        today = datetime.now().strftime('%Y-%m-%d')
        # Group races by type
        groups = {}
        order = []
        for race in self.current_races[:80]:
            rtype = race.get('type', 'Other')
            if rtype not in groups:
                groups[rtype] = []
                order.append(rtype)
            groups[rtype].append(race)
        type_icons = {'Horse Racing': '🐴 Horse Racing', 'Greyhound': '🐕 Greyhound Racing',
                      'Harness Racing': '🏇 Harness Racing'}
        for rtype in order:
            # ── Type divider header ──
            div_row = self.races_table.rowCount()
            self.races_table.insertRow(div_row)
            self.races_table.setRowHeight(div_row, 24)
            self._race_row_map[div_row] = None
            label = type_icons.get(rtype, rtype) + f"  ({len(groups[rtype])} races)"
            hitem = QTableWidgetItem(f"  {label}")
            hitem.setFlags(Qt.ItemIsEnabled)
            hitem.setBackground(QColor(40, 80, 40) if 'Greyhound' in rtype else
                                QColor(60, 45, 20) if 'Harness' in rtype else
                                QColor(30, 50, 80))
            hitem.setForeground(QColor(180, 255, 180) if 'Greyhound' in rtype else
                                QColor(255, 220, 150) if 'Harness' in rtype else
                                QColor(180, 210, 255))
            font = hitem.font(); font.setBold(True); hitem.setFont(font)
            self.races_table.setItem(div_row, 0, hitem)
            self.races_table.setSpan(div_row, 0, 1, 7)
            # ── Races in this group ──
            for race in groups[rtype]:
                comps = race.get('competitors', [])
                if not comps:
                    continue
                preds = self._race_predictions(race)
                row = self.races_table.rowCount()
                self.races_table.insertRow(row)
                self._race_row_map[row] = race
                self.races_table.setItem(row, 0, QTableWidgetItem(race.get('title', '')[:45]))
                self.races_table.setItem(row, 1, QTableWidgetItem(race.get('type', '')))
                colors = ['#FFD700', '#C0C0C0', '#CD7F32']
                for pi, pred in enumerate(preds[:3]):
                    odds_s = f" (${pred['odds']:.2f})" if pred.get('odds') else ''
                    item = QTableWidgetItem(f"{pred['name']}{odds_s}")
                    item.setForeground(QColor(colors[pi]))
                    self.races_table.setItem(row, 2 + pi, item)
                race_time = race.get('time', '')
                self.races_table.setItem(row, 5, QTableWidgetItem(f"{today} {race_time}"))
                self.races_table.setItem(row, 6, QTableWidgetItem(self.calculate_countdown(today, race_time)))
        if self.current_races:
            self._show_god_mode_race(self.current_races[0])
        self.log(f"Displayed {min(80, len(self.current_races))} races")

    def show_small_field_races(self):
        """Populate the Higher Odds tab with races having 6 or fewer runners."""
        self.small_field_table.setRowCount(0)
        self._small_field_row_map = {}
        today = datetime.now().strftime('%Y-%m-%d')

        small_field_races = [
            r for r in self.current_races
            if len(r.get('competitors', [])) <= 6 and len(r.get('competitors', [])) > 0
        ]

        # Sort by runner count ascending (fewest runners first = best odds)
        small_field_races.sort(key=lambda r: len(r.get('competitors', [])))

        type_icons = {
            'Horse Racing':   '🐴',
            'Greyhound':      '🐕',
            'Harness Racing': '🏇',
        }
        pred_colors = ['#FFD700', '#C0C0C0', '#CD7F32']

        for race in small_field_races:
            comps = race.get('competitors', [])
            preds = self._race_predictions(race)
            row = self.small_field_table.rowCount()
            self.small_field_table.insertRow(row)
            self._small_field_row_map[row] = race
            self.small_field_table.setRowHeight(row, 28)

            rtype = race.get('type', '')
            icon  = type_icons.get(rtype, '🏁')
            n_runners = len(comps)

            self.small_field_table.setItem(row, 0, QTableWidgetItem(race.get('title', '')[:45]))
            self.small_field_table.setItem(row, 1, QTableWidgetItem(f"{icon} {rtype}"))

            track_item = QTableWidgetItem(race.get('track', '')[:25])
            self.small_field_table.setItem(row, 2, track_item)

            # Runner count — colour by field size
            runners_item = QTableWidgetItem(f"  {n_runners} runners")
            if n_runners <= 3:
                runners_item.setForeground(QColor('#00FF88'))   # bright green — tiny field
            elif n_runners <= 5:
                runners_item.setForeground(QColor('#FFD700'))   # gold
            else:
                runners_item.setForeground(QColor('#FF9800'))   # orange
            self.small_field_table.setItem(row, 3, runners_item)

            # Top 3 predictions
            for pi, pred in enumerate(preds[:3]):
                odds_s = f" (${pred['odds']:.2f})" if pred.get('odds') else ''
                cell = QTableWidgetItem(f"{pred['name']}{odds_s}")
                cell.setForeground(QColor(pred_colors[pi]))
                self.small_field_table.setItem(row, 4 + pi, cell)

            race_time = race.get('time', '')
            self.small_field_table.setItem(row, 7, QTableWidgetItem(f"{today} {race_time}"))
            self.small_field_table.setItem(row, 8, QTableWidgetItem(self.calculate_countdown(today, race_time)))

        count = len(small_field_races)
        self.small_field_label.setText(
            f"🎯 {count} race{'s' if count != 1 else ''} with 6 or fewer runners today "
            f"— less competition, better chance of winning:"
        )
        self.log(f"Higher Odds tab: {count} small-field races found (≤6 runners)")

    def on_small_field_race_clicked(self, index):
        row = index.row()
        race = getattr(self, '_small_field_row_map', {}).get(row)
        if race:
            self._current_race = race
            self._show_race_analysis(race)
            self._show_god_mode_race(race)
            self.tabs.setCurrentIndex(4)   # switch to God Mode analysis

    def on_race_clicked(self, index):
        row = index.row()
        race = getattr(self, '_race_row_map', {}).get(row)
        if race:
            self._current_race = race
            self._show_race_analysis(race)
            self._show_god_mode_race(race)
            self.tabs.setCurrentIndex(3)

    def _race_predictions(self, race):
        """Predictions for one race, using its distance and type for the form lookups."""
        return self.analyzer.calculate_predictions(
            race.get('competitors', []),
            distance=race.get('distance'),
            race_type=race.get('type', ''))

    def _show_race_analysis(self, race):
        comps = race.get('competitors', [])
        preds = self._race_predictions(race)
        lines = [f"{'='*60}", f"  {race.get('title','?')}",
                 f"  {race.get('type','?')}  |  {race.get('time','?')}  |  {race.get('track','?')}",
                 f"{'='*60}", f"  Runners: {len(comps)}", "", "  TOP PREDICTIONS:"]
        for i, p in enumerate(preds[:3]):
            m = ['🥇','🥈','🥉'][i] if i < 3 else f'{i+1}.'
            src = p.get('source', '')
            lines.append(f"  {m} {p['name']}  [{src}]")
            bd = p.get('breakdown', {})
            if bd and p.get('source','') != '📉 Odds only':
                momentum_label = bd.get('momentum_label', '')
                lines.append(f"     Score: {p['score_pct']:.1f}%  "
                              f"Recent:{bd.get('recent_form',0):.1f}%  "
                              f"Momentum:{momentum_label}  "
                              f"Market:{bd.get('market',0):.1f}%")
                lines.append(f"     Dist:{bd.get('distance',0):.1f}%  "
                              f"Cond:{bd.get('condition',0):.1f}%  "
                              f"Barrier:{bd.get('barrier',0):.1f}%  "
                              f"Career:{bd.get('career',0):.1f}%")
            else:
                lines.append(f"     WIN: ${p['odds']:.2f}  Market: {p['implied_probability']:.1f}%  Score: {p['score_pct']:.1f}%")
        lines += multibets.report_lines(preds)
        # Calculate normalised win % for each runner (strips out bookmaker margin)
        sorted_comps = sorted(comps, key=lambda x: x.get('odds') or 999)
        total_implied = sum((1 / c['odds']) for c in sorted_comps if c.get('odds') and c['odds'] > 0)
        lines += ["", "  ALL RUNNERS (by WIN odds):"]
        has_form_stats = any(c.get('form_stats') for c in comps)
        if has_form_stats:
            lines.append(f"  {'#':>3} {'Name':<25} {'Barr':<5} {'WIN':<10} {'PLACE':<10} {'Mkt %':>6}  {'Score %':>8}  {'Recent W%':>9}  {'Momentum':>9}")
        else:
            lines.append(f"  {'#':>3} {'Name':<25} {'Barr':<5} {'WIN':<10} {'PLACE':<10} {'WIN %':>6}  {'Mkt %':>6}")
        lines.append(f"  {'-'*90}")
        # Build all predictions for full runner list
        all_preds = {p['name']: p for p in preds}
        for c in sorted_comps:
            win_odds = c.get('odds')
            plc_odds = c.get('place_odds')
            win  = f"${win_odds:.2f}"  if win_odds else 'N/A'
            plc  = f"${plc_odds:.2f}" if plc_odds else 'N/A'
            raw_pct = (1 / win_odds * 100) if win_odds and win_odds > 0 else 0
            norm_pct = (raw_pct / (total_implied * 100) * 100) if total_implied > 0 else 0
            pred = all_preds.get(c.get('name',''), {})
            # The scraper passes a missing number or barrier through as None, which can't be padded.
            runner_no = c.get('number') or '?'
            barrier = c.get('barrier') or '?'
            if has_form_stats:
                score = pred.get('score_pct', 0)
                bd = pred.get('breakdown', {})
                recent_w = bd.get('recent_form', 0)
                momentum_label = bd.get('momentum_label', '—')
                score_str = f"{score:>7.1f}%" if score else f"{'—':>8}"
                recent_str = f"{recent_w:>8.1f}%" if recent_w else f"{'—':>9}"
                lines.append(
                    f"  #{runner_no:>2} {c.get('name','?'):<25} "
                    f"B{barrier:<4} {win:<10} {plc:<10} "
                    f"{norm_pct:>5.1f}%  {score_str}  {recent_str}  {momentum_label:>9}"
                )
            else:
                pct_bar = '█' * int(norm_pct / 5)
                lines.append(
                    f"  #{runner_no:>2} {c.get('name','?'):<25} "
                    f"B{barrier:<4} {win:<10} {plc:<10} "
                    f"{raw_pct:>5.1f}%  {norm_pct:>5.1f}%  {pct_bar}"
                )
        lines.append(f"  {'-'*80}")
        lines.append(f"  {'Overround (book margin):':<40} {total_implied*100 - 100:+.1f}%")

        # ── Form Data Section (if imported) ──────────────────────────────────
        has_form = any(c.get('name','').lower() in self.form_data for c in comps)
        if has_form:
            lines += ["", f"{'='*60}", "  📋 DETAILED FORM DATA", f"{'='*60}"]
            for c in sorted_comps:
                name_key = c.get('name', '').lower()
                fd = self.form_data.get(name_key)
                if not fd:
                    continue
                num = c.get('number', '?')
                name = c.get('name', '?')
                lines.append(f"\n  ── #{num} {name} ──────────────────────")

                # Career & form stats
                info_parts = []
                if fd.get('career'):
                    info_parts.append(f"Career: {fd['career']}")
                if fd.get('win_pct') is not None:
                    info_parts.append(f"Win%: {fd['win_pct']:.1f}%")
                if fd.get('place_pct') is not None:
                    info_parts.append(f"Place%: {fd['place_pct']:.1f}%")
                if info_parts:
                    lines.append(f"  {' | '.join(info_parts)}")

                # Bio / physical
                bio_parts = []
                if fd.get('bio'):
                    bio_parts.append(fd['bio'])
                if fd.get('colour'):
                    bio_parts.append(f"Col: {fd['colour']}")
                if fd.get('weight'):
                    bio_parts.append(f"Wt: {fd['weight']}")
                if fd.get('sb_rating'):
                    bio_parts.append(f"SB: {fd['sb_rating']}")
                if bio_parts:
                    lines.append(f"  {' | '.join(bio_parts)}")

                # Breeding
                breeding = []
                if fd.get('sire'):
                    breeding.append(f"Sire: {fd['sire']}")
                if fd.get('dam'):
                    breeding.append(f"Dam: {fd['dam']}")
                if breeding:
                    lines.append(f"  {' | '.join(breeding)}")

                # Form string + best time
                misc = []
                if fd.get('form_string'):
                    misc.append(f"Last 6: {fd['form_string']}")
                if fd.get('best_time') and fd['best_time'] != 'FSTD':
                    misc.append(f"Best: {fd['best_time']}")
                if fd.get('track_dist'):
                    misc.append(f"Trk/Dist: {fd['track_dist']}")
                if fd.get('days_since'):
                    misc.append(f"Days since last: {fd['days_since']}")
                if misc:
                    lines.append(f"  {' | '.join(misc)}")

                # Trainer
                if fd.get('trainer'):
                    lines.append(f"  Trainer: {fd['trainer']}")

                # Recent starts table
                starts = fd.get('recent_starts', [])
                if starts:
                    lines.append(f"  {'Date':<12} {'Trk':<5} {'Dist':<5} {'Pos':>4} {'Box':>4} {'SP':<8} {'Split':<8} {'Margin':<12} {'Grade'}")
                    lines.append(f"  {'-'*80}")
                    for s in starts[:6]:
                        pos_str = f"{s.get('position','?')}{'st' if s.get('position')==1 else 'nd' if s.get('position')==2 else 'rd' if s.get('position')==3 else 'th'}"
                        lines.append(
                            f"  {s.get('date','?'):<12} {s.get('track',''):<5} "
                            f"{s.get('distance',''):<5} {pos_str:>4} "
                            f"{str(s.get('box','')):<5} {s.get('sp',''):<8} "
                            f"{s.get('split',''):<8} {s.get('margin',''):<12} "
                            f"{s.get('grade','')}"
                        )
                    lines.append(f"  {'-'*80}")

        self.analysis_text.setText('\n'.join(lines))

    def _show_god_mode_race(self, race):
        self.god_label.setText(f"👁️ God Mode: {race.get('title','Race')}")
        self.god_table.setSortingEnabled(False)
        self.god_table.setRowCount(0)
        comps = race.get('competitors', [])
        all_preds = {p['name']: p for p in self._race_predictions(race)}
        for comp in comps:
            row = self.god_table.rowCount()
            self.god_table.insertRow(row)
            win = comp.get('odds')
            plc = comp.get('place_odds')
            pred = all_preds.get(comp.get('name', ''), {})
            score_pct = pred.get('score_pct')
            self.god_table.setItem(row, 0, QTableWidgetItem(str(comp.get('number', ''))))
            self.god_table.setItem(row, 1, QTableWidgetItem(comp.get('name', '')))
            self.god_table.setItem(row, 2, QTableWidgetItem(str(comp.get('barrier', ''))))
            self.god_table.setItem(row, 3, QTableWidgetItem(comp.get('jockey') or ''))
            self.god_table.setItem(row, 4, QTableWidgetItem(comp.get('trainer') or ''))
            win_item = QTableWidgetItem(f"${win:.2f}" if win else '-')
            if win and win <= 3.0:
                win_item.setForeground(QColor('#FFD700'))
            elif win and win <= 6.0:
                win_item.setForeground(QColor('#90EE90'))
            self.god_table.setItem(row, 5, win_item)
            self.god_table.setItem(row, 6, QTableWidgetItem(f"${plc:.2f}" if plc else '-'))
            # Score % column
            if score_pct is not None:
                score_item = QTableWidgetItem(f"{score_pct:.1f}%")
                if score_pct >= 20:
                    score_item.setForeground(QColor('#FFD700'))
                elif score_pct >= 12:
                    score_item.setForeground(QColor('#90EE90'))
                self.god_table.setItem(row, 7, score_item)
            else:
                self.god_table.setItem(row, 7, QTableWidgetItem('—'))
        self.god_table.setSortingEnabled(True)

    def _on_god_runner_clicked(self, row, col):
        """Show runner stats popup when a cell is double-clicked in God Mode."""
        name_item = self.god_table.item(row, 1)
        if not name_item:
            return
        runner_name = name_item.text().strip()
        # Prefer pasted form data, fall back to scraped form_stats
        fd = self.form_data.get(runner_name.lower(), {})
        if not fd and self._current_race:
            for comp in self._current_race.get('competitors', []):
                if comp.get('name', '').lower() == runner_name.lower():
                    fs = comp.get('form_stats', {})
                    if fs:
                        # Convert scraped form_stats to dialog-compatible format
                        career = fs.get('career', {})
                        fd = {
                            'career': f"Starts:{career.get('starts','-')} W:{career.get('wins','-')}",
                            'win_pct': career.get('win_rate'),
                            'place_pct': career.get('place_rate'),
                            'recent_starts': [],
                            '_raw_form_stats': fs,
                        }
                    break
        dlg = RunnerStatsDialog(runner_name, fd, self)
        dlg.exec_()

    def calculate_countdown(self, race_date, race_time):
        try:
            if not race_time or race_time.strip() in ('', 'TBD', 'Not specified'):
                return 'TBD'
            race_time = race_time.strip()
            race_dt = None
            for fmt in ('%Y-%m-%d %I:%M %p', '%Y-%m-%d %H:%M'):
                try:
                    race_dt = datetime.strptime(f'{race_date} {race_time}', fmt)
                    break
                except ValueError:
                    pass
            if race_dt is None:
                return 'TBD'
            now = datetime.now()
            diff = race_dt - now
            if diff.total_seconds() < -43200:  # >12h ago → must be next day
                race_dt += timedelta(days=1)
                diff = race_dt - now
            if diff.total_seconds() < 0:
                return '⏱️ LIVE'
            h = int(diff.total_seconds() // 3600)
            m = int((diff.total_seconds() % 3600) // 60)
            return f'⏱️ {h}h {m}m' if h else f'⏱️ {m}m'
        except Exception:
            return 'TBD'

    def update_all_countdowns(self):
        today = datetime.now().strftime('%Y-%m-%d')
        for row in range(self.races_table.rowCount()):
            ti = self.races_table.item(row, 5)
            if ti:
                parts = ti.text().split(' ', 1)
                rdate = parts[0] if parts else today
                rtime = parts[1] if len(parts) > 1 else ''
                cd = self.races_table.item(row, 6)
                if cd:
                    cd.setText(self.calculate_countdown(rdate, rtime))

    def check_for_scratches(self):
        self.log('🔄 Checking for scratched runners...')
        if not self.current_races:
            return
        try:
            scraper = AustralianBettingScraper()
            fresh = scraper.scrape_all_races()
            scraper.close()
            if fresh:
                lookup = {r['title']: r for r in fresh}
                updated = sum(1 for i, r in enumerate(self.current_races)
                              if r.get('title') in lookup and not self.current_races.__setitem__(i, lookup[r['title']]))
                if updated:
                    self.log(f'✅ Updated {updated} races')
                    self.show_predictions()
                    self.show_small_field_races()
        except Exception as e:
            self.log(f'Scratch check error: {e}')

    def refresh_stats(self):
        try:
            self.stats_table.setSortingEnabled(False)
            self.stats_table.setRowCount(0)
            if not self.current_races:
                self.stats_label.setText("No races loaded yet — click 'Scrape Betting Sites' first.")
                return
            total_runners = sum(len(r.get('competitors', [])) for r in self.current_races)
            self.stats_label.setText(f"Today's Runners ({total_runners} runners across {len(self.current_races)} races):")
            for race in self.current_races:
                comps = race.get('competitors', [])
                if not comps:
                    continue
                preds = self._race_predictions(race)
                pred_names = [p['name'] for p in preds]
                race_title = race.get('title', '')
                race_time  = race.get('time', '')
                # ── Divider / header row ──
                div_row = self.stats_table.rowCount()
                self.stats_table.insertRow(div_row)
                self.stats_table.setRowHeight(div_row, 22)
                label = f"  {race_title}  •  {race_time}  •  {race.get('type','')}"
                header_item = QTableWidgetItem(label)
                header_item.setFlags(Qt.ItemIsEnabled)
                header_item.setBackground(__import__('PyQt5.QtGui', fromlist=['QColor']).QColor(45, 65, 95))
                header_item.setForeground(__import__('PyQt5.QtGui', fromlist=['QColor']).QColor(180, 210, 255))
                font = header_item.font()
                font.setBold(True)
                header_item.setFont(font)
                self.stats_table.setItem(div_row, 0, header_item)
                self.stats_table.setSpan(div_row, 0, 1, 7)
                # ── Runners for this race ──
                for comp in sorted(comps, key=lambda x: float(x.get('odds') or 99)):
                    rank = ''
                    if comp['name'] in pred_names:
                        rank = f"#{pred_names.index(comp['name'])+1}"
                    row = self.stats_table.rowCount()
                    self.stats_table.insertRow(row)
                    self.stats_table.setItem(row, 0, QTableWidgetItem(''))
                    self.stats_table.setItem(row, 1, QTableWidgetItem(comp.get('name', '')))
                    self.stats_table.setItem(row, 2, QTableWidgetItem(comp.get('jockey', '')))
                    self.stats_table.setItem(row, 3, QTableWidgetItem(comp.get('trainer', '')))
                    odds_val = float(comp.get('odds') or 0)
                    place_val = float(comp.get('place_odds') or 0)
                    self.stats_table.setItem(row, 4, QTableWidgetItem(f"{odds_val:.2f}" if odds_val else '-'))
                    self.stats_table.setItem(row, 5, QTableWidgetItem(f"{place_val:.2f}" if place_val else '-'))
                    rank_item = QTableWidgetItem(rank)
                    if rank == '#1':
                        rank_item.setForeground(__import__('PyQt5.QtGui', fromlist=['QColor']).QColor(255, 215, 0))
                    self.stats_table.setItem(row, 6, rank_item)
        except Exception as e:
            self.log(f'Stats refresh error: {e}')

    def calculate_variations(self):
        text = self.var_input.text().strip()
        if not text:
            return
        # Parse as individual runner numbers — split on commas/spaces or treat each char as a digit
        if ',' in text or ' ' in text:
            runners = [x.strip() for x in text.replace(',', ' ').split() if x.strip()]
        else:
            runners = list(text)  # each character = one runner number
        if len(runners) < 2:
            self.var_count_label.setText('⚠️ Enter at least 2 runner numbers.')
            return
        if len(runners) > 8:
            self.var_count_label.setText('⚠️ Max 8 runners (would generate too many rows).')
            return
        perms = list(itertools.permutations(runners))
        n = len(perms)
        self.var_count_label.setText(
            f'✅  {len(runners)} runners  →  {n} variations   '
            f'({"  ×  ".join(str(i) for i in range(len(runners), 0, -1))} = {n})'
        )
        # Build table: one column per finishing position
        cols = len(runners)
        headers = ['1st','2nd','3rd','4th','5th','6th','7th','8th'][:cols]
        self.var_table.setSortingEnabled(False)
        self.var_table.setRowCount(0)
        self.var_table.setColumnCount(cols)
        self.var_table.setHorizontalHeaderLabels(headers)
        vh = self.var_table.horizontalHeader()
        vh.setSectionResizeMode(QHeaderView.Stretch)
        colors = ['#FFD700','#C0C0C0','#CD7F32','#aaddff','#ffaaaa','#aaffaa','#ffddaa','#ddaaff']
        for i, perm in enumerate(perms):
            row = self.var_table.rowCount()
            self.var_table.insertRow(row)
            for col, runner in enumerate(perm):
                item = QTableWidgetItem(str(runner))
                item.setTextAlignment(Qt.AlignCenter)
                item.setForeground(QColor(colors[col % len(colors)]))
                self.var_table.setItem(row, col, item)
        self.var_table.setSortingEnabled(True)

    def clear_database(self):
        if QMessageBox.question(self, 'Clear Database',
                                'Delete all historical race data?',
                                QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            try:
                import sqlite3, os
                conn = sqlite3.connect(os.path.join(os.path.dirname(__file__), 'betting_data.db'))
                c = conn.cursor()
                for tbl in ('races', 'competitors', 'competitor_stats'):
                    c.execute(f'DELETE FROM {tbl}')
                conn.commit()
                conn.close()
                self.current_races = []
                for tbl in (self.races_table, self.god_table, self.stats_table):
                    tbl.setRowCount(0)
                self.log('✅ Database cleared.')
            except Exception as e:
                self.log(f'Clear error: {e}')

    # ─── Form Data Import ────────────────────────────────────────────────────

    def open_form_paste_dialog(self):
        """Open dialog to paste and parse runner form data."""
        dlg = QDialog(self)
        dlg.setWindowTitle('📋 Import Form Data')
        dlg.setMinimumSize(700, 520)
        layout = QVBoxLayout(dlg)

        instr = QLabel(
            '<b>Paste form text from Sportsbet or TAB below.</b><br>'
            'Supports both Horse and Greyhound formats.<br>'
            'Each runner block starts with a number followed by name, e.g. <i>1. Horse Name (1)</i>'
        )
        instr.setWordWrap(True)
        instr.setStyleSheet('padding:6px;color:#ccc;')
        layout.addWidget(instr)

        self.form_paste_edit = QTextEdit()
        self.form_paste_edit.setPlaceholderText(
            'Paste form data here...\n\n'
            'Example:\n'
            '1. Power Of One (1)\nF: 144256\nT: Jillian Stamford\n'
            'Career 11: 1-1-0\nWin %9.09%\nPlace %18.18%\n...'
        )
        self.form_paste_edit.setStyleSheet('font-family:monospace;font-size:12px')
        layout.addWidget(self.form_paste_edit)

        self.form_parse_result = QLabel('')
        self.form_parse_result.setStyleSheet('color:#90EE90;padding:4px')
        layout.addWidget(self.form_parse_result)

        btns = QDialogButtonBox()
        parse_btn = QPushButton('Parse & Import')
        parse_btn.setStyleSheet('background:#2a7ac0;color:white;padding:6px 16px;font-weight:bold')
        parse_btn.clicked.connect(lambda: self._do_parse_form(dlg))
        btns.addButton(parse_btn, QDialogButtonBox.AcceptRole)
        cancel_btn = QPushButton('Cancel')
        cancel_btn.clicked.connect(dlg.reject)
        btns.addButton(cancel_btn, QDialogButtonBox.RejectRole)
        layout.addWidget(btns)
        dlg.exec_()

    def _do_parse_form(self, dlg):
        """Parse the pasted form text and store in self.form_data."""
        text = self.form_paste_edit.toPlainText().strip()
        if not text:
            self.form_parse_result.setText('⚠️ Nothing to parse.')
            return
        parsed = self._parse_form_text(text)
        if not parsed:
            self.form_parse_result.setText('⚠️ Could not parse any runners. Check format.')
            return
        for name, data in parsed.items():
            self.form_data[name] = data
        count = len(parsed)
        names = ', '.join(list(parsed.keys())[:4])
        if len(parsed) > 4:
            names += f' +{len(parsed)-4} more'
        self.form_parse_result.setText(f'✅ Imported {count} runner(s): {names}')
        self.form_status_label.setText(f'📋 {len(self.form_data)} runner(s) with form data')
        self.form_status_label.setStyleSheet('color:#90EE90;font-size:12px')
        self.log(f'📋 Imported form data for {count} runner(s): {names}')
        # Refresh analysis if a race is currently shown
        if hasattr(self, '_current_race') and self._current_race:
            self._show_race_analysis(self._current_race)
        dlg.accept()

    def clear_form_data(self):
        self.form_data.clear()
        self.form_status_label.setText('No form data loaded')
        self.form_status_label.setStyleSheet('color:#888;font-size:12px')
        self.log('🗑️ Form data cleared.')
        if hasattr(self, '_current_race') and self._current_race:
            self._show_race_analysis(self._current_race)

    def _parse_form_text(self, text):
        """
        Parse Sportsbet/TAB form text into a dict of {runner_name_lower: form_dict}.
        Handles both horse and greyhound formats.
        """
        results = {}
        # Split into runner blocks by detecting headers like "1. Name (box)" or "1. Name"
        blocks = re.split(r'\n(?=\d+\.\s+[A-Z])', text)
        if len(blocks) <= 1:
            # Try alternate split: just numbered lines
            blocks = re.split(r'(?m)^(?=\d+\.\s)', text)

        for block in blocks:
            block = block.strip()
            if not block:
                continue
            fd = self._parse_single_runner_block(block)
            if fd and fd.get('name'):
                results[fd['name'].lower()] = fd
        return results

    def _parse_single_runner_block(self, block):
        """Parse a single runner's form block."""
        lines = [l.strip() for l in block.split('\n') if l.strip()]
        if not lines:
            return None

        fd = {'name': '', 'number': None, 'box': None, 'form_string': '',
              'trainer': '', 'early_speed': '', 'bio': '', 'colour': '',
              'sire': '', 'dam': '', 'career': '', 'win_pct': None,
              'place_pct': None, 'best_time': '', 'weight': '',
              'prize_money': '', 'sb_rating': '', 'whelped': '',
              'recent_starts': [], 'track_dist': '', 'days_since': ''}

        # First line: "N. Name (box)" or "N. Name"
        m = re.match(r'^(\d+)\.\s+(.+?)(?:\s*\((\d+)\))?\s*$', lines[0])
        if m:
            fd['number'] = int(m.group(1))
            fd['name'] = m.group(2).strip()
            if m.group(3):
                fd['box'] = int(m.group(3))
        else:
            # Try fallback: extract name from first line
            words = lines[0].split()
            if words:
                fd['name'] = ' '.join(words[1:]) if words[0].rstrip('.').isdigit() else lines[0]

        if not fd['name']:
            return None

        # Parse remaining lines
        i = 1
        recent_start = {}
        while i < len(lines):
            line = lines[i]

            # Form string: "F: 144256" or "Last 6: 144256"
            m = re.match(r'^(?:F:|Last\s*6\s*:?)\s*([0-9x]+)$', line, re.I)
            if m:
                fd['form_string'] = m.group(1)
                i += 1; continue

            # Trainer
            m = re.match(r'^T:\s*(.+)$', line)
            if m:
                fd['trainer'] = m.group(1).strip()
                i += 1; continue

            # Early Speed
            m = re.match(r'^Early Speed\s*:\s*(.+)$', line, re.I)
            if m:
                fd['early_speed'] = m.group(1).strip()
                i += 1; continue

            # Bio
            m = re.match(r'^Bio\s*:\s*(.+)$', line, re.I)
            if m:
                fd['bio'] = m.group(1).strip()
                i += 1; continue

            # Colour
            m = re.match(r'^Colou?r\s*:\s*(.+)$', line, re.I)
            if m:
                fd['colour'] = m.group(1).strip()
                i += 1; continue

            # Sire
            m = re.match(r'^Sire\s*:\s*(.+)$', line, re.I)
            if m:
                fd['sire'] = m.group(1).strip()
                i += 1; continue

            # Dam
            m = re.match(r'^Dam\s*:\s*(.+)$', line, re.I)
            if m:
                fd['dam'] = m.group(1).strip()
                i += 1; continue

            # Career: "Career11: 1-1-0" or "Career 10: 2-3-1"
            m = re.match(r'^Career\s*(\d+)\s*:\s*(\d+)-(\d+)-(\d+)', line, re.I)
            if m:
                fd['career'] = f"{m.group(1)} starts: {m.group(2)}W-{m.group(3)}P-{m.group(4)}S"
                fd['career_starts'] = int(m.group(1))
                fd['career_wins'] = int(m.group(2))
                fd['career_places'] = int(m.group(3))
                i += 1; continue

            # Win %
            m = re.match(r'^Win\s*%\s*([0-9.]+)%', line, re.I)
            if m:
                fd['win_pct'] = float(m.group(1))
                i += 1; continue

            # Place %
            m = re.match(r'^Place\s*%\s*([0-9.]+)%', line, re.I)
            if m:
                fd['place_pct'] = float(m.group(1))
                i += 1; continue

            # Track/Dist: "Trk/Dist0: 0-0-0"
            m = re.match(r'^Trk/Dist\d*\s*:\s*(.+)$', line, re.I)
            if m:
                fd['track_dist'] = m.group(1).strip()
                i += 1; continue

            # Best Time
            m = re.match(r'^Best\s*Time\s*:?\s*(.+)$', line, re.I)
            if m:
                fd['best_time'] = m.group(1).strip()
                i += 1; continue

            # Whelped/Foaled date
            m = re.match(r'^(?:Whelped|Foaled)\s*:?\s*(.+)$', line, re.I)
            if m:
                fd['whelped'] = m.group(1).strip()
                i += 1; continue

            # Prize Money
            m = re.match(r'^Prize\s*Money\s*:?\s*(\$[\d,]+)', line, re.I)
            if m:
                fd['prize_money'] = m.group(1).strip()
                i += 1; continue

            # SB Rating
            m = re.match(r'^SB\s*Rating\s*:?\s*(\d+)', line, re.I)
            if m:
                fd['sb_rating'] = m.group(1).strip()
                i += 1; continue

            # Weight
            m = re.match(r'^Weight\s*:?\s*([0-9.]+\s*kg)', line, re.I)
            if m:
                fd['weight'] = m.group(1).strip()
                i += 1; continue

            # Days since last race
            m = re.match(r'^(\d+)\s*days?\s*since\s*last\s*race', line, re.I)
            if m:
                fd['days_since'] = m.group(1)
                i += 1; continue

            # Recent start detection — track code + time + distance: e.g. "HOB" or "LCN"
            m = re.match(r'^([A-Z]{2,4})\s*$', line)
            if m and i+1 < len(lines):
                recent_start = {'track': m.group(1)}
                i += 1; continue

            # Time line after track: "27.09s" or "16.95s"
            if recent_start and not recent_start.get('win_time'):
                m = re.match(r'^([0-9.]+s?)$', line)
                if m:
                    recent_start['win_time'] = m.group(1)
                    i += 1; continue

            # Distance: "461" or "515"
            if recent_start and not recent_start.get('distance'):
                m = re.match(r'^(\d{3,4})$', line)
                if m:
                    recent_start['distance'] = m.group(1)
                    i += 1; continue

            # Date: "05/02/2026" or "02-02-2026"
            m = re.match(r'^(\d{2}[/\-]\d{2}[/\-]\d{4})$', line)
            if m and recent_start:
                recent_start['date'] = m.group(1)
                i += 1; continue

            # Position: "6th", "1st", "2nd"
            m = re.match(r'^(\d+)(st|nd|rd|th)$', line, re.I)
            if m and recent_start:
                recent_start['position'] = int(m.group(1))
                i += 1; continue

            # Box
            m = re.match(r'^Box\s*:\s*(\d+)$', line, re.I)
            if m and recent_start:
                recent_start['box'] = int(m.group(1))
                i += 1; continue

            # Margin
            m = re.match(r'^Margin\s*:\s*(.+)$', line, re.I)
            if m and recent_start:
                recent_start['margin'] = m.group(1).strip()
                i += 1; continue

            # SP (Starting Price)
            m = re.match(r'^SP\s*:\s*(\$[0-9.]+)$', line, re.I)
            if m and recent_start:
                recent_start['sp'] = m.group(1).strip()
                i += 1; continue

            # In Run
            m = re.match(r'^In\s*Run\s*:\s*(.+)$', line, re.I)
            if m and recent_start:
                recent_start['in_run'] = m.group(1).strip()
                i += 1; continue

            # Split time
            m = re.match(r'^Split\s*:\s*([0-9.]+s?)$', line, re.I)
            if m and recent_start:
                recent_start['split'] = m.group(1).strip()
                i += 1; continue

            # Win Time (of the race winner, not this runner)
            m = re.match(r'^Win\s*Time\s*:\s*([0-9.]+s?)$', line, re.I)
            if m and recent_start:
                recent_start['race_win_time'] = m.group(1).strip()
                i += 1; continue

            # Grade
            m = re.match(r'^Grade\s*:\s*(.+)$', line, re.I)
            if m and recent_start:
                recent_start['grade'] = m.group(1).strip()
                i += 1; continue

            # 1st/2nd
            m = re.match(r'^1st/2nd\s*:\s*(.+)$', line, re.I)
            if m and recent_start:
                recent_start['first_second'] = m.group(1).strip()
                if recent_start.get('date') or recent_start.get('position') is not None:
                    fd['recent_starts'].append(dict(recent_start))
                recent_start = {}
                i += 1; continue

            i += 1

        # Push any dangling recent_start
        if recent_start and (recent_start.get('date') or recent_start.get('position') is not None):
            fd['recent_starts'].append(dict(recent_start))

        return fd if fd['name'] else None


def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(45, 45, 45))
    palette.setColor(QPalette.WindowText, QColor(220, 220, 220))
    palette.setColor(QPalette.Base, QColor(35, 35, 35))
    palette.setColor(QPalette.AlternateBase, QColor(53, 53, 53))
    palette.setColor(QPalette.Text, QColor(220, 220, 220))
    palette.setColor(QPalette.Button, QColor(53, 53, 53))
    palette.setColor(QPalette.ButtonText, QColor(220, 220, 220))
    palette.setColor(QPalette.Highlight, QColor(42, 130, 218))
    palette.setColor(QPalette.HighlightedText, QColor(0, 0, 0))
    app.setPalette(palette)
    window = BettingPredictorApp()
    window.show()
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
