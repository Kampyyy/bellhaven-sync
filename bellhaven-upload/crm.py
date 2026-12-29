"""Small client for the CRM API."""
import json
import time
import urllib.error
import urllib.request
from urllib.parse import urlencode

from config import BASE

# Our name for each field -> names the API might use. The API docs do not list
# field names, so they are looked up on the first real record.
ALIASES = {
    "id": ["id", "account_id", "sf_id", "record_id"],
    "name": ["name", "account_name", "facility_name"],
    "parent_id": ["parent_id", "parent_account_id", "parent_account"],
    "status": ["status", "account_status"],
    "note": ["note", "notes"],
    "care": ["care_type", "type", "care_types", "facility_type", "care_offerings"],
    "phone": ["phone", "phone_number", "billing_phone", "main_phone"],
    "street": ["billing_street", "street", "address", "address_street", "billing_address", "shipping_street"],
    "city": ["billing_city", "city"],
    "state": ["billing_state", "state"],
    "zip": ["billing_zip", "zip", "billing_postal_code", "postal_code", "zip_code"],
    "revenue": ["lifetime_revenue"],
    "ar": ["outstanding_ar"],
    "chow": ["chow_current_account"],
    "dup": ["duplicate_of_account"],
}


CONTACT_IDS = ["id", "contact_id", "record_id"]


class CrmError(Exception):
    pass


def pick(record, names):
    """The first of these field names that the record has, or None."""
    return next((n for n in names if n in record), None)


class Crm:
    def __init__(self, token):
        self.token = token
        self.fields = {}

    def _call(self, method, path, params=None, body=None):
        url = f"{BASE}/api/v1{path}" + ("?" + urlencode(params) if params else "")
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json", "User-Agent": "bellhaven-sync/1.0"})
        tries = 3 if method == "GET" else 1   # never auto-repeat a write
        for attempt in range(tries):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.loads(r.read() or b"{}")
            except urllib.error.HTTPError as e:
                if e.code >= 500 and attempt < tries - 1:
                    time.sleep(1 + attempt)
                    continue
                raise CrmError(f"{method} {path} failed: HTTP {e.code} {e.read().decode('utf-8', 'replace')[:400]}")
            except OSError as e:
                if attempt < tries - 1:
                    time.sleep(1 + attempt)
                    continue
                raise CrmError(f"{method} {path} failed: {e}")

    def _all(self, path, ids):
        rows, page, id_key = {}, 1, None
        while True:
            data = self._call("GET", path, {"page": page, "page_size": 50})
            lists = [data] if isinstance(data, list) else [v for v in data.values() if isinstance(v, list)]
            batch = next((v for v in lists if v and isinstance(v[0], dict)), [])
            if not batch and page == 1:
                shape = sorted(data) if isinstance(data, dict) else "an empty list"
                raise CrmError(f"{path} returned no records. The reply contained: {shape}")
            if batch and not id_key:
                id_key = pick(batch[0], ids)
                if not id_key:
                    raise CrmError(f"Could not tell which field is the ID in {path}. Field names: {sorted(batch[0])}")
            new = [r for r in batch if r[id_key] not in rows]
            if not new:
                return list(rows.values())
            rows.update((r[id_key], r) for r in new)
            page += 1

    def _unwrap(self, data):
        """Some APIs put the record inside a wrapper such as {"account": {...}}."""
        key = self.fields["id"]
        if key in data:
            return data
        return next((v for v in data.values() if isinstance(v, dict) and key in v), data)

    def _learn_fields(self, rows):
        keys = set().union(*(r.keys() for r in rows)) if rows else set()
        self.fields = {ours: next((n for n in names if n in keys), None) for ours, names in ALIASES.items()}
        missing = [k for k, v in self.fields.items() if v is None]
        if missing:
            raise CrmError(f"Could not find CRM fields for {missing}. The API returned: {sorted(keys)}. "
                           "Add the right name to ALIASES in crm.py.")

    def _clean(self, raw):
        a = {ours: raw.get(theirs) for ours, theirs in self.fields.items()}
        for k in ("revenue", "ar"):
            a[k] = float(str(a[k] or 0).replace("$", "").replace(",", ""))
        for k in a:
            if a[k] is None:
                a[k] = ""
        return a

    def _raw(self, changes):
        return {self.fields[k]: v for k, v in changes.items()}

    def accounts(self):
        rows = self._all("/accounts", ALIASES["id"])
        self._learn_fields(rows)
        return [self._clean(r) for r in rows]

    def contacts(self):
        out = []
        for c in self._all("/contacts", CONTACT_IDS):
            name = c.get("name") or c.get("contact_name") or c.get("full_name") or f"{c.get('first_name') or ''} {c.get('last_name') or ''}"
            out.append({"account_id": c.get("account_id") or c.get("account"), "name": name.strip(), "title": c.get("title") or ""})
        return out

    def account(self, account_id):
        if not self.fields:
            self.accounts()
        return self._clean(self._unwrap(self._call("GET", f"/accounts/{account_id}")))

    def update(self, account_id, changes):
        self._call("PATCH", f"/accounts/{account_id}", body=self._raw(changes))
        self._verify(account_id, changes)

    def create(self, values):
        """Returns the new id. The caller stores it, then calls verify()."""
        if not self.fields:
            self.accounts()
        new_id = self._unwrap(self._call("POST", "/accounts", body=self._raw(values))).get(self.fields["id"])
        if not new_id:
            raise CrmError("The CRM did not return an id for the new account. Check the CRM before trying again.")
        return new_id

    def _verify(self, account_id, expected):
        now = self.account(account_id)
        wrong = {k: now[k] for k, v in expected.items() if str(now[k]) != str(v)}
        if wrong:
            raise CrmError(f"The CRM accepted the change but {account_id} now shows {wrong}, expected {expected}.")

    verify = _verify
