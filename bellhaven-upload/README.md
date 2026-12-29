# Bellhaven CRM sync

Keeps CRM ownership links for Bellhaven Senior Living in step with its website. Python 3.11+, nothing to install.

    python app.py        # first run asks for the CRM token, runs a check, opens the review app
    python pipeline.py   # the daily check on its own
    python -m unittest   # tests, using a stand-in website and CRM

| File | Job |
|---|---|
| `scraper.py` | Reads every community from the website, and stops if the result looks incomplete |
| `crm.py` | CRM API client |
| `matcher.py` | Matching rules and proposals, with no network access |
| `store.py` | Proposals and decisions (SQLite) |
| `pipeline.py` | The daily check. Never writes to the CRM |
| `apply.py` | Writes one approved proposal, then reads it back to confirm |
| `app.py` | Review app at http://127.0.0.1:8000 |
| `schedule.md` | Cron and Windows Task Scheduler entries |

Each check also saves the scraped locations to `data/locations.csv`.

## Matching rules

1. **Address first.** Addresses are normalized (`W Main St` = `West Main Street`). Names change after a sale, buildings do not move.
2. **Name second**, and only in the same city. The same name in another city is a different facility.
3. **Several accounts at one address:** keep the one already under Bellhaven, then the one with revenue, a matching administrator, phone or name. Mark the others as duplicates.
4. **Wrong parent:** move the account, unless it has revenue and unpaid AR. Then create a new account and set `chow_current_account` on the old one.
5. **Under Bellhaven but not on the website:** if another operator has an active account at that address, link to it. Otherwise set Needs Review.
6. **Spelling variants** such as `Rehab and Nursing` and `Rehabilitation & Nursing` count as the same name and are left alone.

## Safe re-runs

Each proposal has a key built from the account and the exact change. A decided key is never queued again.
Before writing, `apply.py` re-reads the account and stops if it changed or if the billing rule now applies.
