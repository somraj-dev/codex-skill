#!/usr/bin/env python3
"""Market Intelligence Facade for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
"""

from alert_manager import AlertManager
from market_monitor import MarketMonitor


class MarketIntelligenceService(object):
    """Unified interface for monitoring, event detection, and alert management."""

    def __init__(self, base_dir="trader"):
        self.base_dir = base_dir
        self.monitor = MarketMonitor(base_dir=base_dir)
        self.alerts = AlertManager(base_dir=base_dir)

    def get_status(self):
        return {
            "monitor": self.monitor.status(),
            "recent_alerts": self.alerts.list_alerts(limit=10),
            "config": self.alerts.get_config(),
        }

    def scan_events(self, symbols=None, offline_bars_map=None):
        return self.monitor.run_once(symbols=symbols, offline_bars_map=offline_bars_map)
