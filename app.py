import csv
import io
import json
import random
from pathlib import Path

import streamlit as st

try:
    from streamlit_sortables import sort_items
    SORTABLES_AVAILABLE = True
except Exception:
    SORTABLES_AVAILABLE = False

from teams import TEAMS, ROSTER_SLOTS, SCORING_CATEGORIES
import roster_logic as RL
import parsers as P

DIR = Path(__file__).parent
st.set_page_config(page_title="All About the Fundies — Mock Draft", page_icon=str(DIR / "logo.png"), layout="wide")

logo_col, title_col = st.columns([1, 6])
with logo_col:
    st.image(str(DIR / "logo.png"), width=90)
with title_col:
    st.markdown("## All About the Fundies — 2027 Custom Mock Draft")

MANAGERS = {t["team"]: t["manager"] for t in TEAMS}
ALL_TEAMS = sorted(MANAGERS.keys())


def team_label(t):
    return f"{t} ({MANAGERS.get(t, '?')})"


# ----------------------------- Bundled defaults -----------------------------

@st.cache_data
def default_draft_order():
    rows = list(csv.DictReader(open(DIR / "draft_order_2027.csv", encoding="utf-8")))
    for r in rows:
        r["round"] = int(r["round"])
        r["slot"] = int(r["slot"])
    return rows


@st.cache_data
def default_adp_pool():
    rows = list(csv.DictReader(open(DIR / "adp.csv", encoding="utf-8")))
    for r in rows:
        r["adp"] = P.apply_adp_override(r["player"], float(r["adp"]))
        r["adp_round"] = P.adp_round_for(r["adp"])
        r["positions"] = P.apply_position_override(r["player"], r["positions"])
    return rows


@st.cache_data
def default_full_player_list():
    return P.parse_full_player_list(open(DIR / "all_players.csv", "rb").read())


@st.cache_data
def default_merged_pool():
    return P.merge_full_pool(default_adp_pool(), default_full_player_list())


@st.cache_data
def default_keeper_workbook_rows():
    return P.parse_keeper_workbook(open(DIR / "keeper_values.xlsx", "rb").read())


@st.cache_data
def default_keeper_selections():
    rows = list(csv.DictReader(open(DIR / "keepers_resolved.csv", encoding="utf-8")))
    return [{"team": r["team"], "round": int(r["round"]), "player": r["player"]} for r in rows]


@st.cache_data
def default_injured_names():
    return P.parse_injury_csvs(
        open(DIR / "injured_taken.csv", "rb").read(),
        open(DIR / "injured_available.csv", "rb").read(),
    )


@st.cache_data
def default_milb_names():
    return P.parse_milb_csvs(
        open(DIR / "minors_taken.csv", "rb").read(),
        open(DIR / "minors_available.csv", "rb").read(),
    )


@st.cache_data
def load_trends():
    return json.load(open(DIR / "team_trends.json", encoding="utf-8"))


@st.cache_data
def load_player_category_profiles():
    return json.load(open(DIR / "player_category_profiles.json", encoding="utf-8"))


@st.cache_data
def load_manager_category_priority():
    return json.load(open(DIR / "manager_category_priority.json", encoding="utf-8"))


TRENDS = load_trends()
PLAYER_CATEGORY_PROFILES = load_player_category_profiles()
MANAGER_CATEGORY_PRIORITY = load_manager_category_priority()
HIT_CATEGORY_LIST = ["HR", "R", "RBI", "SB", "AVG", "OPS"]
PIT_CATEGORY_LIST = ["HLD", "SV", "ERA", "K/9", "BB/BF", "WHIP", "WQCS"]

POS_MAP = {"LF": "OF", "CF": "OF", "RF": "OF", "OF": "OF", "DH": "UT", "INF": "UT", "UT": "UT",
           "SP": "SP", "RP": "RP", "P": "SP", "C": "C", "1B": "1B", "2B": "2B", "3B": "3B", "SS": "SS"}

POS_COLOR = {
    "C": "#1f8a70", "1B": "#c0392b", "2B": "#d35400", "3B": "#7d3c98", "SS": "#5b2c6f",
    "OF": "#2874a6", "UT": "#616a6b", "SP": "#b7950b", "RP": "#935116",
}


def primary_position(positions_str):
    toks = [t.strip() for t in positions_str.split(",") if t.strip()]
    specific = [POS_MAP.get(t) for t in toks if POS_MAP.get(t) and POS_MAP.get(t) != "UT"]
    if specific:
        return specific[0]
    for t in toks:
        if POS_MAP.get(t):
            return POS_MAP[t]
    return "UT"


def render_draft_grid():
    slot_order = st.session_state.slot_order
    board_by_round_slot = {(b["round"], b["slot"]): b for b in st.session_state.board}
    keeper_by_round_slot = {}
    for k in st.session_state.get("keeper_placements", []):
        team = k["team"]
        slot_idx = slot_order.index(team) + 1 if team in slot_order else None
        if slot_idx is not None:
            keeper_by_round_slot[(k["actual_round"], slot_idx)] = k

    made_rounds = [b["round"] for b in st.session_state.board]
    seq = st.session_state.get("pick_sequence", [])
    idx = st.session_state.get("idx", 0)
    upcoming_round = seq[idx]["round"] if idx < len(seq) else None

    if not made_rounds and upcoming_round is None:
        st.info("Draft hasn't started yet — keepers are already on the rosters, check the Team Rosters tab.")
        return

    max_made = max(made_rounds, default=0)
    # Always show at least one full round beyond wherever the draft currently stands.
    show_through = max(max_made, upcoming_round or 0) + 1
    show_through = min(show_through, 25)

    html = ['<div style="width:100%;max-width:100%;overflow-x:auto;">']
    html.append('<table style="border-collapse:separate;border-spacing:3px;font-family:sans-serif;table-layout:fixed;">')
    html.append("<tr>")
    for team in slot_order:
        html.append(
            f'<th style="background:#2b2b2b;color:#fff;padding:5px;border-radius:5px;'
            f'width:100px;font-size:10px;text-align:left;">{team_label(team)}</th>'
        )
    html.append("</tr>")

    for rnd in range(1, show_through + 1):
        html.append("<tr>")
        for slot_idx, team in enumerate(slot_order, start=1):
            b = board_by_round_slot.get((rnd, slot_idx))
            pick_num = slot_idx if rnd % 2 == 1 else (13 - slot_idx)

            if b is not None:
                pos = primary_position(b.get("positions") or "")
                color = POS_COLOR.get(pos, "#424949")
                badge = ""
                if b["team"] != team:
                    badge = (
                        f'<span style="background:#000;color:#fff;font-size:8px;padding:1px 4px;'
                        f'border-radius:6px;float:right;">{b["team"][:10]}</span>'
                    )
                keeper_star = "⭐" if b["source"] == "keeper" else ""
                flag = ("🚩" if is_injured(b["player"], b.get("mlb_team")) else "") + ("🟢" if is_milb(b["player"], b.get("mlb_team")) else "")
                html.append(
                    f'<td style="background:{color};color:#fff;padding:4px;border-radius:5px;'
                    f'width:100px;vertical-align:top;font-size:10px;">'
                    f'<div>{rnd}-{pick_num}{badge}</div>'
                    f'<div style="font-weight:bold;font-size:11px;">{keeper_star}{b["player"]} {flag}</div>'
                    f'<div style="font-size:9px;opacity:0.85;">{pos} — {b.get("mlb_team") or ""}</div>'
                    f'</td>'
                )
                continue

            # Not drafted yet — but a future keeper's identity is already
            # known in advance, so show it rather than leaving it blank.
            k = keeper_by_round_slot.get((rnd, slot_idx))
            if k is not None:
                html.append(
                    f'<td style="background:#333;color:#ddd;padding:4px;border-radius:5px;'
                    f'width:100px;vertical-align:top;font-size:10px;border:1px dashed #666;">'
                    f'<div>{rnd}-{pick_num}</div>'
                    f'<div style="font-weight:bold;font-size:11px;">⭐ {k["player"]}</div>'
                    f'<div style="font-size:9px;opacity:0.7;">upcoming keeper</div>'
                    f'</td>'
                )
                continue

            html.append(
                f'<td style="background:#1a1a1a;border-radius:5px;width:100px;height:50px;'
                f'vertical-align:top;font-size:9px;color:#777;padding:4px;">{rnd}-{pick_num}</td>'
            )
        html.append("</tr>")
    html.append("</table></div>")
    st.markdown("".join(html), unsafe_allow_html=True)

