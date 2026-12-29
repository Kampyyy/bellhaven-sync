"""Compares website locations with CRM accounts and proposes changes.

Pure logic: nothing here touches the network, so it is easy to test.

The rules in short:
  1. Address is identity. Names change after a sale, buildings do not move.
  2. Same name in a different place is a different facility.
  3. An account with revenue AND unpaid AR never changes parent (billing SOP).
"""
import hashlib
import json
import re

from config import OPERATOR

STREET = {"street": "st", "saint": "st", "drive": "dr", "road": "rd", "avenue": "ave", "lane": "ln", "pike": "pk",
          "boulevard": "blvd", "court": "ct", "place": "pl", "parkway": "pkwy", "highway": "hwy", "circle": "cir",
          "north": "n", "south": "s", "east": "e", "west": "w", "northwest": "nw", "northeast": "ne",
          "southwest": "sw", "southeast": "se"}
NAME = {"rehab": "rehabilitation", "centre": "center", "healthcare": "health care"}
FILLER = {"the", "of", "at", "and"}
CARE = {"Assisted Living": "Assisted Living", "Memory Support": "Memory Care",
        "Short-Term Rehabilitation & Nursing": "Skilled Nursing"}


def words(s):
    return re.sub(r"[^a-z0-9 ]", " ", str(s).lower().replace("&", " and ")).split()


def norm_street(s):
    return " ".join(STREET.get(w, w) for w in words(s))


def norm_name(s):
    return " ".join(NAME.get(w, w) for w in words(s) if w not in FILLER)


def same_city(a, b):
    return words(a["city"]) == words(b["city"]) and a["state"].upper() == b["state"].upper()


def same_address(a, b):
    near = str(a["zip"])[:5] == str(b["zip"])[:5] or same_city(a, b)
    return bool(norm_street(a["street"])) and near and norm_street(a["street"]) == norm_street(b["street"])


def billing_hold(a):
    return a["revenue"] > 0 and a["ar"] > 0


def digits(s):
    return re.sub(r"\D", "", str(s))


def money(a):
    return f"lifetime revenue ${a['revenue']:,.0f}, outstanding AR ${a['ar']:,.0f}"


def add_note(account, text):
    return f"{account['note']} | {text}" if account["note"] else text


