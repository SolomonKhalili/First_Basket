"""Experiment (read-only, 2026-12-04): three untested ideas from reports/First basket model improvements.md, as extra
step-2 inputs on the live model (same harness as inputs_recheck_test.py): "one-guy" teams (a player's share of his
team's opening shots x the team's top share), last-10-games opening share, and share of tonight's five starters' shots.
Result (325 / 734 test games): current 17.8% 2.24579 / 16.3% 2.25075; one-guy 18.2% 2.24800 / 16.3% 2.24955;
opening share + one-guy 17.5% 2.24975 / 16.3% 2.24956; last-10 share 17.5% 2.24613 / 15.9% 2.25200; last-10 one-guy
17.8% 2.24602 / 16.5% 2.25204; share of tonight's shots 18.2% 2.24521 / 16.5% 2.25099. None better in both periods."""
"""Experiment (2026-11-19, runs on a COPY with 2024-25 downloaded): does the 2024-25 season help? Based on combined_test.py:
(2026-11-18): opponent-defense-by-position (matchups) and head-to-head (this season, M=5),
alone and TOGETHER, as extra step-2 inputs. Same real procedure as h2h_fb_test.py.
(Original h2h notes:)
  his rate vs this team = (first baskets vs them + M * his overall rate) / (starts vs them + M)
Two versions: all earlier meetings, and this-season-only meetings (trade-aware: last season's opponent roster may be
gone). Uses the REAL training procedure: L2 chosen on 2025-26 only, then week-by-week tests on 2026-27 and
Jan–Apr 2026 — same for every version."""
import io, contextlib, os, sys, sqlite3, warnings
import numpy as np
from collections import defaultdict
from datetime import date, timedelta
warnings.filterwarnings("ignore")
os.chdir("/Users/solomonkhalili/Desktop/NBA")
import pregame_model as pm
import build_features as bf
SRC = open("train_pregame.py").read().replace("args = parser.parse_args()", "args = parser.parse_args([])")
HEAD = SRC[:SRC.index("# ── Two-stage model")]
TWO = SRC[SRC.index("# ── Two-stage model"):SRC.index("# ── L2 (regularisation strength)")]
import pregame_model as pm
print("Loading data...", flush=True)
ns0 = {"__name__": "x"}
with contextlib.redirect_stdout(io.StringIO()):
    exec(compile(HEAD, "head", "exec"), ns0)
gids, dates, season, Y = ns0["gids"], ns0["dates"], ns0["season"], ns0["Y"]
con = sqlite3.connect("nba_first_basket.db")
info = {g: (d, h, a) for g, d, h, a in con.execute("SELECT game_id, game_date, home_team, away_team FROM games")}
scorer = dict(con.execute("SELECT game_id, scorer_player_id FROM first_baskets"))
starts = defaultdict(list)                     # player -> [(date, opponent, scored first?)]
for gid, team, pid in con.execute("SELECT game_id, team, player_id FROM lineups WHERE is_starter = 1"):
    if gid not in info or gid not in scorer:
        continue
    d, h, a = info[gid]
    starts[str(pid)].append((d, a if team == h else h, str(scorer[gid]) == str(pid)))
season_of = lambda d: "2026-27" if d >= "20260801" else "2025-26"

def feature(M, same_season):
    out = np.full((len(gids), 10), 0.1)
    meetings = []
    for k, gid in enumerate(gids):
        d, h, a = info[gid]
        s = bf.stored_starters(gid, h, a)
        if not s:
            continue
        for j, p in enumerate((s[h] + s[a])[:10]):
            opp = a if j < len(s[h]) else h
            prior = [x for x in starts.get(str(p["player_id"]), []) if x[0] < d]
            r_all = (sum(x[2] for x in prior) + 30 * 0.1) / (len(prior) + 30)
            vs = [x for x in prior if x[1] == opp and (not same_season or season_of(x[0]) == season_of(d))]
            meetings.append(len(vs))
            out[k, j] = (sum(x[2] for x in vs) + M * r_all) / (len(vs) + M)
    return out, np.mean(meetings)

