import re
import os
import uuid
from pathlib import Path
from datetime import datetime
from functools import wraps
from flask import (Flask, render_template, request, redirect, url_for,
                   session, flash, abort, g, current_app)
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from sqlalchemy import inspect, text
from config import Config

app = Flask(__name__)
app.config.from_object(Config)
db = SQLAlchemy(app)
CSRFProtect(app)
app.config.setdefault("MAX_CONTENT_LENGTH", 250 * 1024 * 1024)  # 250 MB per upload
VIDEO_EXTENSIONS = {"mp4", "webm", "mov", "m4v"}
VIDEO_CATEGORIES = ["Programming", "Web Development", "Cybersecurity", "Graphic Design",
                    "UI/UX Design", "Digital Marketing", "Video Editing", "Photography",
                    "Data Science", "Artificial Intelligence", "English Language", "Other"]
VIDEO_UPLOAD_DIR = Path(app.root_path) / "static" / "uploads" / "videos"
VIDEO_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

CATEGORIES = ["Programming", "Web Development", "Cybersecurity", "Graphic Design",
              "UI/UX Design", "Digital Marketing", "Video Editing", "Photography",
              "Data Science", "Artificial Intelligence", "Communication Skills",
              "English Language", "Business Skills", "Microsoft Office"]
LEVELS = ["Beginner", "Intermediate", "Advanced"]

# ---------------- models ----------------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="user")        # user / admin / superadmin
    status = db.Column(db.String(20), default="active")    # active / suspended
    bio = db.Column(db.Text, default="")
    location = db.Column(db.String(80), default="")
    phone = db.Column(db.String(20), default="")
    created = db.Column(db.DateTime, default=datetime.utcnow)
    skills = db.relationship("UserSkill", backref="user", cascade="all, delete-orphan")

    def names(self, kind):
        return {s.skill.name for s in self.skills if s.kind == kind}

class Skill(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(60), unique=True, nullable=False)
    category = db.Column(db.String(40), index=True)

class UserSkill(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), index=True)
    skill_id = db.Column(db.Integer, db.ForeignKey("skill.id"), index=True)
    kind = db.Column(db.String(10))                         # teach / learn
    level = db.Column(db.String(20), default="Beginner")
    skill = db.relationship("Skill")

class SkillRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("user.id"), index=True)
    receiver_id = db.Column(db.Integer, db.ForeignKey("user.id"), index=True)
    skill_id = db.Column(db.Integer, db.ForeignKey("skill.id"))
    message = db.Column(db.String(300), default="")
    status = db.Column(db.String(20), default="pending")    # pending/accepted/rejected/cancelled
    created = db.Column(db.DateTime, default=datetime.utcnow)
    sender = db.relationship("User", foreign_keys=[sender_id])
    receiver = db.relationship("User", foreign_keys=[receiver_id])
    skill = db.relationship("Skill")

class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    action = db.Column(db.String(200))
    created = db.Column(db.DateTime, default=datetime.utcnow)
    admin = db.relationship("User")

class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("user.id"), index=True)
    receiver_id = db.Column(db.Integer, db.ForeignKey("user.id"), index=True)
    kind = db.Column(db.String(10), default="text")          # text / meet (Google Meet link)
    body = db.Column(db.String(1000), nullable=False)
    created = db.Column(db.DateTime, default=datetime.utcnow)

class Video(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, default="")
    filename = db.Column(db.String(255), nullable=False, unique=True)
    category = db.Column(db.String(50), default="Other", index=True)
    views = db.Column(db.Integer, default=0)
    created = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    creator = db.relationship("User", backref=db.backref("videos", lazy=True, cascade="all, delete-orphan"))


# ---------------- helpers ----------------
MEET_RE = re.compile(r"^https://meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}$")

def clean_phone(raw):
    """'' if empty, normalised number if valid, None if invalid."""
    p = re.sub(r"[\s\-()]", "", raw or "")
    if not p:
        return ""
    return p if re.fullmatch(r"\+?[0-9]{7,15}", p) else None

def can_chat(me, other):
    """Chat is allowed after an accepted request OR when both users' needs match each other."""
    if me.id == other.id or other.role != "user" or other.status != "active":
        return False
    S = SkillRequest
    accepted = S.query.filter(S.status == "accepted",
        ((S.sender_id == me.id) & (S.receiver_id == other.id)) |
        ((S.sender_id == other.id) & (S.receiver_id == me.id))).first()
    if accepted:
        return True
    _, a, b = match(me, other)
    return bool(a and b)

