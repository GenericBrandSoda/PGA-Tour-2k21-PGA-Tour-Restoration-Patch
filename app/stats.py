"""Rebuilds a result for each event you finished before installing the patch.
Run it again to change the numbers."""
import base64, copy, datetime, glob, gzip, json, os, shutil

APP = os.path.dirname(os.path.abspath(__file__))
HERE = os.environ.get("PGA_DATA") or os.path.join(os.path.dirname(APP), "userdata")
STORE = os.path.join(HERE, "server_data")
CARDS = os.path.join(STORE, "societies4pc")
MARK = os.path.join(STORE, "restored.json")
TOUR_FILES = os.path.join(os.environ.get("USERPROFILE") or os.path.expanduser("~"),
                          "AppData", "LocalLow", "2K", "PGA TOUR 2K21", "Tour", "*.tour")

def parse(raw):
    for encoding in ("utf-16-le", "utf-8"):
        try:
            return json.loads(raw.decode(encoding).lstrip("\ufeff"))
        except ValueError:
            pass
    raise ValueError("unreadable save data")

def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def write(path, doc):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f)

def ask(label, most=None):
    while True:
        text = input(f"{label}{'' if most is None else f' (0-{most})'}: ").replace(",", "").replace("$", "").strip()
        if text.isdigit() and (most is None or int(text) <= most):
            return int(text)
        print("Please enter a whole number in range.")

def split(total, weights):
    shares = [total * w // sum(weights) for w in weights]
    shares[0] += total - sum(shares)
    return shares

def main():
    saves = sorted(glob.glob(os.path.join(glob.escape(os.path.dirname(TOUR_FILES)), "*.tour")), key=os.path.getmtime, reverse=True)
    if not saves:
        return print("No career save was found, so there is nothing to rebuild.")
    with open(saves[0], "rb") as f:
        save = parse(gzip.decompress(f.read()))
    career = parse(gzip.decompress(base64.b64decode(save["binaryData"]["ProTourCareer"])))
    season = career["activeSeason"]["_season"]["events"]
    real, season_stats = [], None
    for path in glob.glob(os.path.join(glob.escape(CARDS), "*.json")):
        doc = read(path)
        if doc.get("type") == "seasoneventcard" and doc.get("complete") and not doc.get("restored"):
            real.append(doc)
        elif doc.get("kind") == 3:
            season_stats = path
    if not real or not season_stats:
        return print("Finish an event first, so there is a record to copy.")
    template = max(real, key=lambda c: c["timeStamp"])
    played = {c["eventIndex"] for c in real if c["seasonId"] == template["seasonId"]}
    missing = [i for i, e in enumerate(season) if e.get("state") == 2 and i not in played]
    if not missing:
        return print("No earlier events need a result.")
    n = len(missing)
    print(f"{n} events were finished before the fix. Enter totals for those events only.")
    events = ask("How many did you play", n)
    wins = ask("Wins", events)
    top10 = ask("Top 10s, including wins", events) if events else 0
    top20 = ask("Top 20s, including top 10s", events) if events else 0
    top10, top20 = max(top10, wins), max(top20, top10, wins)
    points = ask("FedExCup points")
    money = ask("Earnings in dollars")

    shutil.copytree(STORE, os.path.join(HERE, "save_backups",
                    f"{datetime.datetime.now():%Y%m%d-%H%M%S}-before-restore"))
    for path in glob.glob(os.path.join(glob.escape(CARDS), "*.json")):
        if read(path).get("restored"):
            os.remove(path)
    ranks = [0 if i < wins else 5 if i < top10 else 15 if i < top20 else 40 for i in range(events)]
    weights = [{0: 50, 5: 15, 15: 7, 40: 2}[r] for r in ranks]
    shares = zip(missing, ranks, split(points, weights) if events else [], split(money, weights) if events else [])
    for index, rank, event_points, event_money in shares:
        card = copy.deepcopy(template)
        card_id = f"{card['seasonId']}-{index}-{card['user']}"
        card.update(_id=card_id, _rev="1-local", eventIndex=index, restored=True,
                    courseId=season[index]["courseId"])
        card["results"].update(points=event_points, realMoney=event_money, rank=rank, tiedCount=1)
        card["stats"]["forId"] = f"{card['seasonId']}-{index}"
        for played_round in card.get("rounds", []):
            played_round["scorecardId"] = card_id
        write(os.path.join(CARDS, card_id + ".json"), card)

    # Keep the season summary in step, undoing anything added by an earlier run.
    summary = read(season_stats)
    name = os.path.basename(season_stats)
    before = read(MARK).get(name, {}) if os.path.exists(MARK) else {}
    added = {"points": points if events else 0, "victories": wins, "top10s": top10, "top20s": top20,
             "eventsPlayed": events, "realMoney": money if events else 0}
    stats = summary["seasonStats"]
    for key in list(added) + ["mainEventsPlayed", "cutsMade"]:
        source = "eventsPlayed" if key in ("mainEventsPlayed", "cutsMade") else key
        stats[key] = max(0, stats.get(key, 0) - before.get(source, 0) + added[source])
    write(season_stats, summary)
    write(MARK, {name: added})
    print(f"Done: {events} results rebuilt.")
