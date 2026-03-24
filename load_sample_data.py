import sqlite3
from database import BettingDatabase
from datetime import datetime

# Sample horse racing data - EXPANDED
HORSE_RACES = [
    {
        'race_id': 'flemington_r1',
        'track': 'Flemington',
        'race_name': 'Race 1 - 1200m',
        'distance': 1200,
        'race_type': 'Horse Racing',
        'date': '2026-03-24',
        'time': '13:30',
        'competitors': [
            {'name': 'Thunder Strike', 'barrier': 1, 'odds': 4.5, 'jockey': 'James McDonald', 'trainer': 'Chris Waller'},
            {'name': 'Missile Maid', 'barrier': 2, 'odds': 5.8, 'jockey': 'Damien Oliver', 'trainer': 'Darren Weir'},
            {'name': 'Flash Fire', 'barrier': 3, 'odds': 3.2, 'jockey': 'Hugh Bowman', 'trainer': 'Gai Waterhouse'},
            {'name': 'Silver Spirit', 'barrier': 4, 'odds': 7.5, 'jockey': 'Craig Williams', 'trainer': 'Lee Freedman'},
            {'name': 'Golden Arrow', 'barrier': 5, 'odds': 6.2, 'jockey': 'Kerrin McEvoy', 'trainer': 'Anthony Cummings'},
        ]
    },
    {
        'race_id': 'randwick_r2',
        'track': 'Randwick',
        'race_name': 'Race 2 - 1600m',
        'distance': 1600,
        'race_type': 'Horse Racing',
        'date': '2026-03-24',
        'time': '14:45',
        'competitors': [
            {'name': 'Storm Cloud', 'barrier': 1, 'odds': 3.8, 'jockey': 'James McDonald', 'trainer': 'Chris Waller'},
            {'name': 'Racing Ace', 'barrier': 2, 'odds': 5.2, 'jockey': 'Damien Oliver', 'trainer': 'Darren Weir'},
            {'name': 'Victory Lane', 'barrier': 3, 'odds': 4.1, 'jockey': 'Hugh Bowman', 'trainer': 'John Hawkes'},
        ]
    },
    {
        'race_id': 'caulfield_r1',
        'track': 'Caulfield',
        'race_name': 'Race 1 - 1000m',
        'distance': 1000,
        'race_type': 'Horse Racing',
        'date': '2026-03-24',
        'time': '12:15',
        'competitors': [
            {'name': 'Dragon Fire', 'barrier': 1, 'odds': 2.9, 'jockey': 'Zac Purton', 'trainer': 'Darren Weir'},
            {'name': 'Rapid Runner', 'barrier': 2, 'odds': 6.5, 'jockey': 'Mark Zahra', 'trainer': 'Robert Smerdon'},
            {'name': 'Night Vision', 'barrier': 3, 'odds': 4.2, 'jockey': 'Brian Morley', 'trainer': 'Mick Price'},
        ]
    },
    {
        'race_id': 'moonee_r3',
        'track': 'Moonee Valley',
        'race_name': 'Race 3 - 1400m',
        'distance': 1400,
        'race_type': 'Horse Racing',
        'date': '2026-03-24',
        'time': '15:30',
        'competitors': [
            {'name': 'Phantom Shadow', 'barrier': 1, 'odds': 5.1, 'jockey': 'Craig Williams', 'trainer': 'Darren Weir'},
            {'name': 'Royal Flush', 'barrier': 2, 'odds': 3.5, 'jockey': 'Thomas Marquardt', 'trainer': 'Archie Alexander'},
            {'name': 'Midnight Express', 'barrier': 3, 'odds': 7.2, 'jockey': 'Damien Oliver', 'trainer': 'Gai Waterhouse'},
        ]
    },
    {
        'race_id': 'ascot_r2',
        'track': 'Ascot',
        'race_name': 'Race 2 - 1200m',
        'distance': 1200,
        'race_type': 'Horse Racing',
        'date': '2026-03-24',
        'time': '16:45',
        'competitors': [
            {'name': 'Morning Glory', 'barrier': 1, 'odds': 4.8, 'jockey': 'Mitchell Gill', 'trainer': 'Grant Cox'},
            {'name': 'Blazing Star', 'barrier': 2, 'odds': 3.9, 'jockey': 'Shaun McGruddy', 'trainer': 'Stephen Miller'},
            {'name': 'Sunset Ridge', 'barrier': 3, 'odds': 6.1, 'jockey': 'Jarrod Todd', 'trainer': 'Peter Chapple'},
        ]
    },
]