app.jinja_env.globals["can_chat"] = can_chat

def match(me, other):
    """Explainable score: shared learn/teach pairs divided by everything both want to learn."""
    a = me.names("learn") & other.names("teach")    # they teach what I want
    b = other.names("learn") & me.names("teach")    # I teach what they want
    total = len(me.names("learn")) + len(other.names("learn"))
    pct = round(100 * (len(a) + len(b)) / total) if total else 0
    return pct, sorted(a), sorted(b)

def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if not g.user:
            flash("Please log in first.", "warning")
            return redirect(url_for("login"))
        return f(*a, **k)
    return w

def admin_required(f):
    @login_required
    @wraps(f)
    def w(*a, **k):
        if g.user.role not in ("admin", "superadmin"):
            abort(403)
        return f(*a, **k)
    return w

def log(text):
    db.session.add(AuditLog(admin_id=g.user.id, action=text))

@app.before_request
def load_user():
    g.user = None
    uid = session.get("uid")
    if not uid:
        return
    now = datetime.utcnow().timestamp()
    if now - session.get("last", 0) > app.config["IDLE_MINUTES"] * 60:
        session.clear()
        return
    u = db.session.get(User, uid)
    if u and u.status == "active":
        g.user = u
        session["last"] = now        # activity refreshes the idle timer
    else:
        session.clear()

def start(u):
    session.clear()
    session["uid"] = u.id
    session["last"] = datetime.utcnow().timestamp()

# ---------------- public + auth ----------------
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        pw = request.form.get("password", "")
        phone = clean_phone(request.form.get("phone", ""))
        if not (2 <= len(name) <= 80) or "@" not in email or len(pw) < 8 or phone is None:
            flash("Enter a name, a valid email, a password of 8+ characters and a valid phone number (or leave it empty).", "error")
        elif User.query.filter_by(email=email).first():
            flash("That email is already registered.", "error")
        else:
            u = User(name=name, email=email, phone=phone, password=generate_password_hash(pw))
            db.session.add(u); db.session.commit()
            start(u)
            flash("Welcome to SkillBridge! Add your skills to get matches.", "success")
            return redirect(url_for("skills"))
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = User.query.filter_by(email=request.form.get("email", "").strip().lower()).first()
        if not u or not check_password_hash(u.password, request.form.get("password", "")):
            flash("Wrong email or password.", "error")
        elif u.status != "active":
            flash("This account is suspended. Contact the administrator.", "error")
        else:
            start(u)
            return redirect(url_for("admin" if u.role != "user" else "dashboard"))
    return render_template("login.html")

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

# ---------------- user area ----------------
@app.route("/dashboard")
@login_required
def dashboard():
    if g.user.role != "user":
        return redirect(url_for("admin"))
    others = User.query.filter(User.role == "user", User.status == "active",
                               User.id != g.user.id).all()
    matches = []
    for u in others:
        pct, a, b = match(g.user, u)
        if pct > 0:
            matches.append((pct, u, a, b))
    matches.sort(key=lambda m: -m[0])
    mine = SkillRequest.query
    incoming = mine.filter_by(receiver_id=g.user.id, status="pending").all()
    outgoing = mine.filter_by(sender_id=g.user.id, status="pending").count()
    accepted = mine.filter(SkillRequest.status == "accepted",
                           (SkillRequest.sender_id == g.user.id) |
                           (SkillRequest.receiver_id == g.user.id)).all()
    parts = [g.user.bio, g.user.location, g.user.names("teach"), g.user.names("learn")]
    complete = round(100 * sum(1 for p in parts if p) / len(parts))
    return render_template("dashboard.html", matches=matches[:6], incoming=incoming,
                           outgoing=outgoing, accepted=accepted, complete=complete)

@app.route("/skills", methods=["GET", "POST"])
@login_required
def skills():
    if request.method == "POST":
        name = " ".join(request.form.get("name", "").split())[:60]
        cat, kind = request.form.get("category"), request.form.get("kind")
        level = request.form.get("level")
        if len(name) < 2 or kind not in ("teach", "learn") or cat not in CATEGORIES or level not in LEVELS:
            flash("Please fill every field correctly.", "error")
        else:
            sk = Skill.query.filter(db.func.lower(Skill.name) == name.lower()).first()
            if not sk:
                sk = Skill(name=name, category=cat); db.session.add(sk); db.session.flush()
            if UserSkill.query.filter_by(user_id=g.user.id, skill_id=sk.id, kind=kind).first():
                flash("You already added that skill.", "warning")
            else:
                db.session.add(UserSkill(user_id=g.user.id, skill_id=sk.id, kind=kind, level=level))
                db.session.commit()
                flash("Skill added.", "success")
        return redirect(url_for("skills"))
    return render_template("skills.html", cats=CATEGORIES, levels=LEVELS)

