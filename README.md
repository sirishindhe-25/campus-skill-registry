# Campus Skill Registry - A P S College of Engineering

Anantha Gnana Gangothri, Somanahalli, Kanakapura Road, Bangalore-82

A Flask web application where students record skills, projects and certificates, and professors use the
registry to form balanced hackathon teams.

## What is new in this version
1. College logo, name, address and campus photos on every page.
2. Professors can **view** skills but can no longer edit or update them (or delete student projects/certificates).
3. **Forgot password** on both login pages - a reset link is sent to the registered e-mail (single use, 30 minutes).
4. **Upload certificate**: students must attach a PDF/JPG/PNG soft copy (max 5 MB). Only the student and professors can open it.
5. **Hackathon Team Builder** for professors (Professor -> Team Builder): balanced teams by skill area, strength, branch and year, with suggested roles, team lead, print and CSV export.
6. **Two separate logins**: `/student/login` and `/professor/login`.

## Setup on Windows
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env      # then edit .env (SECRET_KEY, database, mail, faculty code)
flask --app app init-db
flask --app app create-professor     # or let professors sign up using PROFESSOR_ACCESS_CODE
flask --app app run --debug
```
Open http://127.0.0.1:5000

### Upgrading from the old project (existing database)
```bash
flask --app app migrate-db
```
This adds the certificate-file columns and turns old `admin` accounts into professor accounts.
Certificates added earlier have no file yet: students will see an "Upload file" button next to each one.

### Forgot-password e-mail
Fill the `MAIL_*` values in `.env` (for Gmail: turn on 2-step verification and create an *App password*).
If `MAIL_SERVER` is empty, the reset link is printed in the terminal instead, so you can test without e-mail.

### Try the Team Builder without real data
```bash
flask --app app seed-demo     # adds 24 demo students (cannot be logged into)
flask --app app clear-demo    # removes them
```

## How teams are formed
Every skill is mapped to an area (Frontend, Backend, Database, AI/ML/Data, Mobile, Cyber Security, Cloud/DevOps,
IoT, Design, Core Programming, Communication/Leadership). Each team starts with a strong anchor member; the rest are
placed to add new areas and a different branch/year; then members are swapped between teams until coverage and
strength are as even as possible. Strength = skills + 2 x projects + 2 x uploaded certificates. "Try a different
grouping" gives another good alternative. Students with no skills are placed too (or can be left out) - ask them to update profiles.
Teams are suggestions and are not stored; use Print or Export CSV to keep them.

## Files
- `app.py` routes and logic, `teams.py` team-builder algorithm, `mailer.py` e-mail sending
- `models.py`, `config.py`, `extensions.py`
- `templates/`, `static/` (CSS, JS, `img/` logo and campus photos)
- Uploaded certificates are saved in `instance/uploads/certificates/` (not publicly accessible)

## Before real deployment
Use HTTPS, set a strong SECRET_KEY, back up the database and the uploads folder, add login rate limiting,
and get college approval before importing real student data.
