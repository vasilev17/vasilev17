"""Build the three profile cards from one consistent GitHub calendar (UTC)."""
import json
import subprocess
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path
from xml.etree import ElementTree

LOGIN = "vasilev17"
DAY = timedelta(days=1)


def query(fields):
    request = 'query { user(login: "' + LOGIN + '") { ' + fields + ' } }'
    response = subprocess.check_output(["gh", "api", "graphql", "-f", "query=" + request])
    payload = json.loads(response)
    if payload.get("errors") or not payload["data"]["user"]:
        raise ValueError("Incomplete GitHub response")
    return payload["data"]["user"]


def load_data(today):
    profile = query("createdAt followers { totalCount }")
    joined = date.fromisoformat(profile["createdAt"][:10])
    stars = repos = 0
    languages = set()
    after = "null"
    while True:
        page = query("""
          repositories(privacy:PUBLIC, ownerAffiliations:OWNER, first:100, after:%s) {
            pageInfo { endCursor hasNextPage }
            nodes { stargazerCount languages(first:100) { nodes { name } } }
          }
        """ % after)["repositories"]
        for repo in page["nodes"]:
            repos += 1
            stars += repo["stargazerCount"]
            languages.update(lang["name"] for lang in repo["languages"]["nodes"])
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = json.dumps(page["pageInfo"]["endCursor"])

    days = {}
    totals = [0, 0, 0, 0]
    keys = ("totalCommitContributions", "totalPullRequestContributions",
            "totalIssueContributions", "totalPullRequestReviewContributions")
    for year in range(joined.year, today.year + 1):
        end = min(today, date(year, 12, 31))
        result = query("""
          contributionsCollection(from:"%d-01-01T00:00:00Z", to:"%sT23:59:59Z") {
            %s
            contributionCalendar { weeks { contributionDays { date contributionCount } } }
          }
        """ % (year, end, " ".join(keys)))["contributionsCollection"]
        yearly = [result[k] for k in keys]
        totals = [a + b for a, b in zip(totals, yearly)]
        for week in result["contributionCalendar"]["weeks"]:
            for item in week["contributionDays"]:
                d = date.fromisoformat(item["date"])
                if joined <= d <= end and d.year == year:
                    days[d] = item["contributionCount"]
    if len(days) != (today - joined).days + 1 or not sum(days.values()) or not repos:
        raise ValueError("Missing calendar days or profile data, keeping previous cards")
    trophies = [
        ("Languages", len(languages)), ("Joined", joined.year), ("Contributions", sum(days.values())),
        ("Commits", totals[0]), ("Repositories", repos), ("Stars", stars),
        ("Followers", profile["followers"]["totalCount"]), ("Issues", totals[2]), ("Pull requests", totals[1])]
    return days, trophies, yearly


def streaks(days, today):
    # Today's empty square does not end a streak until midnight UTC.
    current = longest = (0, None, None)
    for d in sorted(days):
        if days[d]:
            current = (current[0] + 1, current[1] or d, d)
            if current[0] > longest[0]:
                longest = current
        elif d < today:
            current = (0, None, None)
    return current, longest


def label(x, y, value, size, weight=400, color="#19304A", align="middle"):
    return (f'<text x="{x}" y="{y}" text-anchor="{align}" font-size="{size}" '
            f'font-weight="{weight}" fill="{color}">{escape(str(value))}</text>')


def svg(w, h, title, parts):
    body = "\n  ".join(parts)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}" role="img" aria-labelledby="name">\n'
            f'  <title id="name">{escape(title)}</title>\n'
            f'  <g font-family="Segoe UI,Arial,sans-serif">\n  {body}\n  </g>\n</svg>\n')