def round_bucket(r):
    if r <= 5: return "1-5"
    if r <= 10: return "6-10"
    if r <= 15: return "11-15"
    if r <= 20: return "16-20"
    return "21-25"


# Which roster-slot labels count toward "need" for a given position category.
# UT/RES are deliberately excluded — they're generic overflow, not a signal
# that a position is actually needed.
NEED_LABELS = {
    "C": ["C"], "1B": ["1B", "INF"], "2B": ["2B", "INF"], "3B": ["3B", "INF"], "SS": ["SS", "INF"],
    "OF": ["OF"], "SP": ["SP", "P"], "RP": ["RP", "P"],
}
CAPACITY_BY_LABEL = {}
for _sid, _label in ROSTER_SLOTS:
    CAPACITY_BY_LABEL[_label] = CAPACITY_BY_LABEL.get(_label, 0) + 1


def need_ratio(team_roster, pos_category):
    labels = NEED_LABELS.get(pos_category)
    if not labels:
        return 1.0
    total = sum(CAPACITY_BY_LABEL.get(l, 0) for l in labels)
    if total == 0:
        return 0.5
    open_count = sum(
        1 for sid, label in ROSTER_SLOTS
        if label in labels and team_roster.get(sid) is None
    )
    return max(open_count / total, 0.15)  # floor so a full position isn't literally impossible, just discouraged


def open_active_count(team_roster):
    return sum(1 for sid, label in ROSTER_SLOTS if label not in ("IL", "MiLB") and team_roster.get(sid) is None)


# --------------------- Category-based drafting (guides everyone) ---------------------
# Real 2024-2026 draft history, recency-weighted (3x/2x/1x), shows each manager
# leans toward certain scoring categories (see MANAGER_CATEGORY_PRIORITY). Every
# team's live category coverage — starting from their keepers, updated as picks
# happen — is tracked here and used to pull auto-picks toward categories a team
# still needs and away from ones already well covered, the same way roster-slot
# need already works for positions.
CATEGORY_NEED_SCALE = 0.5   # how strongly need+priority alignment shifts a pick's odds
CATEGORY_BONUS_FLOOR = 0.2
CATEGORY_BONUS_CEILING = 4.0


def team_category_totals(team):
    """Live cumulative category z-score for everything currently on this
    team's roster (keepers included) — recomputed on demand so it's always
    in sync with team_rosters, no separate state to keep updated by hand.
    """
    totals = {}
    roster = st.session_state.team_rosters.get(team, {})
    for entry in roster.values():
        if not entry:
            continue
        prof = PLAYER_CATEGORY_PROFILES.get(entry["player"])
        if not prof:
            continue
        for cat, val in prof["z"].items():
            totals[cat] = totals.get(cat, 0.0) + val
    return totals


def category_need_factor(cumulative):
    """1.0 when a category is still weak/uncovered, shrinking toward 0 the
    more a team has already stacked in it — same diminishing-returns shape
    as positional need_ratio, just continuous instead of slot-counted.
    """
    return 1.0 / (1.0 + max(0.0, cumulative))


def category_bonus(team, candidate_profile, totals):
    """How well a candidate's own category strengths line up with what this
    manager historically prioritizes AND what their roster still needs.
    Returns a multiplier: >1 encourages the pick, <1 discourages it, 1.0
    if we simply don't have a profile for this player (no opinion).
    """
    if not candidate_profile:
        return 1.0
    priorities = MANAGER_CATEGORY_PRIORITY.get(team, {})
    weighted = 0.0
    for cat, player_z in candidate_profile["z"].items():
        pri = priorities.get(cat, 0.0)
        need = category_need_factor(totals.get(cat, 0.0))
        weighted += pri * need * player_z
    return min(CATEGORY_BONUS_CEILING, max(CATEGORY_BONUS_FLOOR, 1.0 + CATEGORY_NEED_SCALE * weighted))


def category_coverage_labels(team):
    """For the on-screen guidance panel: a Strong/Average/Weak read on each
    category this team's own manager actually cares about, so a human
    picking can see the same signal the auto-draft logic uses."""
    totals = team_category_totals(team)
    priorities = MANAGER_CATEGORY_PRIORITY.get(team, {})
    rows = []
    for cat_list, kind in [(HIT_CATEGORY_LIST, "Hitting"), (PIT_CATEGORY_LIST, "Pitching")]:
        for cat in cat_list:
            pri = priorities.get(cat, 0.0)
            if abs(pri) < 0.15:
                continue  # not a category this manager has shown a real lean on
            total = totals.get(cat, 0.0)
            label = "Strong" if total > 1.5 else ("Building" if total > 0 else "Weak")
            rows.append((kind, cat, pri, total, label))
    return rows


def open_count_for_label(team_roster, target_label):
    return sum(1 for sid, label in ROSTER_SLOTS if label == target_label and team_roster.get(sid) is None)


