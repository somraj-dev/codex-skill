# trader-journal — Persistent Trading Journal & Performance

Zero-dependency Python 3.8+ trading journal for **US** and **NSE India** strategies.

## CLI Examples
```powershell
python trader-journal/journal.py sync
python trader-journal/journal.py record RELIANCE --market nse --stage outcome --strategy orb --qty 10 --entry-price 2950 --exit-price 3010 --risk-usd 200 --commission 40
python trader-journal/journal.py performance --market all --json
```
