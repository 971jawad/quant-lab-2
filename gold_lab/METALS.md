# Cross-market gold discovery

Run from gold_lab with Python, pandas, pyarrow, numpy, scikit-learn and curl. Retain ../data/external/DGS10.csv and DTWEXBGS.csv from Quant Lab 2. No broker connection.

    python get_metals.py /tmp/metals
    python metals.py /tmp/metals
    python components.py /tmp/metals
    python metals_check.py
    python memory.py

Inputs are third-party Hugging Face archives named in get_metals.py. OANDA-labelled one-minute bars for gold and silver are treated as UTC open stamps. Annual Ridge fits use 2018 through the previous year. 2021–25 evaluations reuse calendar years seen in earlier studies. The baseline predicts 10:00–15:00 New York returns from six o'clock momentum and two-hour volatility. Trade predicted direction over an 8 bp absolute forecast hurdle. Compare single additions and removals. Silver is the difference of matched morning returns. Daily FRED dollar index and ten-year yield changes are lagged four calendar days to reduce publication leakage. Historical vintages are unverified. London 08–11 and New York 08:30–10 use local daylight saving calendars. Sweep proxies require a fifteen-minute breach and close back inside a preceding 105-minute extreme.

Five US employment and inflation surprises use reported actual minus forecast on the archive's printed date, assuming customary 08:30 New York release before the 10:00 decision. Currency suffix K denotes thousands. Some timestamps are placeholders. This is exploratory, without guaranteed original forecasts or release times. Zero covers missing, unchanged, and post-March 2025 unavailable surprises. Calendar gaps and revised values can bias results.

Tests.csv compares 1242 common days including one- and five-minute delay with or without directional confirmation. Components.csv and breakouts.csv use 1186 days with complete minute paths, a retrospective availability restriction. Test time exits and 3R targets with 1.5 times the prior stop width, minimum 0.6%, stop first on ambiguous bars. Breakouts adapt the previous setup to 10:00 New York. Dollars use $10k constant notional, drawdown uses compounded daily closes. No leverage. Flat dates contribute zero. Paired intervals use 3000 circular 20-day block draws. No adjustment for model selection.

Tickmill-labelled September 2025 quotes are a separate sample. UTC+3 inferred by matching minute changes with gold bars. First quotes within five seconds of 10:00 and 15:00 New York sampled where a subsequent quote arrives 1–6 seconds later. Spread and absolute ask movement are execution diagnostics. Quoted prices do not establish fills or market impact. No automatic promotion. SQLite stores each unique evidence row, including failures.