# A player is only "worth" stashing on IL if they're a real, established
# name — not just anyone hurt. MiLB stashing has no such gate: the whole
# point of a prospect slot is speculative upside regardless of team depth.
# Real historical skew (2024-2026 drafts): late rounds see a sharp jump in
# picks age 24-or-younger — 8% in rounds 1-15, 19% in 16-20, 32% in 21-25 —
# reflecting managers speculating on future keeper stashes rather than
# drafting the best immediately-useful veteran. Modeled as a scoring bonus
# for young players, scaled to roughly match the observed jump.
YOUTH_STASH_BONUS = {"16-20": 2.0, "21-25": 3.5}
YOUTH_AGE_CUTOFF = 24


def youth_bonus(age, bucket):
    mult = YOUTH_STASH_BONUS.get(bucket)
    if mult and age is not None and age <= YOUTH_AGE_CUTOFF:
        return mult
    return 1.0


IL_QUALITY_ADP_THRESHOLD = 150
# Teams with fewer total picks (due to trades) can't afford to burn one on
# a speculative IL stash — only teams with real pick depth bother.
IL_MIN_TEAM_PICKS_TO_BOTHER = 24

# Real-world MLB team fandom, but ONLY where 2024-2026 draft history actually
# shows a manager over-drafting that team's players vs. league rate — not
# just where the manager says they're a fan. Several stated fans (Joe/Mets,
# John/Mets, Blake/Yankees, Kody/Diamondbacks) draft that team at or below
# league rate and are deliberately left out. Ratio = that manager's rate of
# drafting the team's players, pooled across all 3 years, divided by the
# league-wide rate for that team over the same years.
FANDOM_BIAS = {
    "Acuna & Friends": {"mlb_team": "ATL", "ratio": 3.99},
    "Lightning McLean": {"mlb_team": "NYM", "ratio": 3.57},
    "Cruz Control": {"mlb_team": "PHI", "ratio": 2.68},
    "Ball Knower": {"mlb_team": "SD", "ratio": 2.98},
    "Moonlight Graham": {"mlb_team": "BOS", "ratio": 2.86},
    "My Filipina \u2764\ufe0f's Dried Fish": {"mlb_team": "NYM", "ratio": 3.37},
    "New York No Sox": {"mlb_team": "NYM", "ratio": 1.81},
}

# Billy's specific attachment to Francisco Lindor is stronger and more
# specific than general Mets fandom (Lindor only shows up once in 3 years
# of history — Round 2, 2026 — consistent with already owning him as a
# long-standing keeper before that and re-drafting him when lost). He'll
# take Lindor almost any time available, but never with his own Round 1 pick.
LINDOR_LOYALTY_TEAM = "My Filipina \u2764\ufe0f's Dried Fish"
LINDOR_PLAYER_NAME = "Francisco Lindor"

# Players who've been kept at Round 1 three years running (the round-1
# "floor" — can't move up further) — but a manager holding the literal
# 1st-overall pick himself has no reason to spend a keeper slot on a player
# he'd draft with that pick anyway. He only actually keeps them when he
# ISN'T picking 1st overall that year (verified against 2024-2026 history:
# Ronald Acuna Jr. for Acuna & Friends, drafted Round 1 by that team all
# three years). Note: Bobby Witt Jr. shows the same 3-year Round-1 pattern
# for For Whom Skubal Tolls, but he's separately marked as an ineligible
# keeper league-wide (see INELIGIBLE_KEEPERS in parsers.py) — that rule
# wins, so he's deliberately left out here.
ROUND1_KEEPER_LOYALTY = {
    "Acuna & Friends": "Ronald Acuna Jr.",
}


def should_keep_round1_loyalty_player(team):
    """True if this team's round-1 loyalty player (see above) should be
    kept this year — i.e. the team does NOT hold the literal 1st overall
    pick themselves. If they traded their own 1-1 pick away entirely,
    they still need the keeper since they have no natural path to that
    player otherwise.
    """
    if team not in ROUND1_KEEPER_LOYALTY:
        return False
    slot_order = st.session_state.slot_order
    if team not in slot_order:
        return True
    if slot_order.index(team) != 0:
        return True  # not assigned the 1st overall slot at all
    r1_slot1 = next((r for r in st.session_state.draft_order if r["round"] == 1 and r["slot"] == 1), None)
    return not (r1_slot1 and r1_slot1["team"] == team)


def fandom_multiplier(team, mlb_team):
    bias = FANDOM_BIAS.get(team)
    if bias and mlb_team == bias["mlb_team"]:
        return bias["ratio"]
    return 1.0


def adp_exponent(round_num):
    """Real drafts are near-pure best-player-available in the opening
    rounds — a rank-7 ADP player essentially never goes ahead of the top
    few names. The gentle 1/(rank+1) curve alone doesn't suppress that tail
    enough, so early rounds get a much steeper decay; it relaxes back to
    the normal curve by the time roster construction genuinely starts
    mattering more than raw talent."""
    if round_num <= 3:
        return 3.5
    if round_num <= 6:
        return 2.0
    return 1.0


def flavor_strength(round_num):
    """How much weight the 'flavor' factors (category fit, fandom) get.
    0 in the first few rounds — nobody passes on a top-3 player because of
    team category needs or which team a guy plays for — ramping to full
    strength by around round 8, where real managers start balancing needs."""
    return min(1.0, max(0.0, (round_num - 3) / 5.0))


def auto_pick(team, round_num, available):
    if team == LINDOR_LOYALTY_TEAM and round_num > 1:
        lindor = next((p for p in available if p["player"] == LINDOR_PLAYER_NAME), None)
        if lindor is not None:
            return lindor

    bucket = round_bucket(round_num)
    weights = TRENDS["teams"].get(team, {}).get(bucket) or TRENDS["league"].get(bucket, {})
    team_roster = st.session_state.team_rosters[team]

    if open_active_count(team_roster) <= 0:
        # Every active/bench spot is full — the only slots left are IL/MiLB.
        il_open = open_count_for_label(team_roster, "IL")
        milb_open = open_count_for_label(team_roster, "MiLB")
        team_total_picks = st.session_state.team_pick_counts.get(team, 0)
        consider_il = il_open > 0 and team_total_picks >= IL_MIN_TEAM_PICKS_TO_BOTHER

        candidates = []
        if consider_il:
            candidates += [
                p for p in available
                if is_injured(p["player"], p["mlb_team"]) and p["adp"] <= IL_QUALITY_ADP_THRESHOLD
            ]
        if milb_open > 0:
            candidates += [p for p in available if is_milb(p["player"], p["mlb_team"])]
        # de-dupe (a player could in theory match both)
        seen = set()
        deduped = []
        for p in candidates:
            if p["player"] not in seen:
                seen.add(p["player"])
                deduped.append(p)
        deduped.sort(key=lambda p: p["adp"])
        window = deduped[:15] if deduped else available[:15]
    else:
        window = available[:15]

    scored = []
    cat_totals = team_category_totals(team)
    flavor = flavor_strength(round_num)
    exponent = adp_exponent(round_num)
    for rank, p in enumerate(window):
        pos = primary_position(p["positions"])
        pos_w = weights.get(pos, 0.03)
        need_w = need_ratio(team_roster, pos)
        adp_w = 1.0 / ((rank + 1) ** exponent)
        age_w = youth_bonus(p.get("age"), bucket)
        fandom_w_raw = fandom_multiplier(team, p.get("mlb_team"))
        cat_w_raw = category_bonus(team, PLAYER_CATEGORY_PROFILES.get(p["player"]), cat_totals)
        fandom_w = 1.0 + flavor * (fandom_w_raw - 1.0)
        cat_w = 1.0 + flavor * (cat_w_raw - 1.0)
        scored.append(pos_w * need_w * adp_w * age_w * fandom_w * cat_w + 0.0001)
    total = sum(scored)
    probs = [s / total for s in scored]
    return random.choices(window, weights=probs, k=1)[0]


