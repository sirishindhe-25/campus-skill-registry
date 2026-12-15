import csv
import hashlib
import io
import os
import uuid
from functools import wraps
from datetime import datetime

import click
from flask import (Flask, render_template, redirect, url_for, flash, request, Response, abort,
                   send_from_directory)
from flask_login import login_user, logout_user, login_required, current_user
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from sqlalchemy import func, or_, text, inspect

from config import Config
from extensions import db, login_manager, csrf
from mailer import send_email
from models import User, Skill, Project, Certification
from teams import build_teams

BRANCHES = ["AIML", "Cyber Security", "Computer Science and Engineering",
            "Information Science and Engineering"]
YEARS = ["1st Year", "2nd Year", "3rd Year", "4th Year"]

# Certificate files: extension -> required first bytes of the real file
CERT_SIGNATURES = {"pdf": b"%PDF", "png": b"\x89PNG\r\n\x1a\n", "jpg": b"\xff\xd8\xff", "jpeg": b"\xff\xd8\xff"}
CERT_MIMETYPES = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg"}


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    login_manager.login_view = "student_login"

    # ------------------------------------------------------------------ helpers
    @app.context_processor
    def inject_college():
        return {"college_name": app.config["COLLEGE_NAME"], "college_address": app.config["COLLEGE_ADDRESS"]}

    @login_manager.unauthorized_handler
    def unauthorized():
        flash("Please log in to continue.", "warning")
        if request.path.startswith("/professor"):
            return redirect(url_for("professor_login"))
        return redirect(url_for("student_login"))

    def professor_required(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if not current_user.is_professor:
                abort(403)
            return view(*args, **kwargs)
        return wrapped

    def student_required(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if not current_user.is_student:
                abort(403)
            return view(*args, **kwargs)
        return wrapped

    def home_for(user):
        return url_for("professor_dashboard") if user.is_professor else url_for("dashboard")

    def serializer():
        return URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="password-reset")

    def fingerprint(user):
        # changes as soon as the password changes -> a reset link works only once
        return hashlib.sha256(user.password_hash.encode()).hexdigest()[:20]

    def save_certificate_file(file):
        """Validate + store an uploaded certificate. Returns (stored_name, original_name, error)."""
        if not file or not file.filename:
            return None, None, "Please choose your certificate file (PDF, JPG or PNG)."
        original = os.path.basename(file.filename)
        ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
        if ext not in CERT_SIGNATURES:
            return None, None, "Only PDF, JPG or PNG files are allowed."
        head = file.stream.read(8)
        file.stream.seek(0)
        if not head.startswith(CERT_SIGNATURES[ext]):
            return None, None, "That file does not look like a valid " + ext.upper() + " file."
        os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
        stored = f"{uuid.uuid4().hex}.{ext}"
        file.save(os.path.join(app.config["UPLOAD_FOLDER"], stored))
        return stored, original[:200], None

    def remove_certificate_file(cert):
        if cert.file_name:
            try:
                os.remove(os.path.join(app.config["UPLOAD_FOLDER"], cert.file_name))
            except OSError:
                pass

    # ------------------------------------------------------------------ public
    @app.route("/")
    def index():
        total_students = User.query.filter_by(role="student").count()
        total_skills = Skill.query.count()
        popular = (db.session.query(Skill.name, func.count(User.id).label("total"))
                   .join(Skill.students).group_by(Skill.id)
                   .order_by(func.count(User.id).desc()).limit(8).all())
        return render_template("index.html", total_students=total_students,
                               total_skills=total_skills, popular=popular)

    @app.route("/students")
    def students():
        q = request.args.get("q", "").strip()
        branch = request.args.get("branch", "")
        skill = request.args.get("skill", "").strip()
        query = User.query.filter_by(role="student")
        if q:
            query = query.filter(or_(User.name.ilike(f"%{q}%"), User.branch.ilike(f"%{q}%")))
        if branch in BRANCHES:
            query = query.filter_by(branch=branch)
        if skill:
            query = query.join(User.skills).filter(Skill.name.ilike(f"%{skill}%"))
        return render_template("students.html", students=query.order_by(User.name).all(),
                               q=q, branch=branch, skill=skill, branches=BRANCHES)

    @app.route("/students/<int:user_id>")
    def student_detail(user_id):
        student = User.query.filter_by(id=user_id, role="student").first_or_404()
        can_see_files = current_user.is_authenticated and (current_user.is_professor or current_user.id == student.id)
        return render_template("student_detail.html", student=student, can_see_files=can_see_files)

    # ------------------------------------------------------------------ login (two separate pages)
    @app.route("/login")
    def login():
        if current_user.is_authenticated:
            return redirect(home_for(current_user))
        return render_template("login_portal.html")

    @app.route("/student/login", methods=["GET", "POST"])
    def student_login():
        if current_user.is_authenticated:
            return redirect(home_for(current_user))
        if request.method == "POST":
            identity = request.form.get("identity", "").strip()
            password = request.form.get("password", "")
            user = User.query.filter(or_(func.lower(User.email) == identity.lower(),
                                         func.upper(User.usn) == identity.upper())).first()
            if user and user.check_password(password):
                if not user.is_student:
                    flash("This is a professor account. Please use the Professor Login.", "warning")
                    return redirect(url_for("professor_login"))
                login_user(user)
                return redirect(url_for("dashboard"))
            flash("Invalid USN/email or password.", "danger")
        return render_template("student_login.html")

    @app.route("/professor/login", methods=["GET", "POST"])
    def professor_login():
        if current_user.is_authenticated:
            return redirect(home_for(current_user))
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            user = User.query.filter(func.lower(User.email) == email).first()
            if user and user.check_password(password):
                if not user.is_professor:
                    flash("This is a student account. Please use the Student Login.", "warning")
                    return redirect(url_for("student_login"))
                login_user(user)
                return redirect(url_for("professor_dashboard"))
            flash("Invalid email or password.", "danger")
        return render_template("professor_login.html")

    @app.route("/logout", methods=["POST"])
    @login_required
    def logout():
        logout_user()
        flash("You have been logged out.", "info")
        return redirect(url_for("index"))

    # ------------------------------------------------------------------ forgot / reset password (by e-mail)
    @app.route("/forgot-password", methods=["GET", "POST"])
    def forgot_password():
        if current_user.is_authenticated:
            return redirect(home_for(current_user))
        role = request.values.get("role", "student")
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            user = User.query.filter(func.lower(User.email) == email).first() if email else None
            if user:
                token = serializer().dumps({"uid": user.id, "fp": fingerprint(user)})
                link = url_for("reset_password", token=token, _external=True)
                minutes = app.config["RESET_TOKEN_MAX_AGE"] // 60
                send_email(user.email, f"{app.config['COLLEGE_NAME']} - reset your password",
                           f"Hello {user.name},\n\n"
                           f"We received a request to reset your Campus Skill Registry password.\n"
                           f"Open this link to choose a new password (valid for {minutes} minutes):\n\n{link}\n\n"
                           f"If you did not ask for this, you can ignore this e-mail - your password stays the same.\n\n"
                           f"{app.config['COLLEGE_NAME']}\n{app.config['COLLEGE_ADDRESS']}")
            # same message whether or not the e-mail exists, so nobody can probe for registered addresses
            flash("If that e-mail is registered, a password reset link has been sent to it. "
                  "Check your inbox (and spam folder).", "info")
            return redirect(url_for("professor_login" if role == "professor" else "student_login"))
        return render_template("forgot_password.html", role=role)

    @app.route("/reset-password/<token>", methods=["GET", "POST"])
    def reset_password(token):
        user = None
        try:
            data = serializer().loads(token, max_age=app.config["RESET_TOKEN_MAX_AGE"])
            candidate = db.session.get(User, data["uid"])
            if candidate and data["fp"] == fingerprint(candidate):
                user = candidate
        except (BadSignature, SignatureExpired, KeyError, TypeError):
            pass
        if not user:
            flash("This reset link is invalid or has expired. Please request a new one.", "danger")
            return redirect(url_for("forgot_password"))
        if request.method == "POST":
            password = request.form.get("password", "")
            confirm = request.form.get("confirm_password", "")
            if len(password) < 8:
                flash("Password must contain at least 8 characters.", "danger")
            elif password != confirm:
                flash("Passwords do not match.", "danger")
            else:
                user.set_password(password)
                db.session.commit()
                flash("Password changed. You can log in with your new password.", "success")
                return redirect(url_for("professor_login" if user.is_professor else "student_login"))
        return render_template("reset_password.html", token=token, role=user.role)

    # ------------------------------------------------------------------ registration
    @app.route("/register", methods=["GET", "POST"])
    def register():
        if current_user.is_authenticated:
            return redirect(home_for(current_user))
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            usn = request.form.get("usn", "").strip().upper()
            email = request.form.get("email", "").strip().lower()
            branch = request.form.get("branch", "")
            year = request.form.get("year", "")
            password = request.form.get("password", "")
            confirm = request.form.get("confirm_password", "")
            if not all([name, usn, email, branch, year, password]):
                flash("Please complete all required fields.", "danger")
            elif branch not in BRANCHES or year not in YEARS:
                flash("Choose a valid branch and year.", "danger")
            elif len(password) < 8:
                flash("Password must contain at least 8 characters.", "danger")
            elif password != confirm:
                flash("Passwords do not match.", "danger")
            elif User.query.filter(or_(User.usn == usn, User.email == email)).first():
                flash("That USN or email is already registered.", "danger")
            else:
                user = User(name=name, usn=usn, email=email, branch=branch, year=year, role="student")
                user.set_password(password)
                db.session.add(user)
                db.session.commit()
                login_user(user)
                flash("Account created. Add skills to complete your profile.", "success")
                return redirect(url_for("edit_profile"))
        return render_template("register.html", branches=BRANCHES, years=YEARS)

    @app.route("/professor/register", methods=["GET", "POST"])
    def professor_register():
        if current_user.is_authenticated:
            return redirect(home_for(current_user))
        access_code = app.config["PROFESSOR_ACCESS_CODE"]
        if request.method == "POST" and access_code:
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            department = request.form.get("department", "")
            password = request.form.get("password", "")
            confirm = request.form.get("confirm_password", "")
            code = request.form.get("access_code", "").strip()
            if not all([name, email, department, password, code]):
                flash("Please complete all required fields.", "danger")
            elif code != access_code:
                flash("Incorrect faculty access code. Ask the administration office for it.", "danger")
            elif department not in BRANCHES:
                flash("Choose a valid department.", "danger")
            elif len(password) < 8:
                flash("Password must contain at least 8 characters.", "danger")
            elif password != confirm:
                flash("Passwords do not match.", "danger")
            elif User.query.filter_by(email=email).first():
                flash("That email is already registered.", "danger")
            else:
                prof = User(name=name, usn="PROF-" + email, email=email, branch=department,
                            year="Staff", role="professor")
                prof.set_password(password)
                db.session.add(prof)
                db.session.commit()
                flash("Professor account created. Please log in.", "success")
                return redirect(url_for("professor_login"))
        return render_template("professor_register.html", departments=BRANCHES, enabled=bool(access_code))

    # ------------------------------------------------------------------ student area
    @app.route("/dashboard")
    @login_required
    def dashboard():
        if current_user.is_professor:
            return redirect(url_for("professor_dashboard"))
        return render_template("dashboard.html", user=current_user)

    @app.route("/profile/edit", methods=["GET", "POST"])
    @login_required
    def edit_profile():
        if current_user.is_professor:
            return redirect(url_for("professor_dashboard"))
        if request.method == "POST":
            current_user.name = request.form.get("name", "").strip()[:100]
            current_user.branch = request.form.get("branch", "")
            current_user.year = request.form.get("year", "")
            current_user.bio = request.form.get("bio", "").strip()[:500]
            if current_user.branch not in BRANCHES or current_user.year not in YEARS:
                db.session.rollback()
                flash("Choose a valid branch and year.", "danger")
                return render_template("profile_edit.html", branches=BRANCHES, years=YEARS,
                                       all_skills=Skill.query.order_by(Skill.name).all())
            current_user.skills = []
            for raw in request.form.getlist("skills"):
                skill_name = raw.strip()[:60]
                if not skill_name:
                    continue
                skill = Skill.query.filter(func.lower(Skill.name) == skill_name.lower()).first()
                if not skill:
                    skill = Skill(name=skill_name, category="Technical")
                    db.session.add(skill)
                    db.session.flush()
                if skill not in current_user.skills:
                    current_user.skills.append(skill)
            db.session.commit()
            flash("Profile updated successfully.", "success")
            return redirect(url_for("dashboard"))
        return render_template("profile_edit.html", branches=BRANCHES, years=YEARS,
                               all_skills=Skill.query.order_by(Skill.name).all())

    @app.route("/projects/add", methods=["POST"])
    @student_required
    def add_project():
        title = request.form.get("title", "").strip()
        if title:
            db.session.add(Project(title=title[:120],
                                   description=request.form.get("description", "").strip()[:600],
                                   technologies=request.form.get("technologies", "").strip()[:250],
                                   user_id=current_user.id))
            db.session.commit()
            flash("Project added.", "success")
        else:
            flash("Project title is required.", "danger")
        return redirect(url_for("dashboard"))

    @app.route("/projects/<int:project_id>/delete", methods=["POST"])
    @student_required
    def delete_project(project_id):
        project = Project.query.get_or_404(project_id)
        if project.user_id != current_user.id:
            abort(403)
        db.session.delete(project)
        db.session.commit()
        flash("Project deleted.", "info")
        return redirect(url_for("dashboard"))

    @app.route("/certifications/add", methods=["POST"])
    @student_required
    def add_certification():
        title = request.form.get("title", "").strip()
        if not title:
            flash("Certificate title is required.", "danger")
            return redirect(url_for("dashboard"))
        stored, original, error = save_certificate_file(request.files.get("certificate_file"))
        if error:
            flash(error, "danger")
            return redirect(url_for("dashboard"))
        db.session.add(Certification(title=title[:150], issuer=request.form.get("issuer", "").strip()[:120],
                                     file_name=stored, original_name=original,
                                     uploaded_at=datetime.utcnow(), user_id=current_user.id))
        db.session.commit()
        flash("Certificate uploaded.", "success")
        return redirect(url_for("dashboard"))

    @app.route("/certifications/<int:cert_id>/upload", methods=["POST"])
    @student_required
    def upload_certificate_file(cert_id):
        """Attach (or replace) the soft copy of an existing certification entry."""
        cert = Certification.query.get_or_404(cert_id)
        if cert.user_id != current_user.id:
            abort(403)
        stored, original, error = save_certificate_file(request.files.get("certificate_file"))
        if error:
            flash(error, "danger")
        else:
            remove_certificate_file(cert)
            cert.file_name, cert.original_name, cert.uploaded_at = stored, original, datetime.utcnow()
            db.session.commit()
            flash("Certificate file uploaded.", "success")
        return redirect(url_for("dashboard"))

    @app.route("/certifications/<int:cert_id>/file")
    @login_required
    def view_certificate(cert_id):
        cert = Certification.query.get_or_404(cert_id)
        if not (current_user.is_professor or cert.user_id == current_user.id):
            abort(403)
        if not cert.file_name:
            abort(404)
        ext = cert.file_name.rsplit(".", 1)[-1]
        response = send_from_directory(app.config["UPLOAD_FOLDER"], cert.file_name,
                                       mimetype=CERT_MIMETYPES.get(ext, "application/octet-stream"),
                                       download_name=cert.original_name or cert.file_name)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "sandbox"
        return response

    @app.route("/certifications/<int:cert_id>/delete", methods=["POST"])
    @student_required
    def delete_certification(cert_id):
        cert = Certification.query.get_or_404(cert_id)
        if cert.user_id != current_user.id:
            abort(403)
        remove_certificate_file(cert)
        db.session.delete(cert)
        db.session.commit()
        flash("Certificate deleted.", "info")
        return redirect(url_for("dashboard"))

    # ------------------------------------------------------------------ professor area (view-only for skills)
    @app.route("/professor")
    @professor_required
    def professor_dashboard():
        total_students = User.query.filter_by(role="student").count()
        total_skills = Skill.query.count()
        total_certs = Certification.query.filter(Certification.file_name != "").count()
        by_branch = (db.session.query(User.branch, func.count(User.id))
                     .filter_by(role="student").group_by(User.branch).all())
        popular = (db.session.query(Skill.name, func.count(User.id))
                   .join(Skill.students).group_by(Skill.id)
                   .order_by(func.count(User.id).desc()).limit(10).all())
        recent = (User.query.filter_by(role="student")
                  .order_by(User.created_at.desc()).limit(10).all())
        return render_template("professor_dashboard.html", total_students=total_students,
                               total_skills=total_skills, total_certs=total_certs,
                               by_branch=by_branch, popular=popular, recent=recent)

    @app.route("/professor/export.csv")
    @professor_required
    def export_csv():
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Name", "USN", "Branch", "Year", "Skills", "Projects", "Certificates"])
        for s in User.query.filter_by(role="student").order_by(User.name).all():
            writer.writerow([s.name, s.usn, s.branch, s.year, ", ".join(k.name for k in s.skills),
                             len(s.projects), len(s.certifications)])
        return Response("\ufeff" + output.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=campus_students.csv"})

    def team_inputs():
        try:
            size = min(6, max(2, int(request.args.get("size", 4))))
        except ValueError:
            size = 4
        try:
            seed = int(request.args.get("seed", 1))
        except ValueError:
            seed = 1
        branch = request.args.get("branch", "")
        year = request.args.get("year", "")
        skip_empty = request.args.get("skip_empty") == "1"
        query = User.query.filter_by(role="student")
        if branch in BRANCHES:
            query = query.filter_by(branch=branch)
        if year in YEARS:
            query = query.filter_by(year=year)
        pool = []
        for s in query.order_by(User.name).all():
            if skip_empty and not s.skills:
                continue
            pool.append({"id": s.id, "name": s.name, "usn": s.usn, "email": s.email, "branch": s.branch,
                         "year": s.year, "skills": [k.name for k in s.skills],
                         "projects": len(s.projects),
                         "certs": len([c for c in s.certifications if c.file_name])})
        return pool, size, seed, branch, year, skip_empty

    @app.route("/professor/teams")
    @professor_required
    def team_builder():
        pool, size, seed, branch, year, skip_empty = team_inputs()
        teams = build_teams(pool, size, seed)
        no_skills = len([p for p in pool if not p["skills"]])
        return render_template("teams.html", teams=teams, pool_size=len(pool), no_skills=no_skills,
                               size=size, seed=seed, branch=branch, year=year, skip_empty=skip_empty,
                               branches=BRANCHES, years=YEARS)

    @app.route("/professor/teams/export.csv")
    @professor_required
    def export_teams_csv():
        pool, size, seed, *_ = team_inputs()
        teams = build_teams(pool, size, seed)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Team", "Member", "USN", "Email", "Branch", "Year", "Suggested role", "Team lead", "Skills"])
        for t in teams:
            for m in t["members"]:
                writer.writerow([f"Team {t['number']}", m["name"], m["usn"], m["email"], m["branch"], m["year"],
                                 m["focus"], "Yes" if m["is_lead"] else "", ", ".join(m["skills"])])
        return Response("\ufeff" + output.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=hackathon_teams.csv"})

    # ------------------------------------------------------------------ errors
    @app.errorhandler(403)
    def forbidden(error):
        return render_template("error.html", code=403,
                               message="You do not have permission to view this page."), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("error.html", code=404, message="The page you requested was not found."), 404

    @app.errorhandler(413)
    def too_large(error):
        flash("That file is too large. Please upload a file smaller than 5 MB.", "danger")
        return redirect(url_for("dashboard") if current_user.is_authenticated else url_for("index"))

    # ------------------------------------------------------------------ CLI commands
    @app.cli.command("init-db")
    def init_db():
        with app.app_context():
            db.create_all()
        click.echo("Database tables created.")

    @app.cli.command("migrate-db")
    def migrate_db():
        """Upgrade a database created with the OLD version of this project."""
        insp = inspect(db.engine)
        cols = {c["name"] for c in insp.get_columns("certifications")}
        with db.engine.begin() as conn:
            if "file_name" not in cols:
                conn.execute(text("ALTER TABLE certifications ADD COLUMN file_name VARCHAR(80) DEFAULT ''"))
            if "original_name" not in cols:
                conn.execute(text("ALTER TABLE certifications ADD COLUMN original_name VARCHAR(200) DEFAULT ''"))
            if "uploaded_at" not in cols:
                conn.execute(text("ALTER TABLE certifications ADD COLUMN uploaded_at DATETIME"))
            conn.execute(text("UPDATE users SET role='professor' WHERE role='admin'"))
        click.echo("Database upgraded (certificate columns added, old 'admin' accounts are now professors).")

    @app.cli.command("create-professor")
    @click.option("--name", prompt="Professor name")
    @click.option("--email", prompt="Professor email")
    @click.option("--department", prompt="Department", default="Computer Science and Engineering")
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def create_professor(name, email, department, password):
        if len(password) < 8:
            raise click.ClickException("Password must contain at least 8 characters.")
        email = email.lower()
        if User.query.filter_by(email=email).first():
            raise click.ClickException("An account with that email already exists.")
        prof = User(name=name, usn="PROF-" + email, email=email, branch=department, year="Staff",
                    role="professor")
        prof.set_password(password)
        db.session.add(prof)
        db.session.commit()
        click.echo("Professor account created.")

    @app.cli.command("seed-demo")
    def seed_demo():
        """Add 24 DEMO students so you can try the Team Builder. Remove with: flask --app app clear-demo"""
        import random
        rnd = random.Random(7)
        pool = ["Python", "Java", "React", "HTML", "CSS", "JavaScript", "Flask", "MySQL", "MongoDB",
                "Machine Learning", "TensorFlow", "Figma", "Canva", "Public Speaking", "Leadership",
                "Arduino", "IoT", "Docker", "AWS", "Ethical Hacking", "Flutter", "C++", "Data Analysis"]
        names = ["Aarav", "Diya", "Rohan", "Sneha", "Kiran", "Meera", "Arjun", "Priya", "Vikram", "Ananya",
                 "Rahul", "Divya", "Karthik", "Pooja", "Suresh", "Neha", "Manoj", "Ishita", "Varun", "Kavya",
                 "Harsh", "Lavanya", "Nikhil", "Shruti"]
        for i, nm in enumerate(names, start=1):
            usn = f"DEMO{i:03d}"
            if User.query.filter_by(usn=usn).first():
                continue
            u = User(name=f"{nm} (demo)", usn=usn, email=f"demo{i}@example.com", role="student",
                     branch=rnd.choice(BRANCHES), year=rnd.choice(YEARS[1:]))
            u.set_password(uuid.uuid4().hex)  # random password: demo accounts cannot be logged into
            db.session.add(u)
            for sk in rnd.sample(pool, rnd.randint(1, 6)):
                skill = Skill.query.filter_by(name=sk).first() or Skill(name=sk, category="Technical")
                u.skills.append(skill)
                db.session.flush()
            for p in range(rnd.randint(0, 2)):
                u.projects.append(Project(title=f"Demo project {p + 1}"))
            db.session.add(u)
        db.session.commit()
        click.echo("24 demo students added.")

    @app.cli.command("clear-demo")
    def clear_demo():
        for u in User.query.filter(User.usn.like("DEMO%")).all():
            db.session.delete(u)
        db.session.commit()
        click.echo("Demo students removed.")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
