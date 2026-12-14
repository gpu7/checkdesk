"""Data-driven blocks for the national "Where to buy a money order" guide (standard library only).

Tokens in a page body, replaced at build time:

  <!--mohub {"block": "states"} -->   per-state tables of cities whose money-order page is indexable
  <!--mohub {"stat": "<name>"} -->    one number or date computed from the public location rows

A city is linked only if (1) its /<city>/money-orders/ page exists and build.py does not noindex it
(thin_usps_subpage, NOINDEX_MAX_OFFICES), and (2) it meets the publish rule: at least 2 brands or at least
5 listed money-order locations. The evenings-and-weekends page is linked only if it exists and is not noindexed.
Counts use the same public rows that directory.py shows on the city pages. Nothing here is estimated.
"""
import calendar, html, json, re

BRAND_LABEL = {"usps": ("Post Office", "Post Offices"), "walmart": ("Walmart", "Walmart"),
               "king_soopers": ("King Soopers", "King Soopers")}
MIN_BRANDS, MIN_LOCATIONS = 2, 5
esc = lambda s: html.escape(s or "", quote=True)


def _date(iso):
    y, m, d = (int(p) for p in iso.split("-"))
    return f"{calendar.month_abbr[m]} {d}, {y}"


class Hub:
    def __init__(self, directory, stategraph, pages_dir, repo_root, thin):
        self.D, self.G, self.pages, self.thin = directory, stategraph, pages_dir, thin
        self.cities = {}
        for c in sorted(p.stem for p in (repo_root / "data" / "locations").glob("*.csv")):
            rows = directory.select(c, "money_orders")
            if rows:
                self.cities[c] = rows
        allrows = [r for rows in self.cities.values() for r in rows]
        usps = [r for r in allrows if r["brand"] == "usps"]
        sun_open = [r for r in usps if r["hours_sun"] not in ("", "closed")]
        dates = sorted(r["last_verified"] for r in allrows)
        self.linked = self._linked()
        self.stats = {
            "mo_total": len(allrows), "mo_cities": len(self.cities),
            "usps_total": len(usps), "usps_sun_open": len(sun_open), "usps_sun_closed": len(usps) - len(sun_open),
            "walmart_total": sum(r["brand"] == "walmart" for r in allrows),
            "ks_total": sum(r["brand"] == "king_soopers" for r in allrows),
            "store_sun_total": sum(r["brand"] != "usps" and r["hours_sun"] not in ("", "closed") for r in allrows),
            "store_total": sum(r["brand"] != "usps" for r in allrows),
            "evenings": sum(r["open_after_1700_weekday"] == "true" for r in allrows),
            "weekends": sum(r["open_weekends"] == "true" for r in allrows),
            "hub_cities": sum(len(v) for v in self.linked.values()), "hub_states": len(self.linked),
            "verified_range": f"{_date(dates[0])} to {_date(dates[-1])}", "verified_min": _date(dates[0]),
            "verified_max": _date(dates[-1]),
        }

    def _page_ok(self, city, sub):
        return (self.pages / city / f"{sub}.html").is_file() and not self.thin(f"{city}/{sub}/")

    def _linked(self):
        out = {}
        for state_id, cities in self.G.by_state.items():
            keep = []
            for c in cities:
                rows = self.cities.get(c["slug"])
                if not rows or not self._page_ok(c["slug"], "money-orders"):
                    continue
                brands = {r["brand"] for r in rows}
                if len(brands) >= MIN_BRANDS or len(rows) >= MIN_LOCATIONS:
                    keep.append((c, rows))
            if keep:
                keep.sort(key=lambda t: t[0]["name"].casefold())
                out[state_id] = keep
        return out

    def _brand_text(self, rows):
        parts = []
        for b in ("usps", "walmart", "king_soopers"):
            n = sum(r["brand"] == b for r in rows)
            if n:
                parts.append(f"{n} {BRAND_LABEL[b][0 if n == 1 else 1]}")
        return ", ".join(parts)

    def states_block(self):
        out = []
        for state_id, name in self.G.states.items():
            if state_id not in self.linked:
                continue
            out.append(f'<h3 id="state-{esc(state_id)}">{esc(name)}</h3>')
            out += ['<div class="table-scroll">', "<table>",
                    '<thead><tr><th scope="col">City</th><th scope="col">Money-order locations checked</th>'
                    '<th scope="col">Pages</th></tr></thead>', "<tbody>"]
            for c, rows in self.linked[state_id]:
                slug = c["slug"]
                links = [f'<a href="/{slug}/money-orders/">money orders</a>']
                if self._page_ok(slug, "after-hours"):
                    links.append(f'<a href="/{slug}/after-hours/">evenings and weekends</a>')
                out.append(f'<tr><th scope="row"><a href="/{slug}/">{esc(c["name"])}</a></th>'
                           f"<td>{len(rows)}: {self._brand_text(rows)}</td><td>{', '.join(links)}</td></tr>")
            out += ["</tbody>", "</table>", "</div>"]
        return "\n".join(out)

    def state_nav(self):
        items = [f'<a href="#state-{esc(s)}">{esc(n)}</a>' for s, n in self.G.states.items() if s in self.linked]
        return '<p class="small">Jump to: ' + " · ".join(items) + "</p>"

    def expand(self, body):
        def sub(m):
            opts = json.loads(m.group(1))
            if opts.get("block") == "states":
                return self.state_nav() + "\n" + self.states_block()
            if "stat" in opts:
                if opts["stat"] not in self.stats:
                    raise SystemExit(f"unknown mohub stat {opts['stat']!r}")
                v = self.stats[opts["stat"]]
                return f"{v:,}" if isinstance(v, int) else str(v)
            raise SystemExit(f"bad mohub block {opts}")
        return re.sub(r"<!--mohub\s*(\{.*?\})\s*-->", sub, body, flags=re.S)