def build(locations, about, accounts, contacts):
    """Returns {"proposals": [...], "matches": [...]}."""
    by_id = {a["id"]: a for a in accounts}
    parent_ids = {a["parent_id"] for a in accounts if a["parent_id"]}

    def is_parent(a):
        return a["id"] in parent_ids or "(parent account)" in a["name"].lower()

    def plain(a):
        return a["name"].replace("(Parent Account)", "").strip()

    def parent_name(a):
        p = by_id.get(a["parent_id"])
        return plain(p) if p else "no parent"

    home = [a for a in accounts if is_parent(a) and norm_name(plain(a)) == norm_name(OPERATOR)]
    if len(home) != 1:
        raise RuntimeError(f"Expected one {OPERATOR} parent account, found {len(home)}. Stopping.")
    home = home[0]

    # Accounts already linked onward (duplicate or change of ownership) are settled.
    facilities = [a for a in accounts if not is_parent(a) and not a["dup"] and not a["chow"]]
    people = {}
    for c in contacts:
        people.setdefault(c["account_id"], []).append(c)

    def knows_admin(a, loc):
        return bool(loc["administrator"]) and any(
            words(c["name"]) == words(loc["administrator"]) for c in people.get(a["id"], []))

    def strength(a, loc):
        """Sort key for picking which of several same-address accounts to keep."""
        strong = (a["parent_id"] == home["id"], billing_hold(a), a["revenue"], knows_admin(a, loc),
                  digits(a["phone"]) == digits(loc["phone"]), norm_name(a["name"]) == norm_name(loc["name"]),
                  len(people.get(a["id"], [])))
        weak = (bool(a["parent_id"]) and parent_name(a).lower() in about.lower(),
                a["street"].lower() == loc["street"].lower())
        return strong, weak, a["id"]

    proposals, matches, claimed = [], [], set()

    def propose(kind, subject, title, confidence, evidence, account=None, changes=None, create=None,
                link_old=False, target=None):
        changes = changes or {}
        # The key ignores the note text, so rewording a note never reopens a decision.
        facts = [kind, subject, {k: v for k, v in changes.items() if k != "note"}, create]
        proposals.append({
            "key": hashlib.sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()[:16],
            "kind": kind, "title": title, "confidence": confidence, "evidence": evidence,
            "account_id": account["id"] if account else None,
            "before": {k: account[k] for k in changes} if account else {},
            "changes": changes, "create": create, "link_old": link_old,
            "names": {i: by_id[i]["name"] for i in (changes.get("parent_id"), changes.get("dup"), changes.get("chow"),
                      (create or {}).get("parent_id"), account["parent_id"] if account else None) if i in by_id},
            "target": target})

    def new_account(loc):
        care = [CARE.get(c, c) for c in loc["care"]]
        return {"name": loc["name"], "parent_id": home["id"], "status": "Active", "care": care[0] if care else "",
                "phone": loc["phone"], "street": loc["street"], "city": loc["city"], "state": loc["state"],
                "zip": loc["zip"]}

    def retire(a, keeper, why, confidence):
        """Links an extra record for the same building to the record we keep."""
        ev = why + [f"Extra record: {a['name']}, {a['street']}, {a['city']} (parent: {parent_name(a)}, {money(a)}).",
                    f"Record to keep: {keeper['name']}, {keeper['street']}, {keeper['city']} (parent: {parent_name(keeper)})."]
        if billing_hold(a) and a["parent_id"] != keeper["parent_id"]:
            propose("ownership link", a["id"], f"Link {a['name']} to {keeper['name']}", confidence,
                    ev + ["Billing SOP: revenue and unpaid AR, so the old account is left as it is. An account for this "
                          "building already exists under the other parent, so a new one is not needed."],
                    a, {"chow": keeper["id"]}, target=keeper["id"])
        else:
            propose("duplicate", a["id"], f"Mark {a['name']} as a duplicate of {keeper['name']}", confidence, ev, a,
                    {"dup": keeper["id"], "status": "Inactive",
                     "note": add_note(a, f"Duplicate: same address as {keeper['name']} ({keeper['id']}).")},
                    target=keeper["id"])

    for loc in locations:
        where = f"Website: {loc['name']}, {loc['street']}, {loc['city']}, {loc['state']} {loc['zip']} ({', '.join(loc['care'])})."
        found = [a for a in facilities if a["id"] not in claimed and same_address(a, loc)]
        by_address = bool(found)
        if not found:
            found = [a for a in facilities if a["id"] not in claimed and same_city(a, loc)
                     and norm_name(a["name"]) == norm_name(loc["name"])]

        if not found:
            ev = [where, "No CRM account has this address, and none has this name in this city."]
            near = [a for a in facilities if not same_address(a, loc) and
                    (norm_name(a["name"]) == norm_name(loc["name"]) or same_city(a, loc))]
            for a in near:
                ev.append(f"Checked and ruled out: {a['name']}, {a['street']}, {a['city']}, {a['state']} "
                          f"(parent: {parent_name(a)}). Different address, so a different facility.")
            propose("new account", loc["slug"], f"Create {loc['name']}", "Medium" if near else "High", ev,
                    create=new_account(loc))
            continue

        found.sort(key=lambda a: strength(a, loc), reverse=True)
        keep, extras = found[0], found[1:]
        claimed.update(a["id"] for a in found)
        tie = bool(extras) and strength(keep, loc)[0] == strength(extras[0], loc)[0]
        confidence = "Low" if tie else "High" if by_address else "Medium"

        ev = [where, f"CRM: {keep['name']}, {keep['street']}, {keep['city']}, {keep['state']} {keep['zip']} "
                     f"(parent: {parent_name(keep)}).",
              "The addresses match." if by_address else "Same name and city, but the street address differs."]
        if knows_admin(keep, loc):
            ev.append(f"The website administrator, {loc['administrator']}, is a contact on this account.")
        if tie:
            ev.append("Judgment call: several records share this address and none has revenue, contacts or a Bellhaven "
                      "parent to set it apart. Picked by whether Bellhaven's About page names its parent, then by exact "
                      "address spelling.")

        wrong_parent = keep["parent_id"] != home["id"]
        if wrong_parent and billing_hold(keep):
            propose("ownership change", keep["id"], f"Create a Bellhaven account for {loc['name']} and link the old one",
                    confidence, ev + [f"The parent should be Bellhaven, but the account has {money(keep)}.",
                                      "Billing SOP: leave the old account as it is, create a new one, and link them."],
                    keep, {"chow": ""}, create=new_account(loc), link_old=True)
        else:
            fix = {}
            if wrong_parent:
                fix["parent_id"] = home["id"]
                ev.append(f"The parent should be Bellhaven. The account has {money(keep)}, so the billing SOP allows a direct move.")
            if norm_name(keep["name"]) != norm_name(loc["name"]):
                fix["name"] = loc["name"]
                ev.append("The CRM name is out of date.")
            if not by_address:
                fix.update({k: loc[k] for k in ("street", "zip")})
            care = [CARE.get(c, c) for c in loc["care"]]
            if care and keep["care"] not in care:
                fix["care"] = care[0]
                ev.append(f"The CRM care type is {keep['care'] or 'blank'}.")
            if keep["status"] != "Active":
                fix["status"] = "Active"
                ev.append(f"The website lists it, but the CRM status is {keep['status']}.")
            if fix:
                propose("fix", keep["id"], f"Update {keep['name']}", confidence, ev, keep, fix)
            else:
                matches.append({"location": loc["name"], "account": keep["name"], "account_id": keep["id"]})
        for a in extras:
            retire(a, keep, ["Both records have the same address."], confidence)

    # Accounts under Bellhaven that the website no longer lists.
    for a in facilities:
        if a["parent_id"] != home["id"] or a["id"] in claimed or a["status"] == "Inactive":
            continue
        gone = "Not on the Bellhaven website (directory, homepage and community pages were all checked)."
        successor = [b for b in facilities if b["id"] != a["id"] and b["parent_id"] and b["parent_id"] != home["id"]
                     and b["status"] == "Active" and same_address(a, b)]
        if len(successor) == 1:
            retire(a, successor[0], [gone, "Another operator has an active account at the same address."], "High")
        elif a["status"] != "Needs Review":
            propose("no longer listed", a["id"], f"Flag {a['name']} for review", "Medium",
                    [gone, f"CRM: {a['name']}, {a['street']}, {a['city']}, {a['state']} ({money(a)}).",
                     "No other operator has an account at this address, so the new owner is unknown. "
                     "The parent stays until someone confirms what happened."],
                    a, {"status": "Needs Review",
                        "note": add_note(a, "No longer listed on the Bellhaven website. Confirm whether it was sold or closed.")})
    return {"proposals": proposals, "matches": matches}
