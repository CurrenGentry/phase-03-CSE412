-- =====================================================================
-- Sports Card Collection Tracker
-- 02_seed_data.sql : Data population
--
-- Run FROM THIS FOLDER so the relative CSV paths resolve:
--     cd database
--     psql -d cardtracker -f 02_seed_data.sql
-- =====================================================================

-- 1) CSV import with \copy (client-side, no superuser needed)
\copy team   (team_id, team_name, city, sport)                  FROM 'data/teams.csv'   WITH (FORMAT csv, HEADER true)
\copy player (player_id, first_name, last_name, position, sport) FROM 'data/players.csv' WITH (FORMAT csv, HEADER true)

-- 2) Manual INSERTs
INSERT INTO card_set (set_id, set_name, year, manufacturer, sport) VALUES
    (1, 'Topps Chrome',   2023, 'Topps',  'Baseball'),
    (2, 'Topps Series 1', 2024, 'Topps',  'Baseball'),
    (3, 'Topps Chrome',   2024, 'Topps',  'Baseball'),
    (4, 'Prizm',          2023, 'Panini', 'Basketball'),
    (5, 'Prizm',          2023, 'Panini', 'Football');

\copy card (card_id, card_number, player_id, team_id, set_id, card_type) FROM 'data/cards.csv' WITH (FORMAT csv, HEADER true)

INSERT INTO parallel (parallel_id, parallel_name, color, print_run, is_numbered) VALUES
    (1,  'Base',             NULL,      NULL, FALSE),
    (2,  'Refractor',        'Silver',  NULL, FALSE),
    (3,  'Gold Refractor',   'Gold',    50,   TRUE),
    (4,  'Orange Refractor', 'Orange',  25,   TRUE),
    (5,  'Silver Prizm',     'Silver',  NULL, FALSE),
    (6,  'Blue Prizm',       'Blue',    199,  TRUE),
    (7,  'Gold Prizm',       'Gold',    10,   TRUE),
    (8,  'Black Prizm',      'Black',   1,    TRUE),
    (9,  'Rainbow Foil',     'Rainbow', NULL, FALSE),
    (10, 'Gold Border',      'Gold',    2024, TRUE);

-- Every card gets a Base version plus the parallels for its product line.
INSERT INTO card_parallel (card_id, parallel_id)
SELECT c.card_id, p.parallel_id
FROM card c
JOIN card_set s ON s.set_id = c.set_id
JOIN parallel p ON
       p.parallel_name = 'Base'
    OR (s.set_name = 'Topps Chrome'   AND p.parallel_name IN ('Refractor','Gold Refractor','Orange Refractor'))
    OR (s.set_name = 'Prizm'          AND p.parallel_name IN ('Silver Prizm','Blue Prizm','Gold Prizm','Black Prizm'))
    OR (s.set_name = 'Topps Series 1' AND p.parallel_name IN ('Rainbow Foil','Gold Border'))
ORDER BY c.card_id, p.parallel_id;

-- Users (demo password for every seed account: 'password123')
INSERT INTO app_user (user_id, name, email, password_hash) VALUES
    (1, 'Casey Boudreau', 'casey@example.com',  crypt('password123', gen_salt('bf'))),
    (2, 'Curren Gentry',  'curren@example.com', crypt('password123', gen_salt('bf'))),
    (3, 'Tyler Woodburn', 'tyler@example.com',  crypt('password123', gen_salt('bf'))),
    (4, 'Demo Collector', 'demo@example.com',   crypt('password123', gen_salt('bf')));

INSERT INTO collection_card
    (collection_card_id, user_id, card_parallel_id, serial_number, card_condition, date_added, notes)
