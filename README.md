# TokenThrifter: Claude offer tracker

Checks public sources for Claude programs, credits and hackathons, and writes `report.html`.
No LLM and no API key, so running it uses none of your Claude usage. Needs Python 3.10+ only.

```powershell
python tracker.py --open
```

```powershell
python -m unittest
```

## Sources

| Source | What it gives you |
| --- | --- |
| Program and pricing pages on claude.com and anthropic.com | Flagged `UPDATED` when the text changes |
| claude.com and anthropic.com sitemaps | Recent announcements that mention offers |
| Devpost | Open and upcoming hackathons matching a Claude or Anthropic search. Devpost blocks automated visits to the event pages, so check each one for credits yourself |
| Hacker News | Recent posts, unverified (`Show HN` posts are skipped) |

`NEW` and `UPDATED` compare against your previous run, so the first run shows neither.
Results come from keyword matching: expect some noise, and read the official terms before relying on an offer.

To tune it, edit `PROGRAM_PAGES` and `OFFER_WORDS` at the top of `tracker.py`.
