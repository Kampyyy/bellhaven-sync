"""Stand-in website and CRM for tests, with the tricky cases seen in the exercise."""
import json
from html import escape
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

SITE = [  # name, street, city, state, zip, care, administrator
    ("Bellhaven of Owosso", "1120 W Main St", "Owosso", "MI", "48867", ["Assisted Living"], "Gloria Lambert"),
    ("Bellhaven of Kettering", "3313 Wilmington Pike", "Kettering", "OH", "45429", ["Short-Term Rehabilitation & Nursing"], "Priya Ashby"),
    ("Bellhaven of Tiffin", "45 St Lawrence Dr", "Tiffin", "OH", "44883", ["Short-Term Rehabilitation & Nursing"], "Walt Osei"),
    ("Bellhaven Crossings of Lima", "3115 N Cole St", "Lima", "OH", "45801", ["Assisted Living"], "Tricia Fitch"),
    ("Bellhaven at Union Square", "118 Union Square Dr", "New Albany", "OH", "43054", ["Assisted Living"], "Phil Holloway"),
    ("Amberly Manor", "4390 Darrow Rd", "Hudson", "OH", "44236", ["Assisted Living"], "Tom Trent"),
    ("Bellhaven of Chesterton", "1250 NW Franklin Street", "Chesterton", "IN", "46304", ["Short-Term Rehabilitation & Nursing"], "Karen Reyes"),
    ("Bellhaven of Maplewood", "210 Orchard Lane", "Maplewood", "OH", "44280", ["Assisted Living"], "Nadia Duval"),
    ("Bellhaven Shores of Erie", "4930 W Lake Rd", "Erie", "PA", "16505", ["Assisted Living", "Memory Support"], "Angela Quinn"),
    ("Bellhaven Meadows of Findlay", "1800 N Blanchard St", "Findlay", "OH", "45840", ["Assisted Living"], "Sam Pruitt"),
]
B, H, C, J, M = "BELL", "HARB", "CEDR", "JUNI", "MILL"
ACCOUNTS = [  # id, name, parent, street, city, state, zip, care, revenue, ar
    (B, "Bellhaven Senior Living (Parent Account)", None, "", "", "", "", "", 0, 0),
    (H, "Harborview Care Group (Parent Account)", None, "", "", "", "", "", 0, 0),
    (C, "Cedar Trail Communities (Parent Account)", None, "", "", "", "", "", 0, 0),
    (J, "Juniper Point Healthcare (Parent Account)", None, "", "", "", "", "", 0, 0),
    (M, "Millstone Health Partners (Parent Account)", None, "", "", "", "", "", 0, 0),
    ("OW1", "Bellhaven of Owosso", B, "1120 W Main St", "Owosso", "MI", "48867", "Assisted Living", 0, 0),
    ("OW2", "Bellhaven of Owosso", B, "1120 West Main Street", "Owosso", "MI", "48867", "Assisted Living", 0, 0),
    ("KE1", "Kettering Care Centre", H, "3313 Wilmington Pike", "Kettering", "OH", "45429", "Skilled Nursing", 0, 0),
    ("KE2", "Kettering Nursing & Rehabilitation", None, "3313 Wilmington Pike", "Kettering", "OH", "45429", "Skilled Nursing", 0, 0),
    ("KE3", "Kettering Senior Campus", C, "3313 Wilmington Pk", "Kettering", "OH", "45429", "Skilled Nursing", 0, 0),
    ("TIF", "Bellhaven of Tiffin", C, "45 St Lawrence Dr", "Tiffin", "OH", "44883", "Skilled Nursing", 84000, 12400),
    ("LIM", "Bellhaven Crossings of Lima", H, "3115 N Cole St", "Lima", "OH", "45801", "Assisted Living", 47000, 0),
    ("USQ", "Union Square Senior Living", J, "240 Market St", "New Albany", "OH", "43054", "Assisted Living", 0, 0),
    ("AMB", "Amberly Manor", J, "1 Pikes Peak Ave", "Colorado Springs", "CO", "80903", "Assisted Living", 0, 0),
    ("CHE", "Chesterton Senior Commons", B, "1250 Northwest Franklin St", "Chesterton", "IN", "46304", "Skilled Nursing", 0, 0),
    ("MAP", "Bellhaven of Maplewood", B, "210 Orchard Ln", "Maplewood", "OH", "44280", "Assisted Living", 0, 0),
    ("MA2", "Maplewood Senior Care Center", J, "431 Main St", "Maplewood", "OH", "44280", "Skilled Nursing", 0, 0),
    ("ER1", "Bellhaven Shores of Erie", B, "4930 W Lake Rd", "Erie", "PA", "16505", "Assisted Living", 0, 0),
    ("ER2", "Harborview Shores of Erie", H, "4930 West Lake Road", "Erie", "PA", "16505", "Assisted Living", 0, 0),
    ("FIN", "Bellhaven Meadows of Findlay", None, "1800 N Blanchard St", "Findlay", "OH", "45840", "Assisted Living", 22000, 0),
    ("SAN", "Bellhaven of Sandusky", B, "2715 Columbus Ave", "Sandusky", "OH", "44870", "Skilled Nursing", 130000, 5200),
    ("SA2", "Millstone Care of Sandusky", M, "2715 Columbus Ave", "Sandusky", "OH", "44870", "Skilled Nursing", 0, 0),
    ("COL", "Bellhaven of Coldwater", B, "90 N Michigan Ave", "Coldwater", "MI", "49036", "Assisted Living", 0, 0),
]
KEYS = ["id", "name", "parent_id", "billing_street", "billing_city", "billing_state", "billing_zip", "care_type",
        "lifetime_revenue", "outstanding_ar"]