@app.post("/skills/<int:uid>/delete")
@login_required
def delete_skill(uid):
    us = db.get_or_404(UserSkill, uid)
    if us.user_id != g.user.id:
        abort(403)
    db.session.delete(us); db.session.commit()
    return redirect(url_for("skills"))

@app.route("/profile", methods=["GET", "POST"])
@login_required
def my_profile():
    if request.method == "POST":
        phone = clean_phone(request.form.get("phone", ""))
        if phone is None:
            flash("Enter a valid phone number, e.g. +8801XXXXXXXXX.", "error")
            return redirect(url_for("my_profile"))
        g.user.phone = phone
        g.user.bio = request.form.get("bio", "")[:500]
        g.user.location = request.form.get("location", "")[:80]
        db.session.commit()
        flash("Profile updated.", "success")
        return redirect(url_for("my_profile"))
    return render_template("profile.html", u=g.user, mine=True, chat_ok=False, show_phone=True)

@app.route("/user/<int:uid>")
@login_required
def profile(uid):
    u = db.get_or_404(User, uid)
    if u.status != "active" and g.user.role == "user":
        abort(404)
    chat_ok = g.user.role == "user" and can_chat(g.user, u)
    return render_template("profile.html", u=u, mine=False, chat_ok=chat_ok,
                           show_phone=chat_ok or g.user.role != "user")

@app.route("/browse")
@login_required
def browse():
    q, cat = request.args.get("q", "").strip(), request.args.get("cat", "")
    sub = UserSkill.query.join(Skill).filter(UserSkill.kind == "teach")
    if q:
        sub = sub.filter(Skill.name.ilike(f"%{q}%"))
    if cat:
        sub = sub.filter(Skill.category == cat)
    ids = {s.user_id for s in sub}
    users = User.query.filter(User.id.in_(ids), User.role == "user",
                              User.status == "active", User.id != g.user.id).all()
    results = sorted(((match(g.user, u), u) for u in users), key=lambda r: -r[0][0])
    return render_template("browse.html", results=results, q=q, cat=cat, cats=CATEGORIES)

@app.post("/request/<int:uid>")
@login_required
def send_request(uid):
    other = db.get_or_404(User, uid)
    sid = request.form.get("skill_id", type=int)
    ok = UserSkill.query.filter_by(user_id=other.id, skill_id=sid, kind="teach").first()
    if other.id == g.user.id or other.status != "active" or other.role != "user" or not ok:
        abort(400)
    if SkillRequest.query.filter_by(sender_id=g.user.id, receiver_id=other.id,
                                    skill_id=sid, status="pending").first():
        flash("You already sent that request.", "warning")
    else:
        db.session.add(SkillRequest(sender_id=g.user.id, receiver_id=other.id, skill_id=sid,
                                    message=request.form.get("message", "")[:300]))
        db.session.commit()
        flash("Request sent.", "success")
    return redirect(url_for("requests_page"))

@app.route("/requests")
@login_required
def requests_page():
    inc = SkillRequest.query.filter_by(receiver_id=g.user.id).order_by(SkillRequest.id.desc()).all()
    out = SkillRequest.query.filter_by(sender_id=g.user.id).order_by(SkillRequest.id.desc()).all()
    return render_template("requests.html", inc=inc, out=out)

@app.post("/requests/<int:rid>/<action>")
@login_required
def respond(rid, action):
    r = db.get_or_404(SkillRequest, rid)
    if r.status != "pending":
        abort(400)
    if action in ("accept", "reject") and r.receiver_id == g.user.id:
        r.status = "accepted" if action == "accept" else "rejected"
    elif action == "cancel" and r.sender_id == g.user.id:
        r.status = "cancelled"
    else:
        abort(403)
    db.session.commit()
    flash(f"Request {r.status}.", "success")
    return redirect(url_for("requests_page"))

# ---------------- messaging + Google Meet ----------------
@app.route("/messages")
@login_required
def messages():
    if g.user.role != "user":
        abort(403)
    others = User.query.filter(User.role == "user", User.status == "active", User.id != g.user.id).all()
    rows = [(match(g.user, u)[0], u) for u in others if can_chat(g.user, u)]
    rows.sort(key=lambda r: -r[0])
    return render_template("messages.html", rows=rows)