# Sample greyhound racing data - EXPANDED
GREYHOUND_RACES = [
    {
        'race_id': 'sandy_g1',
        'track': 'Sandown Park',
        'race_name': 'Greyhound Race 1 - 500m',
        'distance': 500,
        'race_type': 'Greyhound',
        'date': '2026-03-24',
        'time': '18:15',
        'competitors': [
            {'name': 'Lightning Bolt', 'barrier': 1, 'odds': 3.5, 'trainer': 'Tony Thompson'},
            {'name': 'Silver Bullet', 'barrier': 2, 'odds': 4.2, 'trainer': 'David Harris'},
            {'name': 'Blazing Comet', 'barrier': 3, 'odds': 2.8, 'trainer': 'Sarah Mitchell'},
            {'name': 'Thunder King', 'barrier': 4, 'odds': 5.1, 'trainer': 'Mike Johnson'},
            {'name': 'Flash Gordon', 'barrier': 5, 'odds': 6.8, 'trainer': 'Peter Davis'},
        ]
    },
    {
        'race_id': 'mb_g2',
        'track': 'Melbourne Park',
        'race_name': 'Greyhound Race 2 - 700m',
        'distance': 700,
        'race_type': 'Greyhound',
        'date': '2026-03-24',
        'time': '19:45',
        'competitors': [
            {'name': 'Rocket Man', 'barrier': 1, 'odds': 4.5, 'trainer': 'Mark Wilson'},
            {'name': 'Speedy Paws', 'barrier': 2, 'odds': 3.2, 'trainer': 'Lucy Brown'},
            {'name': 'Flying Fox', 'barrier': 3, 'odds': 5.8, 'trainer': 'James White'},
        ]
    },
    {
        'race_id': 'wg_g3',
        'track': 'Wentworth Park',
        'race_name': 'Greyhound Race 3 - 600m',
        'distance': 600,
        'race_type': 'Greyhound',
        'date': '2026-03-24',
        'time': '20:15',
        'competitors': [
            {'name': 'Storm Runner', 'barrier': 1, 'odds': 3.1, 'trainer': 'Bob Smith'},
            {'name': 'Swift Current', 'barrier': 2, 'odds': 5.5, 'trainer': 'Anna Lee'},
            {'name': 'Midnight Chase', 'barrier': 3, 'odds': 4.9, 'trainer': 'Neil Brown'},
            {'name': 'Velocity King', 'barrier': 4, 'odds': 2.5, 'trainer': 'Chris Tucker'},
        ]
    },
    {
        'race_id': 'lg_g4',
        'track': 'Lakeland',
        'race_name': 'Greyhound Race 4 - 500m',
        'distance': 500,
        'race_type': 'Greyhound',
        'date': '2026-03-24',
        'time': '21:30',
        'competitors': [
            {'name': 'Desert Wind', 'barrier': 1, 'odds': 6.2, 'trainer': 'Rose Chen'},
            {'name': 'Ocean Wave', 'barrier': 2, 'odds': 4.8, 'trainer': 'Jack Roberts'},
            {'name': 'Mountain Peak', 'barrier': 3, 'odds': 3.6, 'trainer': 'Susan Miller'},
        ]
    },
]

