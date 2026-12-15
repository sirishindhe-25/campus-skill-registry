from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from extensions import db, login_manager

student_skills = db.Table(
    "student_skills",
    db.Column("student_id", db.Integer, db.ForeignKey("users.id"), primary_key=True),
    db.Column("skill_id", db.Integer, db.ForeignKey("skills.id"), primary_key=True),
)

class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    usn = db.Column(db.String(20), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    branch = db.Column(db.String(80), nullable=False)
    year = db.Column(db.String(20), nullable=False)
    bio = db.Column(db.String(500), default="")
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="student", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    skills = db.relationship("Skill", secondary=student_skills, back_populates="students")
    projects = db.relationship("Project", backref="student", cascade="all, delete-orphan")
    certifications = db.relationship("Certification", backref="student", cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def is_professor(self):
        return self.role == "professor"

    @property
    def is_student(self):
        return self.role == "student"

class Skill(db.Model):
    __tablename__ = "skills"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(60), unique=True, nullable=False, index=True)
    category = db.Column(db.String(30), nullable=False, default="Technical")
    students = db.relationship("User", secondary=student_skills, back_populates="skills")

class Project(db.Model):
    __tablename__ = "projects"
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(600), default="")
    technologies = db.Column(db.String(250), default="")
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)

class Certification(db.Model):
    __tablename__ = "certifications"
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    issuer = db.Column(db.String(120), default="")
    file_name = db.Column(db.String(80), default="")        # random name stored on disk
    original_name = db.Column(db.String(200), default="")   # name the student uploaded
    uploaded_at = db.Column(db.DateTime)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))