def lookup_player_meta(name):
    """Best-effort (positions, mlb_team) lookup for a player we don't have a
    full pool row for (i.e. keepers) — checks the ADP pool, then the keeper
    workbook if one's been uploaded."""
    for p in st.session_state.adp_all:
        if p["player"] == name:
            return p["positions"], p["mlb_team"]
    if st.session_state.keeper_workbook_rows:
        for r in st.session_state.keeper_workbook_rows:
            if r["player"] == name:
                return r.get("position") or "", r.get("mlb_team")
    return "", None


# ------------------------------- Session init -------------------------------

def init_state():
    ss = st.session_state
    ss.setdefault("draft_order", default_draft_order())
    ss.setdefault("base_draft_order", default_draft_order())
    ss.setdefault("slot_order", P.slot_order_from_draft_order(default_draft_order()))
    ss.setdefault("order_staging", list(ss["slot_order"]))
    ss.setdefault("adp_ranked", default_adp_pool())
    ss.setdefault("full_player_rows", default_full_player_list())
    ss.setdefault("adp_all", None)
    ss.setdefault("injured_names", default_injured_names())
    ss.setdefault("milb_names", default_milb_names())
    ss.setdefault("keeper_workbook_rows", default_keeper_workbook_rows())
    ss.setdefault("keeper_selections", [])
    ss.setdefault("keeper_ui_version", 0)
    ss.setdefault("order_ui_version", 0)
    ss.setdefault("pick_sequence", None)
    ss.setdefault("user_team", None)
    ss.setdefault("idx", 0)
    ss.setdefault("board", [])
    ss.setdefault("pool", None)
    ss.setdefault("team_rosters", None)
    ss.setdefault("team_overflow", None)


init_state()
if st.session_state.adp_all is None:
    st.session_state.adp_all = P.merge_full_pool(st.session_state.adp_ranked, st.session_state.full_player_rows)


def file_is_new(upload_key, file_bytes):
    """Streamlit keeps an uploaded file's value across every rerun until the
    user removes it, so any upload handler that just checks 'is not None'
    re-processes (and re-resets the draft) on every unrelated interaction
    elsewhere in the app. Guard every uploader with this instead."""
    h = hash(file_bytes)
    if st.session_state.get(f"_filehash_{upload_key}") == h:
        return False
    st.session_state[f"_filehash_{upload_key}"] = h
    return True


def rebuild_pool():
    st.session_state.adp_all = P.merge_full_pool(st.session_state.adp_ranked, st.session_state.full_player_rows)


def rebuild_pick_sequence():
    status_by_player = {r["player"]: r["drafted_or_claimed"] for r in (st.session_state.keeper_workbook_rows or [])}
    placements, violations = P.assign_keepers_to_slots(
        st.session_state.draft_order, st.session_state.keeper_selections, player_status=status_by_player
    )
    st.session_state.keeper_placements = placements
    st.session_state.keeper_violations = violations
    st.session_state.pick_sequence = P.build_pick_sequence(st.session_state.draft_order, placements)
    counts = {}
    for p in st.session_state.pick_sequence:
        counts[p["team"]] = counts.get(p["team"], 0) + 1
    st.session_state.team_pick_counts = counts


def is_injured(name, team=None):
    return _match_flag(name, team, st.session_state.injured_names)


def is_milb(name, team=None):
    return _match_flag(name, team, st.session_state.milb_names)


def _match_flag(name, team, entries):
    """entries is a set of (name, team) tuples. Requires team match when we
    have one (to avoid false positives like two different 'Jose Ramirez's);
    falls back to name-only when team is unknown (e.g. keeper picks) but only
    if that name is unambiguous in the source list.
    """
    if team:
        if (name, team) in entries:
            return True
        return False
    candidates = [e for e in entries if e[0] == name]
    return len(candidates) == 1


def slot_a_pick(team, player, mlb_team, positions_str):
    roster = st.session_state.team_rosters[team]
    open_slots = [(sid, label) for sid, label in ROSTER_SLOTS if roster[sid] is None]
    injured = is_injured(player, mlb_team)
    milb = is_milb(player, mlb_team)
    slot_id = RL.choose_best_slot(open_slots, positions_str, injured=injured, milb=milb)
    if slot_id is None:
        st.session_state.team_overflow[team].append({"player": player, "mlb_team": mlb_team, "positions": positions_str})
    else:
        roster[slot_id] = {"player": player, "mlb_team": mlb_team}


def populate_keeper_rosters():
    """Slot every keeper onto its team's roster immediately — keepers are
    locked in before the draft even starts, so they should be visible on
    Team Rosters right away, not only once the draft sequence reaches them.
    """
    for k in st.session_state.keeper_placements:
        positions_str, mlb_team = lookup_player_meta(k["player"])
        slot_a_pick(k["team"], k["player"], mlb_team, positions_str)


def reset_draft(clear_team=False):
    st.session_state.idx = 0
    st.session_state.board = []
    st.session_state.team_rosters = {team: {sid: None for sid, _ in ROSTER_SLOTS} for team in ALL_TEAMS}
    st.session_state.team_overflow = {team: [] for team in ALL_TEAMS}
    if clear_team:
        st.session_state.user_team = None
    rebuild_pick_sequence()
    # Only remove ACTUALLY-placed keepers from the pool — a keeper that
    # violated a rule (see keeper_violations) never became a real keeper,
    # so it stays draftable like anyone else.
    kept_names = {p["player"] for p in st.session_state.keeper_placements}
    st.session_state.pool = [p for p in st.session_state.adp_all if p["player"] not in kept_names]
    populate_keeper_rosters()


if st.session_state.pool is None:
    reset_draft()


def remove_from_pool(name):
    st.session_state.pool = [p for p in st.session_state.pool if p["player"] != name]


