"""Standard-format runner. The canonical, fully commented implementation is readable_strategy.py
(it writes results.json, daily_pnl.csv and frozen_rule.json). The earlier wrapper over
src/backtest_me.py (single 16:30 exit and per-tranche betas) is archived in judge/ for the audit trail.
Run:  .venv/bin/python strategies/month_end_fix/strategy.py
"""
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).with_name("readable_strategy.py")), run_name="__main__")