# Historical race results to build profiles
HISTORICAL_RESULTS = [
    # Thunder Strike wins
    ('Thunder Strike', 'Horse Racing', 1, True, True, 'James McDonald'),
    ('Thunder Strike', 'Horse Racing', 1, True, True, 'James McDonald'),
    ('Thunder Strike', 'Horse Racing', 2, False, True, 'James McDonald'),
    ('Thunder Strike', 'Horse Racing', 3, False, False, 'James McDonald'),
    ('Thunder Strike', 'Horse Racing', 1, True, True, 'James McDonald'),
    
    # Missile Maid
    ('Missile Maid', 'Horse Racing', 2, False, True, 'Damien Oliver'),
    ('Missile Maid', 'Horse Racing', 1, True, True, 'Damien Oliver'),
    ('Missile Maid', 'Horse Racing', 2, False, True, 'Damien Oliver'),
    
    # Flash Fire (strong performer)
    ('Flash Fire', 'Horse Racing', 1, True, True, 'Hugh Bowman'),
    ('Flash Fire', 'Horse Racing', 1, True, True, 'Hugh Bowman'),
    ('Flash Fire', 'Horse Racing', 1, True, True, 'Hugh Bowman'),
    ('Flash Fire', 'Horse Racing', 2, False, True, 'Hugh Bowman'),
    
    # New horses
    ('Dragon Fire', 'Horse Racing', 1, True, True, 'Zac Purton'),
    ('Dragon Fire', 'Horse Racing', 1, True, True, 'Zac Purton'),
    ('Dragon Fire', 'Horse Racing', 2, False, True, 'Zac Purton'),
    ('Dragon Fire', 'Horse Racing', 1, True, True, 'Zac Purton'),
    
    ('Phantom Shadow', 'Horse Racing', 2, False, True, 'Craig Williams'),
    ('Phantom Shadow', 'Horse Racing', 1, True, True, 'Craig Williams'),
    ('Phantom Shadow', 'Horse Racing', 3, False, False, 'Craig Williams'),
    
    ('Morning Glory', 'Horse Racing', 1, True, True, 'Mitchell Gill'),
    ('Morning Glory', 'Horse Racing', 1, True, True, 'Mitchell Gill'),
    
    # Lightning Bolt (greyhound)
    ('Lightning Bolt', 'Greyhound', 1, True, True, None),
    ('Lightning Bolt', 'Greyhound', 1, True, True, None),
    ('Lightning Bolt', 'Greyhound', 2, False, True, None),
    
    # Blazing Comet (strong greyhound)
    ('Blazing Comet', 'Greyhound', 1, True, True, None),
    ('Blazing Comet', 'Greyhound', 1, True, True, None),
    ('Blazing Comet', 'Greyhound', 1, True, True, None),
    ('Blazing Comet', 'Greyhound', 2, False, True, None),
    
    # Speedy Paws
    ('Speedy Paws', 'Greyhound', 1, True, True, None),
    ('Speedy Paws', 'Greyhound', 2, False, True, None),
    
    # New greyhounds
    ('Storm Runner', 'Greyhound', 1, True, True, None),
    ('Storm Runner', 'Greyhound', 1, True, True, None),
    ('Storm Runner', 'Greyhound', 2, False, True, None),
    ('Storm Runner', 'Greyhound', 1, True, True, None),
    
    ('Velocity King', 'Greyhound', 1, True, True, None),
    ('Velocity King', 'Greyhound', 1, True, True, None),
    ('Velocity King', 'Greyhound', 1, True, True, None),
]

def populate_sample_data():
    db = BettingDatabase()
    
    print("Loading sample horse racing data...")
    for race in HORSE_RACES:
        db.add_race(race['race_id'], race['track'], race['race_type'], 
                   race['distance'], race.get('date', datetime.now().strftime("%Y-%m-%d")), 0, 
                   race.get('time', 'TBD'))
        
        for comp in race['competitors']:
            db.add_competitor(
                race['race_id'],
                comp['name'],
                race['race_type'],
                comp['barrier'],
                comp['odds'],
                None,
                False,
                False,
                comp.get('jockey', 'Unknown'),
                comp.get('trainer', 'Unknown')
            )
    
    print("Loading sample greyhound racing data...")
    for race in GREYHOUND_RACES:
        db.add_race(race['race_id'], race['track'], race['race_type'],
                   race['distance'], race.get('date', datetime.now().strftime("%Y-%m-%d")), 0,
                   race.get('time', 'TBD'))
        
        for comp in race['competitors']:
            db.add_competitor(
                race['race_id'],
                comp['name'],
                race['race_type'],
                comp['barrier'],
                comp['odds'],
                None,
                False,
                False,
                None,
                comp.get('trainer', 'Unknown')
            )
    
    print("Loading historical race results...")
    conn = sqlite3.connect('betting_data.db')
    c = conn.cursor()
    
    for competitor, race_type, position, win, place, jockey in HISTORICAL_RESULTS:
        c.execute('''UPDATE competitors 
                     SET finishing_position = ?, win = ?, place = ?
                     WHERE competitor_name = ? LIMIT 1''',
                 (position, win, place, competitor))
    
    conn.commit()
    conn.close()
    
    # Update all competitor stats
    print("Calculating performance statistics...")
    for competitor, race_type, _, _, _, _ in set(HISTORICAL_RESULTS):
        db.update_competitor_stats(competitor, race_type)
    
    print("✅ Sample data loaded successfully!")
    print(f"  - {len(HORSE_RACES)} horse racing events")
    print(f"  - {len(GREYHOUND_RACES)} greyhound racing events")
    print(f"  - {len(HISTORICAL_RESULTS)} historical race results")

if __name__ == '__main__':
    populate_sample_data()
