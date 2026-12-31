"""Stand-in for the game's server. Logs what the game asks for to userdata/requests.log."""
import hashlib
import threading
import base64, datetime, glob, gzip, http.server, json, os, re, shutil, socket, ssl, uuid
from urllib.parse import parse_qs, quote, unquote, urlsplit

APP = os.path.dirname(os.path.abspath(__file__))
# Everything the program creates lives in the userdata folder.
HERE = os.environ.get("PGA_DATA") or os.path.join(os.path.dirname(APP), "userdata")
SECRET = re.compile(r'("[^"]*(?:ticket|password|token|secret|email|auth|session)[^"]*"\s*:\s*)"[^"]*"', re.I)
SECRET_QS = re.compile(r'((?:ticket|password|token|secret|email|auth|session)\w*=)[^&\s]+', re.I)

def scrub(text):
    return SECRET_QS.sub(r'\1REMOVED', SECRET.sub(r'\1"REMOVED"', text))

def log(line):
    line = f"{datetime.datetime.now():%H:%M:%S} {scrub(line)}"
    # Game traffic goes to the file only, so the window stays readable.
    if not line[9:].startswith(("GET ", "PUT ", "POST ", "HEAD ", "DELETE ", "  ", "Connection")):
        print(line[:200])
    os.makedirs(HERE, exist_ok=True)
    with open(os.path.join(HERE, "requests.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")

TOUR_FILES = os.path.join(os.environ.get("USERPROFILE") or os.path.expanduser("~"),
                          "AppData", "LocalLow", "2K", "PGA TOUR 2K21", "Tour", "*.tour")
YARDS = {3: 175.0, 4: 420.0, 5: 545.0}   # placeholder hole lengths
COURSES = {}

TOUR_PATTERN = os.path.join(glob.escape(os.path.dirname(TOUR_FILES)), "*.tour")

def tours():
    """Career saves, newest first."""
    return sorted(glob.glob(TOUR_PATTERN), key=os.path.getmtime, reverse=True)

def parse(raw):
    for encoding in ("utf-16-le", "utf-8"):
        try:
            return json.loads(raw.decode(encoding).lstrip("\ufeff"))
        except ValueError:
            pass
    raise ValueError("unreadable save data")

def load_courses():
    """Build course information from your own save (read only)."""
    for path in reversed(tours()):
        try:
            with open(path, "rb") as f:
                save = parse(gzip.decompress(f.read()))
            career = parse(gzip.decompress(base64.b64decode(save["binaryData"]["ProTourCareer"])))
            for event in career["activeSeason"]["_season"]["events"]:
                holes = event["simCourseInfo"]["holeInfo"]
                pars = [h["Key"] for h in holes]
                lengths = [YARDS.get(p, 420.0) for p in pars]
                cid = event["courseId"]
                COURSES[cid + "-Meta"] = {
                    "_id": cid + "-Meta", "_rev": "1-test", "version": 2, "type": "metadata",
                    "name": event["courseName"], "courseId": cid, "author": "HB", "authorName": "HB",
                    "holes": len(holes), "par": sum(pars), "par3s": pars.count(3),
                    "par4s": pars.count(4), "par5s": pars.count(5), "pars": pars,
                    "strokeIndex": [h["Value"] for h in holes], "length": sum(lengths),
                    "teeSetInfos": [{"color": c, "holeLengths": lengths} for c in range(6)],
                    "pinSets": 4, "courseTheme": event["courseTheme"],
                    "courseVersion": event["courseVersion"], "isHBCourse": True,
                    "scratchRating": event["simCourseInfo"].get("courseScratchRating", 72.0),
                    "slopeRating": event["simCourseInfo"].get("courseSlopeRating", 113.0),
                    "timeStamp": 1}
        except Exception as e:
            log(f"save check: skipped one save ({e!r})")
    if not tours():
        log("save check: no career save yet (normal before your first career)")
    log(f"save check: course information ready for {len(COURSES)} courses")

def readable(raw):
    if raw[:2] == b"\x1f\x8b":
        try:
            raw = gzip.decompress(raw)
        except OSError:
            pass
    if b"\x00" in raw[:100]:
        return f"<{len(raw)} bytes of binary>"
    return raw.decode("utf-8", "replace")

STORE = os.path.join(HERE, "server_data")   # what the game saves lives here
DATABASES = ("golf4pc", "societies4pc", "social4pc", "bank4pc")

def doc_path(db, doc_id):
    return os.path.join(STORE, db, quote(doc_id, safe="") + ".json")

def load_doc(db, doc_id):
    try:
        with open(doc_path(db, doc_id), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None

def save_doc(db, doc_id, doc):
    old = load_doc(db, doc_id)
    if doc.get("_deleted"):
        if old:
            os.remove(doc_path(db, doc_id))
        return {"ok": True, "id": doc_id, "rev": "0-deleted"}
    number = int(old["_rev"].split("-")[0]) + 1 if old else 1
    doc["_id"], doc["_rev"] = doc_id, f"{number}-local"
    target = doc_path(db, doc_id)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target + ".tmp", "w", encoding="utf-8") as f:
        json.dump(doc, f)
    os.replace(target + ".tmp", target)
    log(f"  saved {db}/{doc_id}")
    if db == "golf4pc":
        record_xp(doc)
        if doc.get("type") == "round" and doc.get("complete"):
            keep_replay_rounds(doc)
    return {"ok": True, "id": doc_id, "rev": doc["_rev"]}

def card_id(body):
    """Career round records are looked up as season-event-user."""
    if str(body.get("societyId", "")).startswith("proTourStorage") and "eventIndex" in body:
        return f"{body['seasonId']}-{body['eventIndex']}-{body['user']}"
    return None

def backup_saves():
    for path in glob.glob(TOUR_PATTERN):
        folder = os.path.join(HERE, "save_backups")
        os.makedirs(folder, exist_ok=True)
        name = f"{datetime.datetime.now():%Y%m%d-%H%M%S}-{os.path.basename(path)}"
        shutil.copy2(path, os.path.join(folder, name))
        log(f"save backed up to save_backups\\{name}")

def store_request(method, url, raw):
    """Keeps and returns the game's documents. None means: not handled here."""
    parts = urlsplit(url)
    pieces = [unquote(p) for p in parts.path.split("/") if p]
    if not pieces or pieces[0] not in DATABASES:
        return None
    db, rest = pieces[0], pieces[1:]
    try:
        body = json.loads((gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw).decode("utf-8"))
    except (ValueError, OSError):
        body = None
    if rest == ["_all_docs"]:
        keys = (body or {}).get("keys") or json.loads(parse_qs(parts.query).get("keys", ["[]"])[0])
        rows = []
        for key in keys:
            doc = load_doc(db, key)
            if doc:
                rows.append({"id": key, "key": key, "value": {"rev": doc["_rev"]}, "doc": doc})
        return 200, {"total_rows": len(rows), "offset": 0, "rows": rows}
    if rest == ["_bulk_docs"] and body:
        return 201, [save_doc(db, d.get("_id") or uuid.uuid4().hex, d) for d in body.get("docs", [])]
    if method == "POST" and not rest and isinstance(body, dict):
        return 201, save_doc(db, body.get("_id") or card_id(body) or uuid.uuid4().hex, body)
    if len(rest) != 1 or rest[0].startswith("_"):
        return None
    if method == "PUT" and isinstance(body, dict):
        return 201, save_doc(db, rest[0], body)
    if method in ("GET", "HEAD"):
        doc = load_doc(db, rest[0])
        if doc:
            return 200, doc
    return None

EVENT_BONUS = 500   # placeholder: 2K's server worked out the real amount
XP_FILE = os.path.join(STORE, "xp_ledger.json")

def all_docs(db):
    for path in glob.glob(os.path.join(glob.escape(STORE), db, "*.json")):
        with open(path, encoding="utf-8") as f:
            yield json.load(f)

def xp_ledger():
    try:
        with open(XP_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}

def record_xp(doc):
    """One entry per finished round, so later rounds don't overwrite earlier XP."""
    if doc.get("type") == "round" and doc.get("complete") and doc.get("earnedXp"):
        keep = os.path.join(STORE, "rounds")   # handicap needs every finished round
        os.makedirs(keep, exist_ok=True)
        with open(os.path.join(keep, quote(f"{doc['_id']}-{doc.get('roundIndex', 0)}", safe="") + ".json"), "w") as f:
            json.dump(doc, f)
        ledger = xp_ledger()
        ledger[f"{doc['_id']}|{doc.get('roundIndex', 0)}"] = doc["earnedXp"] + doc.get("clubPassBonusXP", 0)
        os.makedirs(STORE, exist_ok=True)
        with open(XP_FILE, "w") as f:
            json.dump(ledger, f)

def totals(url):
    parts = urlsplit(url)
    user = parse_qs(parts.query).get("key", ['""'])[0].strip('"')
    if parts.path.endswith("userinfo/_view/xp"):
        value = sum(xp_ledger().values())
    elif parts.path.endswith(("erlangbank/_view/account", "bank/_view/networth")):
        value = 0
        for doc in all_docs("bank4pc"):
            amount = doc.get("amount") or 0
            if (doc.get("to") or {}).get("id") == user:
                value += amount
            elif parts.path.endswith("account") and (doc.get("from") or {}).get("id") == user:
                value -= amount
    else:
        return None
    rows = [{"key": user, "value": int(value)}] if value else []
    return {"rows": rows}

def builtin_meta(name):
    """The game's own course information, exported by find_courses.py."""
    path = os.path.join(HERE, "found_courses", os.path.basename(name).lower() + ".bin")
    try:
        with open(path, "rb") as f:
            raw = f.read()
        doc = parse(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
    except (OSError, ValueError):
        return None
    doc.setdefault("_id", name)
    doc.setdefault("_rev", "1-local")
    return doc

# Rivals in the order you face them, with the items each one gives.
RIVALS = [
    ('rCameron_Champ',
     'clubSet-Driver-HBSClubSet0Driver',
     'clubSet-Driver-HBSClubSet0Driver'),
    ('rJim_Furyk',
     'clothing-Male-HeadWear-HatCallaway02-05squarelogo',
     'clothing-Female-HeadWear-HatCallaway02-05squarelogo'),
    ('rIan_Poulter',
     'clubSet-Putter-HBSPutterSet0',
     'clubSet-Putter-HBSPutterSet0'),
    ('rSergio_Garcia',
     'clothing-Male-UpperBody-PoloShirtAdidas01-00sergiogarcia',
     'clothing-Female-UpperBody-SleevelessPoloAdidas00-06plain'),
    ('rKevin_Kisner',
     'clothing-Male-HeadWear-HatCallaway01-04blue',
     'clothing-Female-HeadWear-HatCallaway01-04blue'),
    ('rBilly_Horschel',
     'clothing-Male-UpperBody-PoloShirtRalphLauren00-00billyhorschel',
     'clothing-Female-UpperBody-PoloTGC00-08stripes'),
    ('rMatt_Kuchar',
     'clothing-Male-HeadWear-HatBridgestone01-04plain',
     'clothing-Female-HeadWear-HatBridgestone01-04plain'),
    ('rGary_Woodland',
     'clothing-Male-HeadWear-HatWilsonStaff01-01wilsonstaffblack',
     'clothing-Female-HeadWear-HatWilsonStaff01-01wilsonstaffblack'),
    ('rTony_Finau',
     'clubSet-Iron-HBSClubSet0Iron',
     'clubSet-Iron-HBSClubSet0Iron'),
    ('rBryson_DeChambeau',
     'clothing-Male-HeadWear-HatPuma00-01plain',
     'clothing-Female-HeadWear-HatPuma00-01plain'),
    ('rPatrick_Cantlay',
     'clothing-Male-Hands-Gloves00-07plain04',
     'clothing-Female-Hands-Gloves00-03plain03'),
    ('rJustin_Thomas',
     'clothing-Male-UpperBody-PoloShirtRalphLauren00-01justinthomas',
     'clothing-Female-UpperBody-PoloRLButtonUp00-00plain'),
]

def find_rivalries(node):
    """Looks through a save, including its packed sections, for the rivalry record."""
    if isinstance(node, dict):
        if "allRivalsBeaten" in node and "current" in node:
            yield node
        for value in node.values():
            yield from find_rivalries(value)
    elif isinstance(node, list):
        for value in node:
            yield from find_rivalries(value)
    elif isinstance(node, str) and node.startswith("H4sI"):
        try:
            inner = parse(gzip.decompress(base64.b64decode(node)))
        except (ValueError, OSError, EOFError):
            return
        yield from find_rivalries(inner)

RIVAL_LOCK = threading.Lock()

def award_rivals(user):
    """Records the items of every rival the career save shows as beaten."""
    saves = tours()
    if not user or not saves:
        return
    path = next((p for p in saves if user in os.path.basename(p)), saves[0])
    with open(path, "rb") as f:
        save = parse(gzip.decompress(f.read()))
    rivalry = next(find_rivalries(save), None)
    if not rivalry:
        return
    current = rivalry.get("current") or {}
    if rivalry.get("allRivalsBeaten"):
        beaten = len(RIVALS)
    else:
        beaten = current.get("rivalIndex", 0)
        if not 0 <= beaten < len(RIVALS) or current.get("rivalId") != RIVALS[beaten][0]:
            return
    owned = {d.get("unlockId") for d in all_docs("bank4pc")
             if user in ((d.get("from") or {}).get("id"), (d.get("to") or {}).get("id"))}
    for _, male, female in RIVALS[:beaten]:
        for item in sorted({male, female} - owned):
            save_doc("bank4pc", f"{user}-{item}-rivalrestore",
                     {"type": "transaction", "version": 1, "from": {"id": user},
                      "to": {"id": "TheGolfBank"}, "amount": 0, "pending": False, "unlockId": item})

def owned_items(url):
    user = parse_qs(urlsplit(url).query).get("key", ['""'])[0].strip('"')
    try:
        with RIVAL_LOCK:
            award_rivals(user)
    except Exception as e:
        log(f"rival check failed: {e!r}")
    rows = [{"id": d["_id"], "key": user, "value": d["unlockId"]} for d in all_docs("bank4pc")
            if d.get("unlockId") and user in ((d.get("from") or {}).get("id"), (d.get("to") or {}).get("id"))]
    return {"total_rows": len(rows), "offset": 0, "rows": rows}

def old_career():
    """The career totals kept inside your save from before the shutdown."""
    try:
        with open(tours()[0], "rb") as f:
            save = parse(gzip.decompress(f.read()))
        return parse(gzip.decompress(base64.b64decode(save["binaryData"]["CareerRoundsSummary"])))
    except (IndexError, KeyError, OSError, ValueError):
        return {}

def career_totals(cards):
    """Old totals plus every event record on this server."""
    total = dict(old_career())
    total.update(total.pop("seasonStats", {}))
    for card in cards:
        stats = {} if card.get("restored") else card.get("stats", {})
        for key, value in stats.items():
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                continue
            if not key.startswith(("longest", "best")):   # counts add up
                total[key] = total.get(key, 0) + value
        # Records keep the best one, along with the par, hole and round it came from.
        for main in ("bestScore", "bestStablefordScore", "longestDrive",
                     "longestScoringDrive", "longestScoringPutt"):
            new, old = stats.get(main) or 0, total.get(main) or 0
            better = new and (not old or (new < old if main == "bestScore" else new > old))
            if better:
                for name in (main, main + "Par", main + "Hole", main + "Round"):
                    if name in stats:
                        total[name] = stats[name]
        result = card.get("results", {})
        if card.get("complete"):
            rank = result.get("rank", 999)
            for key, value in (("eventsPlayed", 1), ("points", result.get("points", 0)),
                               ("realMoney", result.get("realMoney", 0)), ("victories", rank == 0),
                               ("top10s", rank < 10), ("top20s", rank < 20)):
                total[key] = total.get(key, 0) + value
    return total

def stat_value(t, key):
    """Stat numbers follow the game's own list of names."""
    plain = {0: "totalRounds", 1: "bestScore", 2: "bestStablefordScore", 5: "longestDrive",
             6: "longestScoringDrive", 7: "longestScoringPutt", 20: "eventsPlayed", 21: "alternatesPlayed",
             22: "points", 23: "realMoney", 24: "victories", 25: "top10s", 26: "top20s", 27: "seasonsPlayed",
             39: "aces", 40: "albatrossOrBetter", 41: "eagle", 42: "birdie", 43: "par",
             58: "totalCoursesCompleted", 64: "bogey", 65: "doubleBogey", 66: "triplePlusBogey",
             68: "cutsMade", 71: "realMoney"}
    if key in plain:
        return t.get(plain[key], 0)
    long_holes = t.get("totalPar4s", 0) + t.get("totalPar5s", 0)
    holes = t.get("totalHoles", 0)
    def share(name, count):   # the game turns 0.65 into 65% itself
        return round(t.get(name, 0) / count, 4) if count else None
    # Scoring averages are strokes relative to par, per round.
    averages = {18: ("Score18", "Par18", "Rounds18"), 30: ("Score18", "Par18", "Rounds18"),
                28: ("Score9", "Par9", "Rounds9"),
                19: ("HandicapScore18", "HandicapPar18", "HandicapRounds18"),
                31: ("HandicapScore18", "HandicapPar18", "HandicapRounds18"),
                29: ("HandicapScore9", "HandicapPar9", "HandicapRounds9")}
    if key in averages:
        score, par, rounds = ("total" + n for n in averages[key])
        return round((t.get(score, 0) - t.get(par, 0)) / t[rounds], 2) if t.get(rounds) else None
    ratios = {8: ("fir", long_holes), 9: ("gir", holes),
              12: ("totalShortScoringPutts", t.get("totalShortPutts")),
              13: ("totalMediumScoringPutts", t.get("totalMediumPutts")),
              14: ("totalLongScoringPutts", t.get("totalLongPutts")),
              15: ("totalScrambling", holes - t.get("gir", 0)), 16: ("totalParBreakers", holes),
              17: ("totalConversion", t.get("gir")), 32: ("holeOuts", holes), 33: ("onePutts", holes),
              35: ("threePlusPutts", holes), 10: ("totalDriveDistance", long_holes),
              11: ("totalPutts", holes), 36: ("totalPar3Score", t.get("totalPar3s")),
              37: ("totalPar4Score", t.get("totalPar4s")), 38: ("totalPar5Score", t.get("totalPar5s")),
              63: ("totalDistanceToPin", t.get("approachShots"))}
    return share(*ratios[key]) if key in ratios else None

def best_score_par(t, key):
    """Best round is shown as strokes plus over/under, so it needs the par too."""
    par = t.get("bestScorePar")
    return {"par": int(par), "secondary": float(par)} if key == 1 and par else {}

def stat_rows(url):
    query = parse_qs(urlsplit(url).query)
    try:
        user, key = json.loads(query["startkey"][0])[:2]
    except (KeyError, ValueError):
        return {"total_rows": 0, "offset": 0, "rows": []}
    cards = sorted((c for c in all_docs("societies4pc")
                    if c.get("type") == "seasoneventcard" and c.get("user") == user),
                   key=lambda c: c.get("timeStamp", 0))
    rows = []
    for index, known in enumerate((cards, cards[:-1])):   # now, then before the latest event
        value = stat_value(career_totals(known), key)
        if value is None or not cards:
            break
        stamp = cards[-1].get("timeStamp", 0) - index
        entry = {"_id": f"{user}-{key}-{stamp}", "user": user, "userName": cards[-1].get("userName"),
                 "statKey": key, "stat": value,
                 **best_score_par(career_totals(known), key), "rawStat": str(value), "timeStamp": stamp}
        rows.append({"id": entry["_id"], "key": [user, key, stamp], "value": entry, "doc": entry})
    return {"total_rows": len(rows), "offset": 0, "rows": rows}

def handicap_rows():
    rounds = sorted(all_docs("rounds"), key=lambda r: r.get("timeStamp", 0), reverse=True)[:20]
    rows = [{"id": r["_id"], "key": [r.get("user"), r.get("timeStamp", 0)], "value": r, "doc": r}
            for r in rounds]
    return {"total_rows": len(rows), "offset": 0, "rows": rows}

def is_replay(doc):
    return "scorecardId" in doc and "shotNumber" in doc

def keep_replay_rounds(card):
    """Round 2 reuses round 1's scorecard ID, so each replay gets its own copy."""
    for replay in list(all_docs("golf4pc")):
        if is_replay(replay) and replay["scorecardId"] == card["_id"]:
            copy_id = "replaycard-" + replay["_id"]
            save_doc("replaycards", copy_id, dict(card))
            replay["scorecardId"] = copy_id
            save_doc("golf4pc", replay["_id"], replay)

def replay_rows(url):
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    start = json.loads(query.get("startkey", ['""'])[0])
    wanted = start[0] if isinstance(start, list) else start
    field = "scorecardId" if parts.path.endswith("byscorecard") else "user"
    found = sorted((d for d in all_docs("golf4pc") if is_replay(d) and (not wanted or d.get(field) == wanted)),
                   key=lambda d: d.get("timeStamp", 0), reverse=True)
    skip = int(query.get("skip", ["0"])[0])
    limit = int(query.get("limit", ["100"])[0])
    rows = [{"id": d["_id"], "key": [d.get(field), d.get("timeStamp", 0)], "value": d, "doc": d}
            for d in found[skip:skip + limit]]
    return {"total_rows": len(found), "offset": skip, "rows": rows}

def course_list(url):
    """Local Match asks the server for course lists: offer every built-in course."""
    query = parse_qs(urlsplit(url).query)
    docs = []
    for path in glob.glob(os.path.join(glob.escape(HERE), "found_courses", "*-meta.bin")):
        doc = builtin_meta(os.path.basename(path)[:-9] + "-Meta")
        if doc:
            docs.append(doc)
    descending = query.get("descending", ["false"])[0] == "true"
    docs.sort(key=lambda d: (d.get("timeStamp", 0), d.get("name", "")), reverse=descending)
    skip = int(query.get("listskip", ["0"])[0])
    limit = int(query.get("listlimit", ["500"])[0])
    rows = [{"id": d["_id"], "key": d.get("timeStamp", 0), "value": d, "doc": d}
            for d in docs[skip:skip + limit]]
    return {"total_rows": len(docs), "offset": skip, "rows": rows}

def attachment(doc_id):
    """The full scorecard (used by replays) travels inside the saved record."""
    for db in ("golf4pc", "replaycards"):
        doc = load_doc(db, doc_id) or {}
        data = doc.get("_attachments", {}).get("attachment", {}).get("data")
        if data:
            return base64.b64decode(data)
    return None

def resumable_rounds(url):
    """Newest unfinished round for this player and course (the value is its ID)."""
    query = parse_qs(urlsplit(url).query)
    user, course = json.loads(query["startkey"][0])[:2]
    found = sorted((d for d in all_docs("golf4pc")
                    if d.get("type") == "round" and not d.get("complete") and not d.get("eventcardId")
                    and d.get("user") == user and d.get("courseId") == course),
                   key=lambda d: d.get("timeStamp", 0), reverse=True)
    rows = [{"id": d["_id"], "key": [user, course, d.get("timeStamp", 0)], "value": d["_id"]}
            for d in found[:1]]
    return {"total_rows": len(rows), "offset": 0, "rows": rows}

def club_pass():
    """The 150-tier pass. Rename clubpass.json to switch it off."""
    try:
        with open(os.path.join(APP, "clubpass.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None

def reaward_club_pass():
    """When clubpass.json changes, have the game hand out every reached tier again.
    Items already owned stay owned, and money payments keep the same ID, so no double pay."""
    path = os.path.join(APP, "clubpass.json")
    marker = os.path.join(HERE, "clubpass_awarded.txt")
    if not club_pass():
        return
    with open(path, "rb") as f:
        current = hashlib.sha256(f.read()).hexdigest()
    if os.path.exists(marker):
        with open(marker) as f:
            if f.read() == current:
                return
    for doc in list(all_docs("golf4pc")):
        if doc.get("type") == "clubpassprogress":
            doc["lastBasicRewardAwarded"] = -1
            doc["xpMultiplierBonus"] = 0   # the game adds the boosts up again
            save_doc("golf4pc", doc["_id"], doc)
            log("Club Pass: reached tiers will be awarded again")
    with open(marker, "w") as f:
        f.write(current)

class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def reply(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        log(f"  -> {code}")

    def send_file(self, path):
        with open(path, "rb") as f:
            self.send_bytes(f.read(), "course file")

    def send_bytes(self, body, what):
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        log(f"  -> 200 sent {what} ({len(body)} bytes)")

    def handle_any(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        text = readable(raw)
        log(f"{self.command} {self.path} {text[:2000]}")
        path = self.path.split("?")[0]
        name = path.rsplit("/", 1)[-1]
        parts = path.split("/")
        if self.command in ("GET", "HEAD") and len(parts) >= 3 and parts[-1] == "attachment":
            data = attachment(unquote(parts[-2]))
            if data:
                return self.send_bytes(data, "scorecard file")
            found = os.path.join(HERE, "found_courses", os.path.basename(parts[-2]).lower() + ".bin")
            if os.path.isfile(found):
                return self.send_file(found)
        if self.command in ("GET", "HEAD") and name.endswith("-clubpassseason"):
            # The level-up screen crashes without this record. Ended season, no rewards.
            custom = club_pass()
            return self.reply(200, {"_id": name, "_rev": "1-local", "version": 2,
                "type": "clubpassseason", "sponsorBrand": 0, "startTimeMS": 1767268800000,
                "maxTier": 150 if custom else 1,
                "xpPerTier": custom["xpPerTier"] if custom else 1000000000,
                "rewards": custom["rewards"] if custom else [],
                "endTimeMS": 2082715200000 if custom else 2})
        if self.command in ("GET", "HEAD") and name.endswith("-Meta"):
            real = builtin_meta(name)
            if real:
                return self.reply(200, real)
        if self.command in ("GET", "HEAD") and name in COURSES:
            return self.reply(200, COURSES[name])
        if path.endswith("/serversettings"):
            settings = {"_id": "serversettings", "_rev": "1-test", "offlineProTourSaves": True}
            if club_pass():   # this setting tells the game which tier unlocks which item
                settings["purchasables"] = club_pass()["purchasables"]
                settings["hiddenPurchasableIds"] = []
            return self.reply(200, settings)
        if self.command == "GET":
            if path.endswith("bank/_view/unlockables"):
                return self.reply(200, owned_items(self.path))
            if path.endswith("erlangstatsstats/_view/stats"):
                return self.reply(200, stat_rows(self.path))
            if path.endswith("handicap/_view/validrounds"):
                return self.reply(200, handicap_rows())
            if "userreplays/_view" in path:
                return self.reply(200, replay_rows(self.path))
            if name.startswith("replaycard-"):
                card = load_doc("replaycards", unquote(name))
                if card:
                    return self.reply(200, card)
            if path.endswith(("/courses/hbauthoredcourses", "/courses/hbcourses")):
                return self.reply(200, course_list(self.path))
            if path.endswith("resumable/_view/round"):
                return self.reply(200, resumable_rounds(self.path))
            found = totals(self.path)
            if found is not None:
                return self.reply(200, found)
        if path.endswith("/bankupdates/_update/populateamount"):
            payment = json.loads((gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw).decode("utf-8"))
            if "tier" in payment and not payment.get("amount"):
                payment["amount"] = 100   # Club Pass money reward
            if payment.get("kind") == 9 and not payment.get("amount"):
                payment["amount"] = EVENT_BONUS
            save_doc("bank4pc", payment["_id"], payment)
            return self.reply(201, {"ok": True, "id": payment["_id"]})
        pieces = [unquote(p) for p in path.split("/") if p]
        if self.command == "DELETE" and len(pieces) == 2 and pieces[0] == "golf4pc":
            if load_doc("golf4pc", pieces[1]):
                os.remove(doc_path("golf4pc", pieces[1]))
                return self.reply(200, {"ok": True, "id": pieces[1], "rev": "0-deleted"})
        try:
            answer = store_request(self.command, self.path, raw)
        except Exception as e:
            log(f"STORE FAILED: {e!r}")
            answer = None
        if answer:
            if "_all_docs" in path and not answer[1]["rows"]:
                log("  GAP none of the requested records exist")
            return self.reply(*answer)
        if "_view" in path or "_list" in path or "_all_docs" in path:
            log("  GAP empty list: not built yet")
            return self.reply(200, {"total_rows": 0, "offset": 0, "rows": []})
        if self.command in ("PUT", "POST"):
            if not path.startswith("/errors4"):
                log("  GAP accepted but not saved")
            return self.reply(201, {"ok": True, "id": path.rsplit("/", 1)[-1], "rev": "1-test"})
        log("  GAP not found")
        self.reply(404, {"error": "not_found", "reason": "missing"})

    do_GET = do_POST = do_PUT = do_HEAD = do_DELETE = handle_any

    def log_message(self, *args):
        pass

class Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = False   # fail loudly if something else has the port

    def finish_request(self, sock, address):
        log("Connection received")
        try:
            sock.settimeout(30)
            sock.do_handshake()
        except Exception as e:
            return log(f"SECURE CONNECTION FAILED: {e}")
        Handler(sock, address, self)

KEEP = 20   # automatic backups and old logs kept

def prune(pattern):
    for old in sorted(glob.glob(pattern))[:-KEEP]:
        try:
            shutil.rmtree(old) if os.path.isdir(old) else os.remove(old)
        except OSError:
            pass

def run(on_ready=None):
    """Backs up, prepares, then serves the game until the window is closed."""
    os.makedirs(HERE, exist_ok=True)
    old_log = os.path.join(HERE, "requests.log")
    if os.path.exists(old_log):
        os.replace(old_log, os.path.join(HERE, f"requests-{datetime.datetime.now():%Y%m%d-%H%M%S}.log"))
    prune(os.path.join(glob.escape(HERE), "requests-*.log"))
    # Take the port first, so a second copy stops before touching any records.
    server = Server(("127.0.0.1", 443), Handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(os.path.join(APP, "cert.pem"), os.path.join(APP, "key.pem"))
    server.socket = ctx.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    try:
        backups = os.path.join(HERE, "save_backups")
        backup_saves()
        if os.path.isdir(STORE):
            shutil.copytree(STORE, os.path.join(backups, f"{datetime.datetime.now():%Y%m%d-%H%M%S}-server_data"))
        prune(os.path.join(glob.escape(backups), "*.tour"))
        prune(os.path.join(glob.escape(backups), "*-server_data"))
        for doc in all_docs("golf4pc"):
            record_xp(doc)
        for doc in list(all_docs("golf4pc")):
            if club_pass() and doc.get("type") == "clubpassprogress" and doc.get("xpPerTier") == 1000000000:
                os.remove(doc_path("golf4pc", doc["_id"]))
        reaward_club_pass()
    except (OSError, ValueError) as e:
        log(f"BACKUP PROBLEM: {e}")
    try:
        load_courses()
    except Exception as e:
        log(f"save check FAILED: {e!r}")
    log(f"saved records so far: {len(glob.glob(os.path.join(glob.escape(STORE), '*4pc', '*.json')))}")
    log("Server running.")
    if on_ready:
        on_ready()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
