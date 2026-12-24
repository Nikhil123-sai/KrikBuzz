"""Pure scoring engine: innings IDs never repeat, including after a demo cycle."""
import copy
import random
from backend.krikbuzz.core.config import MAX_OVERS

TEAMS = [
    {"name":"Mumbai Mavericks","short":"MUM","players":["A. Mehta","R. Patel","S. Rao","K. Iyer","V. Shetty","D. Shah","P. Joshi","N. Kulkarni","M. Jain","Y. Desai","H. Nair"]},
    {"name":"Delhi Dynamos","short":"DEL","players":["A. Sharma","R. Singh","S. Gill","K. Verma","V. Malik","D. Yadav","P. Gupta","N. Bhatia","M. Kapoor","Y. Saini","H. Khan"]},
]
BUCKETS = ("0-5", "6-10", "11+")

def initial_state(innings=1, target=None):
    team = TEAMS[(innings-1)%2]
    return {"innings":innings,"team":team["short"],"runs":0,"wickets":0,
            "legal_balls":0,"overs":"0.0","run_rate":0,"over_runs":0,
            "striker":team["players"][0],"non_striker":team["players"][1],
            "batters":{p:{"runs":0,"balls":0,"out":False} for p in team["players"]},
            "next_batter":2,"ended":False,"target":target}

def next_state(last):
    if not last:
        return initial_state()
    if not last["ended"]:
        return copy.deepcopy(last)
    return initial_state(last["innings"]+1, last["runs"]+1 if last["innings"]%2 else None)

def progression(last, last_ball=None):
    """Earliest predictable over; over numbers are one-based."""
    state = next_state(last)
    over = state["legal_balls"]//6+1
    if last and not last["ended"] and last_ball and last_ball["innings"]==state["innings"] and last_ball["over"]==over:
        over += 1
    if over > MAX_OVERS:
        return {"innings":state["innings"]+1,"over":1}
    return {"innings":state["innings"],"over":over}

def random_outcome():
    return random.choices(["0","1","2","3","4","6","W","WD","NB"], [19,30,13,3,15,8,7,4,1])[0]

def bucket(runs):
    return BUCKETS[0 if runs<=5 else 1 if runs<=10 else 2]

def prediction_points(guess, runs):
    distance = abs(BUCKETS.index(guess)-BUCKETS.index(bucket(runs)))
    return 10 if distance==0 else 3 if distance==1 else 0

def commentary_options(ball):
    batter=ball["batter"]
    result=ball["result"]
    choices={
        "0":[f"Dot ball for {batter}.",f"No run for {batter}."],
        "1":[f"{batter} adds a single.",f"One run to {batter}."],
        "2":[f"{batter} picks up two runs.",f"Two added by {batter}."],
        "3":[f"{batter} takes three runs.",f"Three runs for {batter}."],
        "4":[f"Four! {batter} finds the boundary.",f"Boundary for {batter}: four runs."],
        "6":[f"Six! {batter} clears the boundary.",f"Maximum from {batter}."],
        "W":[f"Wicket! {batter} is out.",f"The batting side loses {batter}."],
        "WD":["Wide ball — one extra.","One wide added to the total."],
        "NB":["No-ball — one extra.","No-ball called; one extra run."],
    }
    return choices[result]

def deliver(last, seq, result):
    state = next_state(last)
    innings, over = state["innings"], state["legal_balls"]//6+1
    batter = state["striker"]
    legal = result not in ("WD","NB")
    runs = int(result) if result.isdigit() else int(not legal)
    state["runs"] += runs
    state["over_runs"] += runs
    if legal:
        state["legal_balls"] += 1
        state["batters"][batter]["balls"] += 1
        state["batters"][batter]["runs"] += runs
        if result=="W":
            state["wickets"]+=1
            state["batters"][batter]["out"]=True
            if state["next_batter"] < 11:
                state["striker"]=list(state["batters"])[state["next_batter"]]
                state["next_batter"]+=1
        elif runs%2:
            state["striker"],state["non_striker"]=state["non_striker"],state["striker"]
    legal_count=state["legal_balls"]
    completed=legal and legal_count%6==0
    state["overs"]=f"{legal_count//6}.{legal_count%6}"
    state["run_rate"]=round(state["runs"]*6/legal_count,2) if legal_count else 0
    state["ended"]=state["wickets"]==10 or legal_count>=MAX_OVERS*6 or (
        state["target"] is not None and state["runs"]>=state["target"])
    if state["ended"] and state["target"] is not None:
        deficit = state["target"] - 1 - state["runs"]
        state["result"] = ("Delhi Dynamos won" if deficit < 0 else
                           "Match tied" if deficit == 0 else
                           f"Mumbai Mavericks won by {deficit} run" + ("s" if deficit != 1 else ""))
    over_runs=state["over_runs"]
    if completed or state["ended"]:
        state["over_runs"]=0
    if completed and not state["ended"]:
        state["striker"],state["non_striker"]=state["non_striker"],state["striker"]
    ball={"type":"ball","matchId":"demo","seq":seq,"innings":innings,"over":over,
          "ball": str(legal_count%6 or 6) if legal else "extra",
          "result":result,"runs":runs,"legal":legal,"wicket":result=="W","batter":batter,
          "over_complete":completed,"over_runs":over_runs,"state":state}
    ball["commentary"]=commentary_options(ball)[0]
    return ball
