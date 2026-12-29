"""Daily job: scrape, compare, queue proposals. It never writes to the CRM."""
import csv

from config import get_token
from crm import Crm
from matcher import build
from scraper import scrape
from store import Store

COLUMNS = ["name", "street", "city", "state", "zip", "care", "administrator", "phone", "url"]


def save_csv(locations, path):
    """Saves the scraped locations so a person can check them in Excel."""
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        out = csv.DictWriter(f, COLUMNS, extrasaction="ignore")
        out.writeheader()
        out.writerows({**loc, "care": "; ".join(loc["care"])} for loc in locations)


def run(store, crm):
    print("Reading the Bellhaven website...")
    locations, about, warnings = scrape()
    try:
        save_csv(locations, store.folder / "locations.csv")
        print(f"  {len(locations)} communities, saved to {store.folder / 'locations.csv'}")
    except PermissionError:
        print(f"  {len(locations)} communities. Close locations.csv in Excel to let it update.")
    print("Reading the CRM...")
    accounts, contacts = crm.accounts(), crm.contacts()
    print(f"  {len(accounts)} accounts, {len(contacts)} contacts")
    result = build(locations, about, accounts, contacts)
    added = store.sync(result["proposals"])
    pending = len(store.list("pending", "failed"))
    store.save_run({"locations": len(locations), "accounts": len(accounts), "matches": result["matches"],
                    "warnings": warnings, "added": added})
    for w in warnings:
        print("  Note:", w)
    print(f"{len(result['matches'])} already correct, {added} new proposals, {pending} waiting for review.")


if __name__ == "__main__":
    run(Store(), Crm(get_token()))