def advance_auto_and_keepers():
    seq = st.session_state.pick_sequence
    while st.session_state.idx < len(seq):
        pick = seq[st.session_state.idx]
        if pick["is_keeper"]:
            # Already slotted onto the roster in populate_keeper_rosters() —
            # just log it to the draft board and move on.
            positions_str, mlb_team = lookup_player_meta(pick["keeper_player"])
            st.session_state.board.append({**pick, "player": pick["keeper_player"], "mlb_team": mlb_team, "positions": positions_str, "adp": None, "source": "keeper"})
            st.session_state.idx += 1
            continue
        if pick["team"] == st.session_state.user_team:
            return
        if not st.session_state.pool:
            break
        chosen = auto_pick(pick["team"], pick["round"], st.session_state.pool)
        st.session_state.board.append({**pick, "player": chosen["player"], "mlb_team": chosen["mlb_team"], "positions": chosen["positions"], "adp": chosen["adp"], "source": "auto"})
        slot_a_pick(pick["team"], chosen["player"], chosen["mlb_team"], chosen["positions"])
        remove_from_pool(chosen["player"])
        st.session_state.idx += 1


# ---------------------------------- Tabs -----------------------------------

with st.expander("📋 How to use this app / things to know", expanded=False):
    st.markdown(
        "**Order of operations:**\n"
        "1. **Draft Order tab** — set this first, since it can change who's projected to be kept "
        "(e.g. a manager who'd draft their favorite player anyway with the 1st overall pick won't "
        "keep them there, but will if picking anywhere else).\n"
        "2. **Keepers tab** — set each team's 4 keepers (or upload a saved keeper picks file). "
        "A draft can't start until every keeper conflict is resolved.\n"
        "3. **Draft tab** — choose your team and hit Start. Every other team auto-drafts using real "
        "manager tendencies — position history, roster need, ADP, a late-round keeper-stash bias, "
        "and (for a few managers where the data actually backs it up) real MLB team fandom.\n"
        "4. **League Documents tab** — only needed if something changed: a new draft order PDF, "
        "updated ADP, new injury/MiLB lists, etc. Uploading any of these restarts the draft.\n\n"
        "**Good to know:**\n"
        "- Keepers pull the top ADP-ranked players out of the draftable pool *before* the draft "
        "starts — so early live picks that look like reaches (e.g. a player going 3rd overall "
        "despite an ADP in the high teens) are usually just the best player left once several "
        "true top-15 players are already someone's keeper.\n"
        "- 🚩 = injured, 🟢 = MiLB-eligible, ⭐ = keeper pick.\n"
        "- The Grid tab shows the board Fantrax-style — fixed draft-slot columns, with a badge "
        "whenever a pick has actually been traded to a different team.\n"
        "- Export buttons (bottom of the Draft tab) save the full board and every team's roster "
        "as CSV once you're done."
    )

tab_order, tab_keepers, tab_draft, tab_docs = st.tabs(["🔀 Draft Order", "⭐ Keepers", "Draft", "📄 League Documents"])

# ---------------------------- Draft Order tab -------------------------------

with tab_order:
    st.header("Set Draft Order")
    st.write("This is the actual snake draft order — a plain 1-12 list, no round reversal. "
             "Pick a team below and the position you want it at; everyone between its old and "
             "new spot shifts to make room, same as dragging it there. Every trade stays attached "
             "to the team that made it — if a team traded away their Round 5 pick, that's still "
             "true no matter which spot they move to here. Set this first: it affects who's "
             "projected to be kept (e.g. a manager who'd draft their favorite player anyway with "
             "the 1st overall pick won't keep them there, but will if picking anywhere else) — so "
             "get the order right before setting keepers.")

    staging = st.session_state.order_staging

    if SORTABLES_AVAILABLE:
        st.caption("Drag a box up or down to move that team — everyone else shifts to make room.")
        # Numbers are drawn with CSS counters keyed to each box's actual DOM
        # position, not baked into the label text — so they stay 1-12 top to
        # bottom and relabel live as boxes move, instead of following the
        # team that was dragged.
        numbering_style = """
        .sortable-component { counter-reset: pick-number; }
        .sortable-item {
            counter-increment: pick-number;
            position: relative;
            padding-left: 2.75rem !important;
        }
        .sortable-item::before {
            content: counter(pick-number) ".";
            position: absolute;
            left: 0.9rem;
            top: 50%;
            transform: translateY(-50%);
            font-weight: 700;
            opacity: 0.85;
        }
        """
        label_to_team = {team_label(t): t for t in staging}
        labels = list(label_to_team.keys())
        sorted_labels = sort_items(
            labels, direction="vertical", key="order_sortable",
            custom_style=numbering_style
        )
        new_staging = [label_to_team[l] for l in sorted_labels]
        if new_staging != staging:
            st.session_state.order_staging = new_staging
            staging = new_staging
    else:
        # Fallback if the drag-list component isn't available this session —
        # still lets you move any team to any position in one step.
        def _sync_move_to_position():
            chosen_team = st.session_state["move_team_select"]
            st.session_state["move_to_position"] = staging.index(chosen_team) + 1

        if "move_team_select" not in st.session_state:
            st.session_state["move_team_select"] = staging[0]
        if "move_to_position" not in st.session_state:
            st.session_state["move_to_position"] = staging.index(st.session_state["move_team_select"]) + 1

        move_cols = st.columns([3, 2, 1])
        with move_cols[0]:
            move_team = st.selectbox(
                "Team to move", staging, format_func=team_label,
                key="move_team_select", on_change=_sync_move_to_position
            )
        with move_cols[1]:
            move_to = st.number_input(
                "Move to position", min_value=1, max_value=12, key="move_to_position"
            )
        with move_cols[2]:
            st.write("")
            st.write("")
            if st.button("Move"):
                staging.remove(move_team)
                staging.insert(int(move_to) - 1, move_team)
                st.session_state.order_staging = staging
                st.rerun()

        st.write("**Current order:**")
        for i, team in enumerate(staging):
            st.write(f"{i + 1}. {team_label(team)}")

    if st.button("Apply New Draft Order", type="primary"):
        st.session_state.draft_order = P.rebuild_draft_order_with_new_slots(
            st.session_state.base_draft_order, staging
        )
        st.session_state.slot_order = list(staging)
        # A new draft order can change who should default to a round-1
        # loyalty keeper (see should_keep_round1_loyalty_player) — bump
        # this so any keeper dropdowns still on their default (never
        # explicitly applied) re-render instead of keeping stale values.
        st.session_state.keeper_ui_version += 1
        reset_draft(clear_team=True)
        st.success("Draft order updated — draft board reset.")
        st.rerun()

    st.divider()
    st.caption("Already decided your draft order before? Upload a previously-saved order file "
               "instead of moving teams one at a time.")
    saved_order_file = st.file_uploader("Saved draft order (CSV)", type=["csv"], key="saved_draft_order_upload")
    if saved_order_file is not None and file_is_new("saved_draft_order_upload", saved_order_file.getvalue()):
        try:
            loaded_order = P.parse_saved_draft_order(saved_order_file.getvalue(), ALL_TEAMS)
            st.session_state.draft_order = P.rebuild_draft_order_with_new_slots(
                st.session_state.base_draft_order, loaded_order
            )
            st.session_state.slot_order = loaded_order
            st.session_state.order_staging = list(loaded_order)
            st.session_state.keeper_ui_version += 1
            reset_draft(clear_team=True)
            st.success("Draft order restored — draft board reset.")
            st.rerun()
        except Exception as e:
            st.error(f"Couldn't read that file: {e}")

    order_buf = io.StringIO()
    w = csv.writer(order_buf)
    w.writerow(["pick", "team"])
    for i, team in enumerate(staging, start=1):
        w.writerow([i, team])
    st.download_button(
        "⬇️ Save this draft order (CSV)", order_buf.getvalue(),
        file_name="fundies_2027_draft_order.csv", mime="text/csv"
    )



