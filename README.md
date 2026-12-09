# Milton A fixtures calendar

A calendar feed of Milton A's fixtures that rebuilds itself from
[FA Full-Time](https://fulltime.thefa.com/displayTeam.html?id=695509665) every day.

**Subscribe:** `webcal://bizley92.github.io/milton-a-calendar/fixtures.ics`

On iPhone: Settings → Calendar → Accounts → Add Account → Other → Add Subscribed Calendar,
paste the link, then turn **Remove Alerts** off so the reminders come through.

GitHub Pages must be set to deploy from the `main` branch, `/docs` folder.

## What's in each event

- Title with opponent, home/away, competition (for cups) and kick-off time
- Starts at the meet-up time (1 hour before kick-off), ends 2 hours after kick-off
- Location as ground name and full address, with a map pin so it opens in Maps
- Pitch number in the notes
- Alerts the day before and 1 hour before the meet-up

## How it updates

`.github/workflows/update-calendar.yml` runs every morning (and on demand from the
Actions tab → *Update fixtures calendar* → *Run workflow*). In a headless browser it reads Milton A's
fixtures from two Full-Time pages, combines them, and merges the result with `docs/fixtures.json`:

1. the [team page for this season's division](https://fulltime.thefa.com/displayTeam.html?divisionseason=294450662&teamID=695509665) (Upcoming Fixtures, including cup ties)
2. the [league fixture list](https://fulltime.thefa.com/fixtures.html?league=7984801)

Each season the team page's `divisionseason` number changes: update `TEAM_URL` at the top of
`build_calendar.py` in August.

- moved games keep the same event, so they move in your calendar rather than duplicating
- new fixtures (e.g. the next cup round) are added
- games withdrawn from Full-Time are removed
- games already played stay in the calendar

If Full-Time can't be read, or a run would remove more than 3 upcoming games at once (a sign of a misread),
it fails without touching the calendar and GitHub emails you.

## Settings

- Meet-up time, event length and alerts: constants at the top of `build_calendar.py`
- Ground addresses and map pins: `venues.json` (key is the Full-Time venue name in capitals,
  without the pitch number). Grounds that aren't listed show the Full-Time name with no map pin;
  the run log lists them.

## Bins calendar

The Greater Cambridge bin collection feed has no alerts, and iPhone Calendar won't let you add
alerts to a subscribed calendar. `build_bins.py` re-publishes that feed with an alert at 7pm the
evening before each collection.

**Subscribe:** `webcal://bizley92.github.io/milton-a-calendar/bins.ics` (turn **Remove Alerts** off,
as above, and unsubscribe from the council's own link so collections don't show twice)

- The council's feed URL contains the property's UPRN, so it lives in the `BIN_FEED_URL` repository
  secret (Settings → Secrets and variables → Actions), not in this public repo.
- Each event keeps only the date and bin type: no address or council IDs are published.
- `.github/workflows/update-bins.yml` runs every morning, on demand (Actions → *Update bins calendar*
  → *Run workflow*), and whenever the script changes. If the feed can't be read or comes back empty,
  it fails without touching `docs/bins.ics`.
- Alert time and wording: constants at the top of `build_bins.py`.

## Run locally

```sh
pip install -r requirements.txt
python -m playwright install chromium
python build_calendar.py                    # fetch from Full-Time
python build_calendar.py --from-text FILE   # or parse a pasted Upcoming Fixtures list
```