def trophy_card(trophies):
    parts = []
    for i, (name, value) in enumerate(trophies):
        color = ["#7954C9", "#327AC4", "#BF830A"][min(i // 2, 2)] if value else "#8996A4"
        parts.extend([
            f'<g transform="translate({i * 115},0)">',
            '<rect x=".5" y=".5" width="109" height="109" rx="6" fill="white" stroke="#D6DEE7"/>',
            f'<g transform="translate(55 10)" fill="{color}">',
            '<path d="M-14 0H14V8Q14 24 3 26V32H11V36H-11V32H-3V26Q-14 24 -14 8Z"/>',
            '<path d="M-13 4H-21Q-21 17 -10 18M13 4H21Q21 17 10 18" fill="none" stroke="currentColor" stroke-width="3" color="'+color+'"/>',
            '<path fill="white" d="M0 4L2 9L8 10L4 14L5 20L0 17L-5 20L-4 14L-8 10L-2 9Z"/></g>',
            label(55, 73, value, 23, 700), label(55, 94, name, 13, 600), '</g>'])
    return svg(1030, 110, "GitHub milestones", parts)


def stats_card(days, yearly, today):
    month = today.replace(day=1)
    monday = today - timedelta(days=today.weekday())
    rows = [("Year to date", sum(n for d, n in days.items() if d.year == today.year)),
            ("This month", sum(n for d, n in days.items() if d >= month)),
            ("This week", sum(n for d, n in days.items() if d >= monday)),
            ("Commits", yearly[0]), ("Pull requests", yearly[1]),
            ("Issues", yearly[2]), ("Code reviews", yearly[3])]
    parts = ['<rect x=".5" y=".5" rx="10" width="276" height="194" fill="#F4F7FA" stroke="#D6DEE7"/>',
             label(17, 26, "Contribution Stats", 18, 700, align="start"),
             '<path d="M17 96H260" stroke="#D6DEE7"/>',
             label(17, 114, "PUBLIC ACTIVITY", 10, 700, "#516881", "start"),
             label(259, 114, today.year, 10, 700, "#516881", "end")]
    for y, (name, value) in zip([49, 68, 87, 132, 150, 168, 186], rows):
        parts.extend([label(17, y, name, 14, align="start"), label(259, y, value, 14, 700, "#006CBA", "end")])
    return svg(277, 195, "GitHub contributions", parts)


def streak_card(days, today):
    current, longest = streaks(days, today)

    def span(run):
        n, first, last = run
        if not n:
            return "No active streak"
        if first == last:
            return first.strftime("%b %d, %Y")
        return first.strftime("%b %d" if first.year == last.year else "%b %d, %Y") + " – " + last.strftime("%b %d, %Y")

    parts = ['<defs><linearGradient id="ocean" x2="0" y2="1"><stop stop-color="#006EC3"/>'
             '<stop offset="1" stop-color="#058886"/></linearGradient></defs>',
             '<rect width="450" height="195" rx="10" fill="url(#ocean)"/>',
             '<path d="M150 28V167M300 28V167" stroke="white" opacity=".55"/>',
             '<circle cx="225" cy="68" r="37" fill="none" stroke="white" stroke-width="4"/>']
    for x, val, name, dates in [
        (75, sum(days.values()), "Total Contributions", min(days).strftime("%b %d, %Y") + " – Present"),
        (225, current[0], "Current Streak", span(current)),
        (375, longest[0], "Longest Streak", span(longest))]:
        parts.extend([label(x, 79, val, 30, 700, "white"), label(x, 129, name, 14, 600, "white"),
                      label(x, 154, dates, 11 if len(dates) < 23 else 10, 400, "white")])
    return svg(450, 195, "GitHub contribution streaks", parts)


def main():
    today = datetime.now(timezone.utc).date()
    days, trophies, yearly = load_data(today)
    cards = {"trophies": trophy_card(trophies), "contributions": stats_card(days, yearly, today),
             "streak": streak_card(days, today)}
    for content in cards.values():
        ElementTree.fromstring(content)
    for name, content in cards.items():
        Path("assets", name + ".svg").write_text(content, encoding="utf-8")


if __name__ == "__main__":
    main()