# ------------------------------- Keepers tab --------------------------------

with tab_keepers:
    st.header("Set Keepers")
    st.write("Each team gets exactly 4 keeper slots. Every dropdown is limited to that team's own "
             "rostered players (from the Keeper Values workbook) and shows the round they'd be kept "
             "in. Swap any slot to a different player on that same roster.")

    kf = st.file_uploader("Replace Keeper Values workbook (.xlsx)", type=["xlsx"], key="kw_upload")
    if kf is not None and file_is_new("kw_upload", kf.getvalue()):
        try:
            st.session_state.keeper_workbook_rows = P.parse_keeper_workbook(kf.getvalue())
            st.session_state.keeper_ui_version += 1
            st.success(f"Loaded {len(st.session_state.keeper_workbook_rows)} players with computed keeper rounds.")
        except Exception as e:
            st.error(f"Couldn't read that workbook: {e}")

    st.divider()
    st.caption("Already decided your keepers before? Upload a previously-saved picks file to "
               "restore them instead of re-picking from the dropdowns below.")
    saved_kf = st.file_uploader("Saved keeper picks (CSV)", type=["csv"], key="saved_keepers_upload")
    if saved_kf is not None and file_is_new("saved_keepers_upload", saved_kf.getvalue()):
        try:
            loaded = P.parse_saved_keeper_picks(saved_kf.getvalue())
            if not loaded:
                st.error("That file didn't have any valid team/round/player rows.")
            else:
                st.session_state.keeper_selections = loaded
                st.session_state.keeper_ui_version += 1
                reset_draft(clear_team=False)
                st.success(f"Restored {len(loaded)} saved keeper picks — draft board reset.")
                st.rerun()
        except Exception as e:
            st.error(f"Couldn't read that file: {e}")

    rows = st.session_state.keeper_workbook_rows
    if not rows:
        st.error("No keeper workbook loaded — upload one above.")
        rows = []

    current = {}
    for k in st.session_state.keeper_selections:
        current.setdefault(k["team"], []).append(k)

    status_by_player = {r["player"]: r["drafted_or_claimed"] for r in rows}

    new_selection = []
    any_duplicates = False
    for team in ALL_TEAMS:
        team_rows = sorted(
            [r for r in rows if r["team"] == team and r["player"] not in P.INELIGIBLE_KEEPERS],
            key=lambda r: r["keeper_round"]
        )
        if not team_rows:
            continue

        def opt_label(r):
            return f"{r['player']} — Round {r['keeper_round']} ({r['position']}, {r['status']})"

        options = [opt_label(r) for r in team_rows]
        team_current = sorted(current.get(team, []), key=lambda k: k["round"])
        if not team_current:
            # No real selection applied yet — project a plausible default
            # instead of just taking the top 4 by round (which can suggest
            # impossible combinations, like two Round 1 keepers).
            projected = P.project_likely_keepers(team, team_rows, st.session_state.draft_order, status_by_player)

            # A round-1 loyalty player (see ROUND1_KEEPER_LOYALTY) isn't
            # about Keeper Value at all — force them in when the condition
            # applies, dropping the current lowest-value projected pick to
            # make room, unless they're not even a valid candidate this year.
            if should_keep_round1_loyalty_player(team):
                loyalty_player = ROUND1_KEEPER_LOYALTY[team]
                already_in = any(r["player"] == loyalty_player for r in projected)
                loyalty_row = next((r for r in team_rows if r["player"] == loyalty_player), None)
                if loyalty_row and not already_in:
                    if len(projected) >= 4:
                        projected = projected[:3]
                    projected = [loyalty_row] + projected

            team_current = [{"round": r["keeper_round"], "player": r["player"]} for r in projected]

        with st.expander(f"{team_label(team)}"):
            chosen_players = []
            used_defaults = set()
            cols = st.columns(4)
            for i in range(4):
                default_idx = None
                if i < len(team_current):
                    match = next((j for j, r in enumerate(team_rows) if r["player"] == team_current[i]["player"]), None)
                    if match is not None and match not in used_defaults:
                        default_idx = match
                if default_idx is None:
                    default_idx = next((j for j in range(len(team_rows)) if j not in used_defaults), 0)
                used_defaults.add(default_idx)
                with cols[i]:
                    sel = st.selectbox(f"Keeper {i+1}", options, index=default_idx, key=f"keeper_{team}_{i}_{st.session_state.keeper_ui_version}")
                chosen_row = team_rows[options.index(sel)]
                chosen_players.append(chosen_row)
                new_selection.append({"team": team, "round": chosen_row["keeper_round"], "player": chosen_row["player"]})

            names = [p["player"] for p in chosen_players]
            if len(set(names)) != len(names):
                any_duplicates = True
                st.warning("You've selected the same player in more than one slot for this team.")

    st.divider()
    col_apply, col_export = st.columns(2)
    with col_apply:
        if st.button("Apply Keeper Selections", type="primary", disabled=any_duplicates):
            st.session_state.keeper_selections = new_selection
            reset_draft(clear_team=False)
            st.success("Keepers updated — draft board reset.")
            st.rerun()
    with col_export:
        export_buf = io.StringIO()
        w = csv.writer(export_buf)
        w.writerow(["team", "round", "player"])
        for k in new_selection:
            w.writerow([k["team"], k["round"], k["player"]])
        st.download_button(
            "⬇️ Save these keeper picks (CSV)", export_buf.getvalue(),
            file_name="fundies_keeper_picks.csv", mime="text/csv"
        )
    if any_duplicates:
        st.caption("Fix the duplicate player(s) above before applying.")

    if st.session_state.get("keeper_violations"):
        st.error(
            "⚠️ These keeper conflicts must be fixed before a draft can be started — "
            "the affected players stay in the draftable pool, not on any roster, until "
            "you resolve them above:\n\n"
            + "\n".join(f"- {v}" for v in st.session_state.keeper_violations)
        )

    with st.expander("Current keeper slot assignments"):
        if "keeper_placements" in st.session_state:
            for k in sorted(st.session_state.keeper_placements, key=lambda x: (x["team"], x["actual_round"])):
                note = "" if k["actual_round"] == k["intended_round"] else f"  ⚠️ waiver bump from Round {k['intended_round']}"
                st.write(f"{k['team']} — Round {k['actual_round']}, Slot {k['slot']} — {k['player']}{note}")


