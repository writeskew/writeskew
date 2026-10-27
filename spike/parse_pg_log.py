"""Per-burst timing from the PostgreSQL statement log.

Needs: log_min_duration_statement = 0 and log_line_prefix = '%m [%p] '.
Usage: python spike/parse_pg_log.py /path/to/postgres.log
Assumes one gate run (2 baselines + bursts) in the log. Shows, per burst, how many
book reads happened before the first order commit: that count is the oversell.
"""
import re, sys
from datetime import datetime
pat = re.compile(r"^(\S+ \S+) \S+ \[(\d+)\] LOG:  duration: [\d.]+ ms  (?:statement|execute [^:]*): (.*)$")
segs, cur = [], None
for line in open(sys.argv[1]):
    m = pat.match(line.rstrip())
    if not m: continue
    t = datetime.strptime(m[1], "%Y-%m-%d %H:%M:%S.%f"); pid = m[2]; sql = m[3]
    if sql.startswith("TRUNCATE orders"):
        cur = []; segs.append(cur); continue
    if cur is not None: cur.append((t, pid, sql))
# 2 serial baselines + 10 bursts => segments 3..12 are bursts
for i, seg in enumerate(segs[2:], 1):
    if not seg: continue
    t0 = seg[0][0]
    ms = lambda t: (t - t0).total_seconds() * 1000
    reads = [(ms(t), p) for t, p, s in seg if s.startswith("SELECT books")]
    inserts = {p for t, p, s in seg if s.startswith("INSERT INTO orders")}
    commits = [ms(t) for t, p, s in seg if s == "COMMIT" and p in inserts]
    first_commit = min(commits) if commits else None
    users = [ms(t) for t, p, s in seg if s.startswith("SELECT users")]
    before = sum(1 for r, p in reads if first_commit is None or r < first_commit)
    print(f"burst {i:02d}: user-reads span {min(users):6.2f}-{max(users):6.2f} ms | book-reads {min(r for r,_ in reads):6.2f}-{max(r for r,_ in reads):6.2f} ms | first order commit {first_commit:6.2f} ms | reads before it {before:2d} | orders {len(inserts)}")