def slug(name):
    return name.lower().replace(" ", "-")


def fresh():
    return {a[0]: {**dict(zip(KEYS, a)), "status": "Active", "note": None, "phone": "", "chow_current_account": None,
                   "duplicate_of_account": None} for a in ACCOUNTS}


class Handler(BaseHTTPRequestHandler):
    db, writes, fail_patch, listed, id_key = {}, [], False, 9, "id"

    def label(self, row):
        return {(self.id_key if k == "id" else k): v for k, v in row.items()}

    def send(self, body, code=200, kind="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        page = int(q.get("page", 1))
        if url.path.startswith("/api/v1/"):
            if self.headers.get("Authorization") != "Bearer test":
                return self.send("{}", 401)
            part = url.path.split("/")[3:]
            if part[0] == "contacts":
                rows = [{"contact_id" if self.id_key != "id" else "id": "c1", "account_id": "OW1", "name": "Gloria Lambert", "title": "Administrator"}]
            elif len(part) == 2:
                return self.send(json.dumps(self.label(self.db[part[1]])))
            else:
                rows = [self.label(r) for r in self.db.values()]
            return self.send(json.dumps({"total": len(rows), "items": rows[(page - 1) * 10:page * 10]}))
        nav = "<a href='/'>Home</a><a href='/communities'>All</a><a href='/about'>About</a>"
        if url.path == "/":
            body = "<h1>Hi</h1><p>we proudly serve 10 communities</p><a href='/communities/bellhaven-meadows-of-findlay'>New</a>"
        elif url.path == "/about":
            body = "<p>we welcomed the Harborview Care Group family, and select communities from Cedar Trail.</p>"
        elif url.path == "/communities":
            rows = SITE[:9][(page - 1) * 5:page * 5]   # Findlay is left out of the directory on purpose
            body = f"<p>Page {page} of 2 · {self.listed} communities listed</p>" + "".join(
                f"<h3><a href='/communities/{slug(s[0])}'>{escape(s[0])}</a></h3>" for s in rows)
            body += "<a href='/communities?page=2'>Next</a>" if page == 1 else ""
        else:
            s = next(s for s in SITE if slug(s[0]) == url.path.split("/")[-1])
            body = (f"<h1>{escape(s[0])}</h1><dl><dt>Address</dt><dd>{s[1]}<br>{s[2]}, {s[3]} {s[4]}</dd><dt>Care Offerings</dt><dd>"
                    + "".join(f"<span>{escape(c)}</span>" for c in s[5])
                    + f"</dd><dt>Administrator</dt><dd>{s[6]}</dd><dt>Phone</dt><dd>(555) 000-0000</dd></dl>")
        self.send(f"<html><body>{nav}{body}</body></html>", kind="text/html")

    def body(self):
        return json.loads(self.rfile.read(int(self.headers["Content-Length"])))

    def do_POST(self):
        row = {**{k: None for k in next(iter(self.db.values()))}, **self.body(), "id": f"NEW{len(self.db)}"}
        self.db[row["id"]] = row
        self.writes.append(("POST", row["id"]))
        self.send(json.dumps(self.label(row)), 201)

    def do_PATCH(self):
        if Handler.fail_patch:
            return self.send('{"detail":"boom"}', 500)
        key = self.path.split("/")[-1]
        self.db[key].update(self.body())
        self.writes.append(("PATCH", key))
        self.send(json.dumps(self.label(self.db[key])))

    def log_message(self, *a):
        pass