# ---------------------------- League Documents tab ---------------------------

with tab_docs:
    st.header("Replace League Documents")
    st.caption("Uploading any of these regenerates the underlying data and restarts the current mock draft.")

    c1, c2 = st.columns(2)
    with c1:
        do_file = st.file_uploader("Draft order (Fantrax 'By Round' PDF export)", type=["pdf"], key="doc_draftorder")
        if do_file is not None and file_is_new("doc_draftorder", do_file.getvalue()):
            try:
                parsed = P.parse_draft_order_pdf(do_file.getvalue())
                st.session_state.base_draft_order = parsed
                st.session_state.draft_order = parsed
                st.session_state.slot_order = P.slot_order_from_draft_order(parsed)
                st.success("Draft order updated.")
                reset_draft(clear_team=True)
            except Exception as e:
                st.error(str(e))

        adp_file = st.file_uploader("ADP rankings (CSV)", type=["csv"], key="doc_adp")
        if adp_file is not None and file_is_new("doc_adp", adp_file.getvalue()):
            try:
                st.session_state.adp_ranked = P.parse_adp_csv(adp_file.getvalue())
                rebuild_pool()
                st.success(f"ADP updated — {len(st.session_state.adp_ranked)} ranked players "
                           f"(pool now {len(st.session_state.adp_all)} total with the full player list).")
                reset_draft(clear_team=True)
            except Exception as e:
                st.error(str(e))

        full_list_file = st.file_uploader("All Fantrax players (CSV) — full league player pool", type=["csv"], key="doc_full_players")
        if full_list_file is not None and file_is_new("doc_full_players", full_list_file.getvalue()):
            try:
                st.session_state.full_player_rows = P.parse_full_player_list(full_list_file.getvalue())
                rebuild_pool()
                st.success(f"Full player list updated — {len(st.session_state.full_player_rows)} players "
                           f"(pool now {len(st.session_state.adp_all)} total).")
                reset_draft(clear_team=True)
            except Exception as e:
                st.error(str(e))

        roster_file = st.file_uploader("Current rosters (CSV)", type=["csv"], key="doc_rosters")
        if roster_file is not None and file_is_new("doc_rosters", roster_file.getvalue()):
            try:
                st.session_state.rosters = P.parse_rosters_csv(roster_file.getvalue())
                st.success(f"Rosters updated — {len(st.session_state.rosters)} players.")
            except Exception as e:
                st.error(str(e))

    with c2:
        inj_taken = st.file_uploader("Injured — rostered (CSV)", type=["csv"], key="doc_inj_taken")
        inj_avail = st.file_uploader("Injured — free agents (CSV)", type=["csv"], key="doc_inj_avail")
        inj_combined = (inj_taken.getvalue() if inj_taken else b"") + b"|" + (inj_avail.getvalue() if inj_avail else b"")
        if (inj_taken is not None or inj_avail is not None) and file_is_new("doc_injuries", inj_combined):
            try:
                names = P.parse_injury_csvs(
                    inj_taken.getvalue() if inj_taken else None,
                    inj_avail.getvalue() if inj_avail else None,
                )
                st.session_state.injured_names = names
                st.success(f"Injury list updated — {len(names)} players flagged.")
            except Exception as e:
                st.error(str(e))

        milb_taken = st.file_uploader("MiLB-eligible — rostered (CSV)", type=["csv"], key="doc_milb_taken")
        milb_avail = st.file_uploader("MiLB-eligible — available (CSV)", type=["csv"], key="doc_milb_avail")
        milb_combined = (milb_taken.getvalue() if milb_taken else b"") + b"|" + (milb_avail.getvalue() if milb_avail else b"")
        if (milb_taken is not None or milb_avail is not None) and file_is_new("doc_milb", milb_combined):
            try:
                names = P.parse_milb_csvs(
                    milb_taken.getvalue() if milb_taken else None,
                    milb_avail.getvalue() if milb_avail else None,
                )
                st.session_state.milb_names = names
                st.success(f"MiLB list updated — {len(names)} players.")
            except Exception as e:
                st.error(str(e))

    st.divider()
    st.caption(
        "Scoring categories on file (equal weight, all 1.0): "
        + "Hitting — " + ", ".join(SCORING_CATEGORIES["Hitting"])
        + " | Pitching — " + ", ".join(SCORING_CATEGORIES["Pitching"])
        + ". Team min/max requirements haven't been provided yet, so category-aware "
          "draft logic isn't active — auto-picks use position tendency + ADP only."
    )


# -------------------------------- Draft tab ---------------------------------

