"""Writes one approved proposal to the CRM. This is the only file that starts a write."""
from crm import CrmError
from matcher import billing_hold, same_address
from store import now


def approve(store, crm, key):
    p = store.get(key)
    if not p or p["status"] not in ("pending", "failed"):
        return   # already decided, for example after a double click
    try:
        _apply(store, crm, p)
        store.set(key, status="applied", decided_at=now(), message="Written to the CRM and checked.")
    except CrmError as e:
        store.set(key, status="failed", decided_at=now(), message=str(e))


def _apply(store, crm, p):
    changes, new_id = dict(p["changes"]), p["new_id"]

    if p["account_id"]:
        live = crm.account(p["account_id"])
        done = not p["create"] and all(str(live[k]) == str(v) for k, v in changes.items())
        if done:
            return
        moved = {k: live[k] for k, v in p["before"].items() if str(live[k]) != str(v)}
        if moved and not (p["link_old"] and new_id and live["chow"] == new_id):
            raise CrmError(f"The account changed since this was proposed ({moved}). Run the check again.")
        if "parent_id" in changes and billing_hold(live):
            raise CrmError("This account now has revenue and unpaid AR, so the billing SOP blocks a direct move. Run the check again.")

    if p["create"]:
        if not new_id:
            twin = [a for a in crm.accounts() if a["parent_id"] == p["create"]["parent_id"]
                    and not a["dup"] and same_address(a, p["create"])]
            if twin:
                raise CrmError(f"{twin[0]['name']} ({twin[0]['id']}) already exists at this address. Run the check again.")
            new_id = crm.create(p["create"])
            store.set(p["key"], new_id=new_id)   # saved first, so a retry cannot create it twice
        crm.verify(new_id, p["create"])
        if p["link_old"]:
            changes = {"chow": new_id}

    if p["account_id"]:
        crm.update(p["account_id"], changes)


def reject(store, key):
    p = store.get(key)
    if p and p["status"] in ("pending", "failed") and not p["new_id"]:
        store.set(key, status="rejected", decided_at=now(), message="")


def reopen(store, key):
    p = store.get(key)
    if p and p["status"] == "rejected":
        store.set(key, status="pending", decided_at=None, message="")
