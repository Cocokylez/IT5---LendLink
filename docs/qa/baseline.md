# QA Baseline
- Date/time: 2026-12-11; enter the actual time you ran the checks.
- Commit: e63d833
- Python: 3.15.1
- MySQL: 8.4.3
- pip check: No broken requirements found.
- App startup: Reported successful; browser checks not yet recorded.
- Database: Local MySQL has no lendlink database (ERROR 1049). Alembic revision unavailable.
- Tests: 602 passed, 3 subtests passed in 173.42s (0:02:53)

## Test output
602 passed, 3 subtests passed in 173.42s (0:02:53)

## Environment notes
The lendlink database was absent. No database was created, imported, or migrated. The three u markers in the pytest progress output have not been explained.