def build(extra):
    ns = dict(ns0)
    with contextlib.redirect_stdout(io.StringIO()):
        exec(compile(TWO, "two", "exec"), ns)
    if extra is not None:
        ns["PL"] = np.concatenate([ns["PL"], extra if extra.ndim == 3 else extra[:, :, None]], axis=2)
        def predict2(model, ix, PL=ns["PL"], home=ns["home"], tip=ns["tip_home"]):
            team, w, mu, sd = model; out = []
            for k in ix:
                hm = home[k]; ph = float(pm.home_scores_first(team, tip[k]))
                s_ = ((PL[k] - mu) / sd) @ w; o = np.zeros(10)
                for side, pt in ((hm, ph), (~hm, 1 - ph)):
                    e = np.exp(s_[side] - s_[side].max()); o[side] = pt * e / e.sum()
                out.append(o)
            return np.vstack(out)
        ns["predict2"] = predict2
    old = np.where(season == "old")[0]; cut = int(len(old) * 0.85)
    tr, va = old[:cut], old[cut:]
    ll = lambda P, ix: -np.log((P * Y[ix]).sum(1)).mean()
    l2 = min(ns0["L2_GRID"], key=lambda v: ll(ns["predict2"](ns["fit2"](tr, v), va), va))     # the real procedure
    return ns, l2

def weekly(ns, l2, lo, hi):
    pool = season != "playoffs"; ws = date(int(lo[:4]), int(lo[4:6]), int(lo[6:])); P, T = [], []
    while ws.strftime("%Y%m%d") <= hi:
        a_, b_ = ws.strftime("%Y%m%d"), (ws + timedelta(days=7)).strftime("%Y%m%d")
        te = np.where(pool & (dates >= a_) & (dates < b_) & (dates <= hi))[0]
        if len(te):
            P.append(ns["predict2"](ns["fit2"](np.where(pool & (dates < a_))[0], l2), te)); T.append(te)
        ws += timedelta(days=7)
    T = np.concatenate(T); P = np.vstack(P)
    return (Y[T][np.arange(len(T)), P.argmax(1)] == 1).mean(), -np.log((P * Y[T]).sum(1)).mean()



dates_ = np.array(dates)
y24 = dates_ < "20250801"
season[y24 & (dates_ >= "20250414")] = "playoffs"          # 2024-25 play-in/playoffs (not labelled in game_types)
print("2024-25 regular-season games in the matrix:", int((y24 & (season != "playoffs")).sum()), flush=True)

def weekly2(ns, l2, lo, hi, use24):
    pool = (season != "playoffs") & (use24 | ~y24); ws = date(int(lo[:4]), int(lo[4:6]), int(lo[6:])); P, T = [], []
    while ws.strftime("%Y%m%d") <= hi:
        a_, b_ = ws.strftime("%Y%m%d"), (ws + timedelta(days=7)).strftime("%Y%m%d")
        te = np.where((season != "playoffs") & (dates >= a_) & (dates < b_) & (dates <= hi))[0]
        if len(te):
            P.append(ns["predict2"](ns["fit2"](np.where(pool & (dates < a_))[0], l2), te)); T.append(te)
        ws += timedelta(days=7)
    T = np.concatenate(T); P = np.vstack(P)
    return (Y[T][np.arange(len(T)), P.argmax(1)] == 1).mean(), -np.log((P * Y[T]).sum(1)).mean(), len(T)


import pregame_model as pm
FB = pm.FEATURES.index("fb_rate_shrunk"); MINS = pm.FEATURES.index("minutes_per_game")
def weekly_P(ns, l2, lo, hi):
    pool = (season != "playoffs") & ~y24; ws = date(int(lo[:4]), int(lo[4:6]), int(lo[6:])); P, T = [], []
    while ws.strftime("%Y%m%d") <= hi:
        a_, b_ = ws.strftime("%Y%m%d"), (ws + timedelta(days=7)).strftime("%Y%m%d")
        te = np.where((season != "playoffs") & (dates >= a_) & (dates < b_) & (dates <= hi))[0]
        if len(te):
            P.append(ns["predict2"](ns["fit2"](np.where(pool & (dates < a_))[0], l2), te)); T.append(te)
        ws += timedelta(days=7)
    return np.vstack(P), np.concatenate(T)
def weekly_P(ns, l2, lo, hi):
    pool = (season != "playoffs") & ~y24; ws = date(int(lo[:4]), int(lo[4:6]), int(lo[6:])); P, T = [], []
    while ws.strftime("%Y%m%d") <= hi:
        a_, b_ = ws.strftime("%Y%m%d"), (ws + timedelta(days=7)).strftime("%Y%m%d")
        te = np.where((season != "playoffs") & (dates >= a_) & (dates < b_) & (dates <= hi))[0]
        if len(te):
            P.append(ns["predict2"](ns["fit2"](np.where(pool & (dates < a_))[0], l2), te)); T.append(te)
        ws += timedelta(days=7)
    return np.vstack(P), np.concatenate(T)
