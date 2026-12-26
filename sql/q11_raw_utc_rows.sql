-- Q11: How many raw rows have timestamps stamped in UTC?
-- Portable relative path (works directly from project root; src/analytics_sql.py
-- resolves the path dynamically from src/config.py with zero Windows-specific paths).
SELECT
    COUNT(*) AS total_raw_rows,
    SUM(CASE WHEN ends_with(created_at, 'Z') THEN 1 ELSE 0 END) AS raw_rows_stamped_utc,
    SUM(CASE WHEN source_system = 'legacy_pos' THEN 1 ELSE 0 END) AS raw_rows_legacy_pos,
    SUM(CASE WHEN NOT ends_with(created_at, 'Z') THEN 1 ELSE 0 END) AS raw_rows_naive_ist
FROM read_csv(
    'data/raw/orders.csv',
    header = true,
    types = {'created_at': 'VARCHAR', 'source_system': 'VARCHAR'}
);