SELECT v.cc_id, v.user_id, cp.card_parallel_id, v.serial, v.cond, v.added::DATE, v.notes
FROM (VALUES
    ( 1, 2, 15, 'Silver Prizm',     NULL::INT, 'Mint',      '2026-01-14', 'Wemby rookie pulled from a blaster'),
    ( 2, 2, 15, 'Base',             NULL,      'Near Mint', '2026-01-14', NULL),
    ( 3, 2,  5, 'Gold Refractor',   27,        'Mint',      '2026-02-03', 'Corbin Carroll RC - hometown D-backs'),
    ( 4, 2, 23, 'Blue Prizm',       88,        'Near Mint', '2026-02-20', NULL),
    ( 5, 2, 10, 'Rainbow Foil',     NULL,      'Near Mint', '2026-03-01', NULL),
    ( 6, 2,  1, 'Refractor',        NULL,      'Gem Mint',  '2025-11-30', 'Sent to PSA'),
    ( 7, 1, 19, 'Base',             NULL,      'Near Mint', '2026-01-05', NULL),
    ( 8, 1, 19, 'Gold Prizm',       7,         'Mint',      '2026-04-12', 'Biggest hit of the year'),
    ( 9, 1, 21, 'Silver Prizm',     NULL,      'Excellent', '2025-12-22', 'Light corner wear'),
    (10, 1, 22, 'Base',             NULL,      'Near Mint', '2026-02-11', NULL),
    (11, 1, 20, 'Blue Prizm',       150,       'Mint',      '2026-03-15', NULL),
    (12, 1, 16, 'Base',             NULL,      'Very Good', '2025-10-02', 'From childhood binder'),
    (13, 3,  2, 'Orange Refractor', 3,         'Mint',      '2026-05-09', NULL),
    (14, 3,  8, 'Gold Border',      1999,      'Near Mint', '2026-05-09', NULL),
    (15, 3,  9, 'Base',             NULL,      'Mint',      '2026-04-01', 'Elly RC'),
    (16, 3, 13, 'Gold Refractor',   50,        'Gem Mint',  '2026-06-18', 'Last numbered copy, 50/50'),
    (17, 3,  3, 'Base',             NULL,      'Near Mint', '2026-01-25', NULL),
    (18, 3,  7, 'Base',             NULL,      'Near Mint', '2026-03-30', NULL),
    (19, 4, 15, 'Black Prizm',      1,         'Gem Mint',  '2026-07-04', 'One of one!'),
    (20, 4, 17, 'Silver Prizm',     NULL,      'Mint',      '2026-02-14', NULL),
    (21, 4, 18, 'Base',             NULL,      'Good',      '2025-09-09', NULL),
    (22, 4, 12, 'Refractor',        NULL,      'Mint',      '2026-08-01', NULL)
) AS v(cc_id, user_id, card_id, parallel_name, serial, cond, added, notes)
JOIN parallel p       ON p.parallel_name = v.parallel_name
JOIN card_parallel cp ON cp.card_id = v.card_id AND cp.parallel_id = p.parallel_id;

INSERT INTO grade (grade_id, collection_card_id, grading_company, grade_value, certification_number, grade_date) VALUES
    (1,  1, 'PSA', 10.0, '84512033',   '2026-03-10'),
    (2,  3, 'PSA',  9.0, '84512077',   '2026-04-02'),
    (3,  6, 'PSA', 10.0, '79900112',   '2026-01-20'),
    (4,  8, 'BGS',  9.5, '0012345678', '2026-06-01'),
    (5, 11, 'CGC',  9.5, '4100223344', '2026-05-20'),
    (6, 13, 'PSA',  8.0, '84519999',   '2026-07-01'),
    (7, 16, 'SGC', 10.0, '1234567',    '2026-08-15'),
    (8, 19, 'PSA', 10.0, '90011223',   '2026-09-01');

-- Reset identity sequences so new rows continue after the seeded IDs.
SELECT setval(pg_get_serial_sequence('app_user',        'user_id'),            (SELECT MAX(user_id)            FROM app_user));
SELECT setval(pg_get_serial_sequence('player',          'player_id'),          (SELECT MAX(player_id)          FROM player));
SELECT setval(pg_get_serial_sequence('team',            'team_id'),            (SELECT MAX(team_id)            FROM team));
SELECT setval(pg_get_serial_sequence('card_set',        'set_id'),             (SELECT MAX(set_id)             FROM card_set));
SELECT setval(pg_get_serial_sequence('card',            'card_id'),            (SELECT MAX(card_id)            FROM card));
SELECT setval(pg_get_serial_sequence('parallel',        'parallel_id'),        (SELECT MAX(parallel_id)        FROM parallel));
SELECT setval(pg_get_serial_sequence('card_parallel',   'card_parallel_id'),   (SELECT MAX(card_parallel_id)   FROM card_parallel));
SELECT setval(pg_get_serial_sequence('collection_card', 'collection_card_id'), (SELECT MAX(collection_card_id) FROM collection_card));
SELECT setval(pg_get_serial_sequence('grade',           'grade_id'),           (SELECT MAX(grade_id)           FROM grade));

SELECT 'app_user' AS table_name, COUNT(*) AS row_count FROM app_user
UNION ALL SELECT 'player',          COUNT(*) FROM player
UNION ALL SELECT 'team',            COUNT(*) FROM team
UNION ALL SELECT 'card_set',        COUNT(*) FROM card_set
UNION ALL SELECT 'card',            COUNT(*) FROM card
UNION ALL SELECT 'parallel',        COUNT(*) FROM parallel
UNION ALL SELECT 'card_parallel',   COUNT(*) FROM card_parallel
UNION ALL SELECT 'collection_card', COUNT(*) FROM collection_card
UNION ALL SELECT 'grade',           COUNT(*) FROM grade;