@app.route("/chat/<int:uid>", methods=["GET", "POST"])
@login_required
def chat(uid):
    other = db.get_or_404(User, uid)
    if g.user.role != "user" or not can_chat(g.user, other):
        abort(403)
    if request.method == "POST":
        body = request.form.get("body", "").strip()[:1000]
        kind = "meet" if request.form.get("kind") == "meet" else "text"
        if kind == "meet" and not MEET_RE.match(body):
            flash("That is not a valid Google Meet link (https://meet.google.com/abc-defg-hij).", "error")
        elif body:
            db.session.add(Message(sender_id=g.user.id, receiver_id=other.id, kind=kind, body=body))
            db.session.commit()
        return redirect(url_for("chat", uid=uid))
    M = Message
    msgs = M.query.filter(((M.sender_id == g.user.id) & (M.receiver_id == other.id)) |
                          ((M.sender_id == other.id) & (M.receiver_id == g.user.id))).order_by(M.id).all()
    return render_template("chat.html", other=other, msgs=msgs)

# ---------------- Video Studio ----------------
def allowed_video(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in VIDEO_EXTENSIONS

@app.errorhandler(413)
def upload_too_large(error):
    flash("The selected file is too large. Maximum video size is 250 MB.", "error")
    return redirect(url_for("upload_video"))

@app.route("/videos")
@login_required
def videos():
    q = request.args.get("q", "").strip()[:100]
    cat = request.args.get("cat", "")
    query = Video.query.join(User).filter(User.status == "active")
    if q:
        query = query.filter(Video.title.ilike(f"%{q}%") | Video.description.ilike(f"%{q}%"))
    if cat in VIDEO_CATEGORIES:
        query = query.filter(Video.category == cat)
    feed = query.order_by(Video.created.desc()).all()
    return render_template("videos.html", videos=feed, q=q, cat=cat, categories=VIDEO_CATEGORIES)

@app.route("/videos/upload", methods=["GET", "POST"])
@login_required
def upload_video():
    if g.user.role != "user":
        abort(403)
    if request.method == "POST":
        title = request.form.get("title", "").strip()[:120]
        description = request.form.get("description", "").strip()[:5000]
        category = request.form.get("category", "Other")
        file = request.files.get("video")
        if not title or len(title) < 3:
            flash("Please enter a video title (at least 3 characters).", "error")
        elif category not in VIDEO_CATEGORIES:
            flash("Please choose a valid category.", "error")
        elif not file or not file.filename:
            flash("Please choose a video file to upload.", "error")
        elif not allowed_video(file.filename):
            flash("Supported video formats: MP4, WebM, MOV and M4V.", "error")
        else:
            ext = secure_filename(file.filename).rsplit(".", 1)[1].lower()
            stored_name = f"{uuid.uuid4().hex}.{ext}"
            destination = VIDEO_UPLOAD_DIR / stored_name
            try:
                file.save(destination)
                video = Video(user_id=g.user.id, title=title, description=description,
                              filename=stored_name, category=category)
                db.session.add(video)
                db.session.commit()
                flash("Your video has been published to SkillBridge Video Studio!", "success")
                return redirect(url_for("watch_video", video_id=video.id))
            except Exception:
                db.session.rollback()
                destination.unlink(missing_ok=True)
                current_app.logger.exception("Video upload failed")
                flash("Video upload failed. Please try again.", "error")
    return render_template("video_upload.html", categories=VIDEO_CATEGORIES)

@app.route("/videos/<int:video_id>")
@login_required
def watch_video(video_id):
    video = db.get_or_404(Video, video_id)
    if video.creator.status != "active":
        abort(404)
    # Count a view only when a different user watches the upload.
    if video.user_id != g.user.id:
        video.views += 1
        db.session.commit()
    related = (Video.query.join(User).filter(Video.id != video.id,
                Video.category == video.category, User.status == "active")
               .order_by(Video.created.desc()).limit(6).all())
    return render_template("video_watch.html", video=video, related=related)

@app.post("/videos/<int:video_id>/delete")
@login_required
def delete_video(video_id):
    video = db.get_or_404(Video, video_id)
    if video.user_id != g.user.id and g.user.role != "superadmin":
        abort(403)
    path = VIDEO_UPLOAD_DIR / video.filename
    db.session.delete(video)
    db.session.commit()
    path.unlink(missing_ok=True)
    flash("Video deleted.", "success")
    return redirect(url_for("videos"))

# ---------------- admin ----------------
@app.route("/admin")
@admin_required
def admin():
    q = request.args.get("q", "").strip()
    users = User.query.filter(User.role == "user")
    if q:
        users = users.filter(User.name.ilike(f"%{q}%") | User.email.ilike(f"%{q}%"))
    base = User.query.filter(User.role == "user")
    stats = {"Total users": base.count(),
             "Active": base.filter_by(status="active").count(),
             "Suspended": base.filter_by(status="suspended").count(),
             "Categories": len(CATEGORIES),
             "Exchanges": SkillRequest.query.filter_by(status="accepted").count(),
             "Pending requests": SkillRequest.query.filter_by(status="pending").count()}
    pop = (db.session.query(Skill.name, db.func.count(UserSkill.id)).join(UserSkill)
           .filter(UserSkill.kind == "teach").group_by(Skill.name)
           .order_by(db.func.count(UserSkill.id).desc()).limit(6).all())
    logs = AuditLog.query.order_by(AuditLog.id.desc()).limit(10).all()
    return render_template("admin.html", users=users.all(), stats=stats,
                           pop=[[n, c] for n, c in pop], logs=logs, q=q)

@app.post("/admin/user/<int:uid>/<action>")
@admin_required
def admin_user(uid, action):
    u = db.get_or_404(User, uid)
    if u.role != "user":
        abort(403)
    if action == "suspend":
        u.status = "suspended"
    elif action == "activate":
        u.status = "active"
    elif action == "delete" and g.user.role == "superadmin":   # only Super Admin may delete
        SkillRequest.query.filter((SkillRequest.sender_id == u.id) |
                                  (SkillRequest.receiver_id == u.id)).delete()
        db.session.delete(u)
    else:
        abort(403)
    log(f"{action} user {u.email}")
    db.session.commit()
    flash(f"Done: {action}.", "success")
    return redirect(url_for("admin"))

# ---------------- demo data ----------------
def seed():
    if User.query.first():
        return
    cat = {"Python": "Programming", "Graphic Design": "Graphic Design",
           "Web Development": "Web Development", "Digital Marketing": "Digital Marketing",
           "Cybersecurity": "Cybersecurity", "English Language": "English Language",
           "Photography": "Photography", "Video Editing": "Video Editing"}
    sk = {n: Skill(name=n, category=c) for n, c in cat.items()}
    db.session.add_all(sk.values())
    for n, e, r in [("Sanjid", "sanjid@skillbridge.test", "superadmin"),
                    ("Tawhid", "tawhid@skillbridge.test", "admin")]:
        db.session.add(User(name=n, email=e, role=r, password=generate_password_hash("Admin@1234")))
    demo = [("Rahim", "Python", "Graphic Design"), ("Ayesha", "Graphic Design", "Python"),
            ("Karim", "Web Development", "Digital Marketing"), ("Nusrat", "Digital Marketing", "Web Development"),
            ("Fahim", "Cybersecurity", "English Language"), ("Sadia", "English Language", "Cybersecurity"),
            ("Tanvir", "Photography", "Video Editing"), ("Rafi", "Video Editing", "Photography")]
    users = {}
    for n, t, l in demo:
        u = User(name=n, email=f"{n.lower()}@skillbridge.test", password=generate_password_hash("Pass@1234"),
                 bio=f"Hi, I'm {n}. Happy to swap skills!", location="Dhaka",
                 phone=f"+88017000000{len(users) + 1:02d}")   # demo numbers
        db.session.add(u); db.session.flush(); users[n] = u
        db.session.add_all([UserSkill(user_id=u.id, skill_id=sk[t].id, kind="teach", level="Intermediate"),
                            UserSkill(user_id=u.id, skill_id=sk[l].id, kind="learn", level="Beginner")])
    db.session.add(SkillRequest(sender_id=users["Rahim"].id, receiver_id=users["Ayesha"].id,
                                skill_id=sk["Graphic Design"].id, message="Python for Design swap?"))
    db.session.commit()

with app.app_context():
    db.create_all()
    if "phone" not in [c["name"] for c in inspect(db.engine).get_columns("user")]:   # upgrade older DBs
        tbl = db.engine.dialect.identifier_preparer.quote("user")
        db.session.execute(text(f"ALTER TABLE {tbl} ADD COLUMN phone VARCHAR(20) DEFAULT ''"))
        db.session.commit()
    seed()

if __name__ == "__main__":
    app.run(debug=False)