with tab_draft:
    if st.session_state.user_team is not None:
        advance_auto_and_keepers()

    left, right = st.columns([2, 1])

    with right:
        if st.session_state.user_team is None:
            if not st.session_state.keeper_selections:
                st.warning("⚠️ Set your keepers in the **Keepers** tab before starting a draft — "
                           "pick each team's 4 keepers there, or upload a saved keeper picks file.")
            elif st.session_state.get("keeper_violations"):
                st.error(
                    f"⚠️ {len(st.session_state.keeper_violations)} keeper conflict(s) need to be "
                    "fixed in the **Keepers** tab before you can start a draft — see the details "
                    "there and adjust your selections."
                )
            else:
                st.write("Pick the team you want to control. Every other team auto-drafts using that "
                         "manager's real draft history, layered on ADP. Keepers are already locked in "
                         "on the rosters to the left — check them out before you start.")
                choice = st.selectbox("Your team", ALL_TEAMS, format_func=team_label)
                if st.button("Start Draft", type="primary"):
                    st.session_state.user_team = choice
                    st.rerun()
        else:
            st.subheader("On the Clock")
            seq = st.session_state.pick_sequence
            if st.session_state.idx >= len(seq):
                st.success("Draft complete!")
            else:
                pick = seq[st.session_state.idx]
                pick_in_round = pick["overall"] - (pick["round"] - 1) * 12
                st.markdown(f"**Round {pick['round']}, Pick {pick_in_round}** (overall #{pick['overall']})")
                st.markdown(f"**{team_label(pick['team'])}**")

                if pick["team"] == st.session_state.user_team:
                    with st.expander("📊 Your category coverage", expanded=False):
                        rows = category_coverage_labels(st.session_state.user_team)
                        if not rows:
                            st.caption("No strong category leans on file for your team yet.")
                        else:
                            for kind, cat, pri, total, label in rows:
                                icon = {"Strong": "🟢", "Building": "🟡", "Weak": "🔴"}[label]
                                lean = "you lean into this" if pri > 0 else "you lean away from this"
                                st.write(f"{icon} **{cat}** ({kind}) — {label}, current total {total:+.1f}  _{lean}_")

                    pool = st.session_state.pool
                    pos_options = ["All"] + sorted({primary_position(p["positions"]) for p in pool})
                    pos_filter = st.selectbox("Filter by position", pos_options)
                    status_filter = st.selectbox("Filter by status", ["All", "Injured only", "Minor league eligible only"])
                    search = st.text_input("Search player")

                    filtered = pool
                    if pos_filter != "All":
                        filtered = [p for p in filtered if primary_position(p["positions"]) == pos_filter]
                    if status_filter == "Injured only":
                        filtered = [p for p in filtered if is_injured(p["player"], p["mlb_team"])]
                    elif status_filter == "Minor league eligible only":
                        filtered = [p for p in filtered if is_milb(p["player"], p["mlb_team"])]
                    if search:
                        filtered = [p for p in filtered if search.lower() in p["player"].lower()]
                    filtered = filtered[:40]

                    def opt_label(p):
                        flag = ("🚩" if is_injured(p["player"], p["mlb_team"]) else "") + ("🟢" if is_milb(p["player"], p["mlb_team"]) else "")
                        flag = f" {flag}" if flag else ""
                        return f"{p['player']}{flag} — {p['positions']} — ADP {p['adp']:.1f}"

                    if filtered:
                        sel = st.selectbox("Available players", [opt_label(p) for p in filtered])
                        sel_player = filtered[[opt_label(p) for p in filtered].index(sel)]

                        open_slots = [sid for sid, label in ROSTER_SLOTS if st.session_state.team_rosters[st.session_state.user_team][sid] is None]
                        slot_labels = dict(ROSTER_SLOTS)
                        p_injured = is_injured(sel_player["player"], sel_player["mlb_team"])
                        p_milb = is_milb(sel_player["player"], sel_player["mlb_team"])
                        eligible_slots = [
                            sid for sid in open_slots
                            if RL.can_place(slot_labels[sid], sel_player["positions"], injured=p_injured, milb=p_milb)
                        ]
                        if not eligible_slots:
                            st.warning("No open roster slot fits this player.")
                        else:
                            slot_choice = st.selectbox("Roster slot", eligible_slots, format_func=lambda s: f"{s} ({slot_labels[s]})")
                            if st.button("Draft this player", type="primary"):
                                st.session_state.board.append({**pick, "player": sel_player["player"], "mlb_team": sel_player["mlb_team"], "positions": sel_player["positions"], "adp": sel_player["adp"], "source": "user"})
                                st.session_state.team_rosters[st.session_state.user_team][slot_choice] = {"player": sel_player["player"], "mlb_team": sel_player["mlb_team"]}
                                remove_from_pool(sel_player["player"])
                                st.session_state.idx += 1
                                st.rerun()
                    else:
                        st.info("No players match your filters.")

        st.divider()
        if st.button("Reset Draft"):
            reset_draft(clear_team=True)
            st.rerun()

        st.divider()
        st.caption("Export")
        if st.session_state.board:
            board_buf = io.StringIO()
            w = csv.writer(board_buf)
            w.writerow(["overall", "round", "slot", "team", "manager", "player", "mlb_team", "positions", "source"])
            for b in sorted(st.session_state.board, key=lambda x: x["overall"]):
                w.writerow([b["overall"], b["round"], b["slot"], b["team"], MANAGERS.get(b["team"], ""),
                            b["player"], b.get("mlb_team", ""), b.get("positions", ""), b["source"]])
            st.download_button("⬇️ Draft board (CSV)", board_buf.getvalue(), file_name="fundies_2027_mock_draft.csv", mime="text/csv")
        else:
            st.caption("No picks made yet.")

        roster_buf = io.StringIO()
        w = csv.writer(roster_buf)
        w.writerow(["team", "manager", "slot_id", "slot_label", "player", "mlb_team"])
        for team in ALL_TEAMS:
            for sid, label in ROSTER_SLOTS:
                entry = st.session_state.team_rosters[team][sid]
                w.writerow([team, MANAGERS.get(team, ""), sid, label,
                            entry["player"] if entry else "", entry["mlb_team"] if entry else ""])
            for o in st.session_state.team_overflow.get(team, []):
                w.writerow([team, MANAGERS.get(team, ""), "OVERFLOW", "OVERFLOW", o["player"], o["mlb_team"]])
        st.download_button("⬇️ All team rosters (CSV)", roster_buf.getvalue(), file_name="fundies_2027_rosters.csv", mime="text/csv")

    with left:
        tabs2 = st.tabs(["Draft Board", "Grid", "Team Rosters"])
        with tabs2[0]:
            if not st.session_state.board:
                st.info("Draft hasn't started yet — keepers are already on the rosters though, check the Team Rosters tab.")
            else:
                for r in sorted(set(b["round"] for b in st.session_state.board), reverse=True):
                    st.markdown(f"**Round {r}**")
                    row = sorted([b for b in st.session_state.board if b["round"] == r], key=lambda b: b["overall"])
                    for i, b in enumerate(row, start=1):
                        tag = " ⭐ KEEPER" if b["source"] == "keeper" else (" 🧑 YOU" if b["source"] == "user" else "")
                        flag = ("🚩" if is_injured(b["player"], b.get("mlb_team")) else "") + ("🟢" if is_milb(b["player"], b.get("mlb_team")) else "")
                        flag = f" {flag}" if flag else ""
                        st.write(f"{i}. **{b['team']}** — {b['player']}{flag}{tag}")

        with tabs2[1]:
            render_draft_grid()

        with tabs2[2]:
            default_idx = ALL_TEAMS.index(st.session_state.user_team) if st.session_state.user_team else 0
            view_team = st.selectbox(
                "View roster for", ALL_TEAMS, index=default_idx,
                format_func=team_label, key="roster_view_team"
            )
            roster = st.session_state.team_rosters[view_team]
            for sid, label in ROSTER_SLOTS:
                entry = roster[sid]
                p = entry["player"] if entry else None
                team = entry["mlb_team"] if entry else None
                flag = ("🚩" if p and is_injured(p, team) else "") + ("🟢" if p and is_milb(p, team) else "")
                flag = f" {flag}" if flag else ""
                st.write(f"**{label}**  ({sid}): {p if p else '—'}{flag}")

            overflow = st.session_state.team_overflow.get(view_team, [])
            if overflow:
                with st.expander(f"Roster-full overflow ({len(overflow)}) — drafted but no eligible slot open"):
                    for o in overflow:
                        flag = ("🚩" if is_injured(o["player"], o["mlb_team"]) else "") + ("🟢" if is_milb(o["player"], o["mlb_team"]) else "")
                        flag = f" {flag}" if flag else ""
                        st.write(f"{o['player']}{flag} — {o['positions']}")
