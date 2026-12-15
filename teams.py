"""Hackathon team builder.

Takes the skill registry data of students and forms balanced teams so that

  1. every team covers as many different skill areas as possible
     (front-end, back-end, AI/ML, design, leadership ...),
  2. teams are of similar overall strength (skills + projects + certificates),
     so no team is left too weak and none is overloaded with toppers,
  3. members come from different branches / years where possible.

It is a greedy assignment followed by a swap-based improvement pass, so it is
fast, needs no extra libraries, and gives the same result for the same seed.
"""
import math
import random
import re
import statistics

DOMAINS = {
    "Frontend & UI": {"html", "css", "javascript", "js", "react", "reactjs", "angular", "vue", "bootstrap",
                      "tailwind", "typescript", "frontend", "front-end", "jquery", "nextjs", "next.js"},
    "Backend & APIs": {"flask", "django", "node", "node.js", "nodejs", "express", "spring", "springboot", "php",
                       "laravel", "backend", "back-end", "api", "apis", "rest", "fastapi", ".net", "asp.net"},
    "Database": {"sql", "mysql", "postgresql", "postgres", "mongodb", "database", "dbms", "sqlite", "firebase",
                 "oracle", "nosql", "redis"},
    "AI / ML / Data": {"ai", "ml", "aiml", "machine", "learning", "deep", "tensorflow", "pytorch", "nlp", "opencv",
                       "pandas", "numpy", "data", "analytics", "keras", "scikit-learn", "sklearn", "genai", "llm",
                       "vision", "powerbi", "tableau", "statistics", "excel"},
    "Mobile Apps": {"android", "flutter", "kotlin", "swift", "ios", "dart", "mobile", "react-native"},
    "Cyber Security": {"security", "cybersecurity", "hacking", "penetration", "pentesting", "kali", "cryptography",
                       "forensics", "owasp", "ctf", "networking", "firewall", "malware"},
    "Cloud & DevOps": {"aws", "azure", "gcp", "cloud", "docker", "kubernetes", "devops", "linux", "jenkins",
                       "terraform", "ci/cd", "github", "git"},
    "IoT & Embedded": {"arduino", "raspberry", "iot", "embedded", "esp32", "esp8266", "sensors", "robotics",
                       "verilog", "vlsi", "microcontroller", "matlab"},
    "Design & Creativity": {"figma", "ui/ux", "ux", "ui", "photoshop", "canva", "design", "illustrator",
                            "video", "editing", "animation", "graphic", "branding"},
    "Core Programming": {"python", "java", "c", "c++", "c#", "dsa", "algorithms", "algorithm", "go", "golang",
                         "rust", "programming", "oops", "oop", "coding", "competitive"},
    "Communication & Leadership": {"communication", "leadership", "speaking", "presentation", "management",
                                   "teamwork", "documentation", "writing", "planning", "organising", "organizing",
                                   "coordination", "problem-solving", "negotiation", "pitching", "pitch"},
}

# Areas a hackathon team normally needs; missing ones are reported as "gaps".
KEY_DOMAINS = ["Frontend & UI", "Backend & APIs", "AI / ML / Data", "Design & Creativity",
               "Core Programming", "Communication & Leadership"]

_TOKEN = re.compile(r"[a-z0-9+#./\-]+")


def classify(skill_name):
    """Map one skill name (e.g. 'React JS', 'Machine Learning') to skill areas."""
    name = skill_name.lower()
    tokens = set(_TOKEN.findall(name))
    tokens |= {t.strip(".-/") for t in tokens}
    compact = name.replace(" ", "")
    found = set()
    for domain, words in DOMAINS.items():
        if tokens & words or any(w in compact for w in words if len(w) >= 5):
            found.add(domain)
    return found


def make_profile(student):
    domains = set()
    for skill in student["skills"]:
        domains |= classify(skill)
    raw = len(student["skills"]) + 2 * student["projects"] + 2 * student["certs"]
    return {**student, "domains": domains, "raw": raw, "strength": 0.0}


