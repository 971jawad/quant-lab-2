# XAUUSD cost and risk replay

Run from gold_lab with the pinned Gold Lab archive. Example with extra one-way costs and custom positive stop multipliers and target multiples

    SCALES="0.75 1.25" TARGETS="1.25 2.5" python risk_grid.py /tmp/gold.parquet 0.7 2.2
    python memory.py

Use a separate output copy before rerunning. The supplied archive includes the cached trade and reference CSVs needed by the script. The root README describes sourcing the external parquet. ML reproduces the annual anchored high filter. The other three rules buy at the vendor's 15:00 open every eligible day, after a bullish eight-bar breakout, or after that breakout with positive 16-bar momentum. No fresh entries during the 1800-bar recovery after long gaps for the session rules.

1R is entry minus initial stop before costs. Base distance is twice mean high-low over 20 completed bars, floored at 0.4% of previous close (0.5% for ML). Multiply by scale. Static holds to time or stop. Fixed targets exit at the first stop or target touch, adverse touch first if ambiguous. BE and trailing variants lock the reference 4 bp per-side fees after reaching 1R and apply amendments from the next bar. Trail distance is in R. Exit at six hours or 21:30 vendor time for ML. A missing bar exits at the next available open. Returns attributed to entry day. Gap fills at open. Keep price paths fixed across fees to isolate costs. Net = gross minus side_bp times (2 + gross) / 10000. Break-even is zero arithmetic P&L for equal $10k notional. No additional slippage or market impact. Mean R is per trade, daily dollars include all 1268 observed days. Values below 1e-12 in absolute net return count as zero. CAGR compounds daily returns. Results are exploratory, reusing 2021–25.