def sc(P, T): return f"{(Y[T][np.arange(len(T)), P.argmax(1)] == 1).mean():6.1%} {-np.log((P * Y[T]).sum(1)).mean():.5f}"



ns, _ = build(None)
home = ns["home"]; FULL = ns["PL"].copy(); TIPc = pm.FEATURES.index("tip_win_prob")
def predict_cur(model, ix):
    team, w, mu, sd = model; PLc = ns["PL"]; out = []
    for k in ix:
        hm = home[k]; ph = float(pm.home_scores_first(team, float(ns["M"][k][hm][0, TIPc])))
        s_ = ((PLc[k] - mu) / sd) @ w; o = np.zeros(10)
        for side, pt in ((hm, ph), (~hm, 1 - ph)):
            e = np.exp(s_[side] - s_[side].max()); o[side] = pt * e / e.sum()
        out.append(o)
    return np.vstack(out)
ns["predict2"] = predict_cur
M_ = ns["M"]; FB_ = pm.FEATURES.index("fb_rate_shrunk")
def post_(P, T):
    out = []
    for p, k in zip(P, T):
        fb = M_[k][:, FB_]; q = 0.75 * p + 0.25 * fb / fb.sum(); out.append(pm.stretch_teams(q, home[k], 1.2))
    return np.array(out)

# ── New ideas (2026-12-04) ─────────────────────────────────────────────────────────
team_first = defaultdict(list)                     # team -> [(date, player_id)] first FG attempt each game
for gid, team, pid in con.execute("SELECT game_id, team, player_id FROM first_shots"):
    if gid in info:
        team_first[team].append((info[gid][0], str(pid)))
for t in team_first: team_first[t].sort()
SA = pm.PLAYER_FEATURES.index("shot_attempts_per36"); PTS = pm.PLAYER_FEATURES.index("points_per_game")
def ideas(window=None, M=5):
    share = np.zeros((len(gids), 10)); conc = np.zeros((len(gids), 10)); rel = np.zeros((len(gids), 10))
    for k, gid in enumerate(gids):
        d, h, a = info[gid]
        s = bf.stored_starters(gid, h, a)
        if not s: continue
        ids = [str(p["player_id"]) for p in (s[h] + s[a])[:10]]
        sides = [(h, range(0, len(s[h]))), (a, range(len(s[h]), min(10, len(s[h]) + len(s[a]))))]
        for team, js in sides:
            prior = [p for dd, p in team_first.get(team, []) if dd < d]
            if window: prior = prior[-window:]
            n = len(prior); cnt = defaultdict(int)
            for p in prior: cnt[p] += 1
            sh = {j: (cnt[ids[j]] + M * 0.2) / (n + M) for j in js}
            c = max(sh.values()) if sh else 0.2
            tot = sum(FULL[k, j, SA] for j in js) or 1
            for j in js:
                share[k, j] = sh[j]; conc[k, j] = sh[j] * c; rel[k, j] = FULL[k, j, SA] / tot
    return share, conc, rel
print("Building new inputs...", flush=True)
sh_all, conc_all, rel = ideas()
sh_10, conc_10, _ = ideas(window=10)
variants = [("current model", None),
            ("+ one-guy teams (share x concentration)", conc_all[:, :, None]),
            ("+ opening share + one-guy", np.stack([sh_all, conc_all], 2)),
            ("+ last-10 opening share", sh_10[:, :, None]),
            ("+ last-10 one-guy", conc_10[:, :, None]),
            ("+ share of tonight's starters' shots", rel[:, :, None])]
print(f"{'':44} {'2026-27 (#1, logloss)':>24} {'Jan-Apr 2026':>22}")
for label, extra in variants:
    ns["PL"] = FULL if extra is None else np.concatenate([FULL, extra], axis=2)
    PA, TA = weekly_P(ns, 0.001, "20261019", max(dates)); PB, TB = weekly_P(ns, 0.001, "20260101", "20260412")
    print(f"{label:44} {sc(post_(PA, TA), TA):>24} {sc(post_(PB, TB), TB):>22}  ({len(TA)} / {len(TB)} games)", flush=True)