def _team_value(members):
    if not members:
        return 0.0
    domains = set().union(*(m["domains"] for m in members))
    branches = {m["branch"] for m in members}
    years = {m["year"] for m in members}
    return 3.0 * len(domains) + 1.5 * len(branches) + 1.0 * len(years)


def _avg_strength(members):
    return sum(m["strength"] for m in members) / len(members) if members else 0.0


def _global_score(teams):
    values = sum(_team_value(t) for t in teams)
    spread = statistics.pstdev([_avg_strength(t) for t in teams]) if len(teams) > 1 else 0.0
    return values - 6.0 * spread


def _assign_focus(members):
    """Give each member the area they are best placed to own inside the team."""
    taken = set()
    order = sorted(members, key=lambda m: (len(m["domains"]) or 99, m["name"]))
    focus = {}
    for m in order:
        options = sorted(m["domains"], key=lambda d: (d == "Core Programming", d))
        pick = next((d for d in options if d not in taken), None)
        if pick is None and options:
            pick = options[0]
        if pick:
            taken.add(pick)
            focus[m["id"]] = pick
        else:
            focus[m["id"]] = "Add skills to get a role"
    return focus


def build_teams(students, team_size=4, seed=1):
    """students: list of dicts with id, name, usn, email, branch, year, skills(list), projects(int), certs(int).
    Returns a list of team dicts."""
    team_size = max(2, int(team_size))
    profiles = [make_profile(s) for s in students]
    if len(profiles) < 2:
        return []
    top = max(p["raw"] for p in profiles) or 1
    for p in profiles:
        p["strength"] = round(10.0 * p["raw"] / top, 2)

    rng = random.Random(seed)
    rng.shuffle(profiles)                                    # different seed -> different (still good) grouping
    profiles.sort(key=lambda p: -p["strength"])              # stable: ties keep the shuffled order

    n = len(profiles)
    t = math.ceil(n / team_size)
    caps = [n // t + (1 if i < n % t else 0) for i in range(t)]
    teams = [[] for _ in range(t)]

    # 1) one strong member per team first, so every team gets an anchor
    for i in range(t):
        teams[i].append(profiles[i])
    # 2) place everyone else where they add the most (new skill areas, new branch) and
    #    where the team is currently weakest
    for p in profiles[t:]:
        best, best_gain = None, -1e9
        for i, team in enumerate(teams):
            if len(team) >= caps[i]:
                continue
            gain = _team_value(team + [p]) - _team_value(team) - 0.4 * sum(m["strength"] for m in team)
            if gain > best_gain:
                best, best_gain = i, gain
        teams[best].append(p)

    # 3) improvement: swap two members between teams whenever it makes the whole result better
    current = _global_score(teams)
    for _ in range(8):
        improved = False
        for a in range(t):
            for b in range(a + 1, t):
                for ia in range(len(teams[a])):
                    for ib in range(len(teams[b])):
                        teams[a][ia], teams[b][ib] = teams[b][ib], teams[a][ia]
                        score = _global_score(teams)
                        if score > current + 1e-9:
                            current, improved = score, True
                        else:
                            teams[a][ia], teams[b][ib] = teams[b][ib], teams[a][ia]
        if not improved:
            break

    result = []
    for i, members in enumerate(teams, start=1):
        covered = set().union(*(m["domains"] for m in members))
        focus = _assign_focus(members)
        lead = max(members, key=lambda m: ("Communication & Leadership" in m["domains"] and 1 or 0,
                                           m["strength"]))
        members_out = []
        for m in sorted(members, key=lambda m: -m["strength"]):
            members_out.append({**m, "focus": focus[m["id"]], "is_lead": m["id"] == lead["id"],
                                "domains": sorted(m["domains"])})
        result.append({
            "number": i,
            "members": members_out,
            "covered": sorted(covered),
            "missing": [d for d in KEY_DOMAINS if d not in covered],
            "covered_key": len([d for d in KEY_DOMAINS if d in covered]),
            "branches": sorted({m["branch"] for m in members}),
            "years": sorted({m["year"] for m in members}),
            "avg_strength": round(_avg_strength(members), 1),
        })
    return result
