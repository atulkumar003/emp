import os
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user, logout_user, login_required, current_user
)


# ===== APP SETUP =====
app = Flask(
    __name__,
    template_folder="../frontend/templates",
    static_folder="../frontend/static",
)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-secret-key")

db_url = os.environ.get("DATABASE_URL", "sqlite:///emp.db")
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql://", 1)

app.config["SQLALCHEMY_DATABASE_URI"] = db_url
# Neon sleep ke baad connection tootne par auto-reconnect ke liye
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True, "pool_recycle": 300}

db = SQLAlchemy(app)

login_manager = LoginManager(app)
login_manager.login_view = "login"


@login_manager.user_loader
def load_user(user_id):
    user = db.session.get(User, int(user_id))
    if user is None or user.status != "active":
        return None
    return user


# ===== MODELS (TABLES) =====
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)       # admin / examiner / student
    status = db.Column(db.String(20), default="active")   # active / pending / deactivated
    phone = db.Column(db.String(20))
    department = db.Column(db.String(100))


class Course(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    status = db.Column(db.String(20), default="active")   # active / inactive

    examinations = db.relationship("Examination", backref="course")


class Examination(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey("course.id"), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    exam_type = db.Column(db.String(30), nullable=False)  # Viva / Practical / Project Demo / Assessment
    duration = db.Column(db.Integer, nullable=False)      # in minutes
    max_marks = db.Column(db.Integer, nullable=False)
    slot_creation_start = db.Column(db.Date)
    slot_creation_end = db.Column(db.Date)
    booking_start = db.Column(db.Date)
    booking_end = db.Column(db.Date)
    status = db.Column(db.String(20), default="Draft")    # Draft / Slot Creation / Booking Open / Closed / Completed
    examiner_id = db.Column(db.Integer, db.ForeignKey("user.id"))  # assigned examiner

    examiner = db.relationship("User", backref="assigned_exams")


class Rubric(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey("examination.id"), nullable=False)
    criterion = db.Column(db.String(100), nullable=False)
    max_marks = db.Column(db.Integer, nullable=False)
    weightage = db.Column(db.Float, default=1.0)
    description = db.Column(db.Text)

    exam = db.relationship("Examination", backref="rubrics")


class Slot(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey("examination.id"), nullable=False)
    examiner_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    date = db.Column(db.Date, nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    capacity = db.Column(db.Integer, nullable=False)
    available_seats = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), default="Available")  # Available / Full / Cancelled / Completed

    exam = db.relationship("Examination", backref="slots")
    examiner = db.relationship("User", backref="slots")

class Booking(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    slot_id = db.Column(db.Integer, db.ForeignKey("slot.id"), nullable=False)
    booking_date = db.Column(db.DateTime, default=datetime.now)
    status = db.Column(db.String(20), default="Booked")  # Booked / Cancelled / Completed

    student = db.relationship("User", backref="bookings")
    slot = db.relationship("Slot", backref="bookings")

class Evaluation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("booking.id"), unique=True, nullable=False)
    total_marks = db.Column(db.Float, default=0)
    remarks = db.Column(db.Text)
    published = db.Column(db.Boolean, default=False)
    evaluated_on = db.Column(db.DateTime, default=datetime.now)

    booking = db.relationship("Booking", backref=db.backref("evaluation", uselist=False))


class RubricScore(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    evaluation_id = db.Column(db.Integer, db.ForeignKey("evaluation.id"), nullable=False)
    rubric_id = db.Column(db.Integer, db.ForeignKey("rubric.id"), nullable=False)
    marks = db.Column(db.Float, nullable=False)

    evaluation = db.relationship("Evaluation", backref="scores")
    rubric = db.relationship("Rubric")

# ===== HOME ROUTE =====
@app.route("/")
def home():
    return render_template("home.html")


# ===== AUTH ROUTES =====

@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "")
        phone = request.form.get("phone", "")
        department = request.form.get("department", "")

        if not name or not email or len(password) < 4:
            flash("Name, email and a password of at least 4 characters are required.", "danger")
            return redirect(url_for("register"))

        if role not in ("student", "examiner"):
            flash("Invalid role.", "danger")
            return redirect(url_for("register"))

        if User.query.filter_by(email=email).first():
            flash("This email is already registered.", "danger")
            return redirect(url_for("register"))

        if role == "examiner":
            status = "pending"
        else:
            status = "active"

        user = User(
            name=name,
            email=email,
            password=generate_password_hash(password),
            role=role,
            status=status,
            phone=phone,
            department=department,
        )
        db.session.add(user)
        db.session.commit()

        if role == "examiner":
            flash("Registered. Please wait for admin approval before logging in.", "info")
        else:
            flash("Registered successfully. You can log in now.", "success")
        return redirect(url_for("login"))

    return render_template("auth/register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()

        if user is None or not check_password_hash(user.password, password):
            flash("Invalid email or password.", "danger")
            return redirect(url_for("login"))

        if user.status == "pending":
            flash("Your account is waiting for admin approval.", "warning")
            return redirect(url_for("login"))

        if user.status == "deactivated":
            flash("Your account is deactivated.", "danger")
            return redirect(url_for("login"))

        login_user(user)
        return redirect(url_for("dashboard"))

    return render_template("auth/login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("home"))

# ===== ROLE CHECK =====
def admin_only():
    if current_user.role != "admin":
        flash("You are not allowed to open that page.", "danger")
        return False
    return True


# ===== DASHBOARD SWITCH =====
@app.route("/dashboard")
@login_required
def dashboard():
    if current_user.role == "admin":
        return redirect(url_for("admin_dashboard"))
    if current_user.role == "examiner":
        return redirect(url_for("examiner_dashboard"))
    return redirect(url_for("student_dashboard"))


# ===== ADMIN ROUTES =====
@app.route("/admin/dashboard")
@login_required
def admin_dashboard():
    if not admin_only():
        return redirect(url_for("home"))

    counts = {
        "courses": Course.query.count(),
        "exams": Examination.query.count(),
        "examiners": User.query.filter_by(role="examiner").count(),
        "students": User.query.filter_by(role="student").count(),
        "slots": Slot.query.count(),
        "bookings": Booking.query.count(),
    }
    pending = User.query.filter_by(role="examiner", status="pending").count()
    return render_template("admin/dashboard.html", counts=counts, pending=pending)




@app.route("/admin/examiners/<int:user_id>/<action>", methods=["POST"])
@login_required
def admin_examiner_action(user_id, action):
    if not admin_only():
        return redirect(url_for("home"))

    examiner = db.session.get(User, user_id)
    if examiner is None or examiner.role != "examiner":
        flash("Examiner not found.", "danger")
        return redirect(url_for("admin_examiners"))

    if action in ("approve", "activate"):
        examiner.status = "active"
        flash(f"{examiner.name} is now active.", "success")
    elif action == "deactivate":
        examiner.status = "deactivated"
        flash(f"{examiner.name} is deactivated.", "warning")

    db.session.commit()
    return redirect(url_for("admin_examiners"))

@app.route("/admin/courses")
@login_required
def admin_courses():
    if not admin_only():
        return redirect(url_for("home"))

    courses = Course.query.all()
    return render_template("admin/courses.html", courses=courses)


@app.route("/admin/courses/add", methods=["GET", "POST"])
@login_required
def admin_course_add():
    if not admin_only():
        return redirect(url_for("home"))

    if request.method == "POST":
        code = request.form["code"].strip()
        name = request.form["name"].strip()
        description = request.form["description"]

        if Course.query.filter_by(code=code).first():
            flash("This course code already exists.", "danger")
            return redirect(url_for("admin_course_add"))

        course = Course(code=code, name=name, description=description, status="active")
        db.session.add(course)
        db.session.commit()
        flash("Course added.", "success")
        return redirect(url_for("admin_courses"))

    return render_template("admin/course_form.html", course=None)


@app.route("/admin/courses/<int:course_id>/edit", methods=["GET", "POST"])
@login_required
def admin_course_edit(course_id):
    if not admin_only():
        return redirect(url_for("home"))

    course = db.session.get(Course, course_id)
    if course is None:
        flash("Course not found.", "danger")
        return redirect(url_for("admin_courses"))

    if request.method == "POST":
        code = request.form["code"].strip()
        other = Course.query.filter_by(code=code).first()
        if other and other.id != course.id:
            flash("This course code already exists.", "danger")
            return redirect(url_for("admin_course_edit", course_id=course.id))

        course.code = code
        course.name = request.form["name"].strip()
        course.description = request.form["description"]
        course.status = request.form["status"]
        db.session.commit()
        flash("Course updated.", "success")
        return redirect(url_for("admin_courses"))

    return render_template("admin/course_form.html", course=course)


@app.route("/admin/courses/<int:course_id>/delete", methods=["POST"])
@login_required
def admin_course_delete(course_id):
    if not admin_only():
        return redirect(url_for("home"))

    course = db.session.get(Course, course_id)
    if course is None:
        flash("Course not found.", "danger")
    elif course.examinations:
        flash("This course has examinations, so it cannot be deleted. Set it to inactive instead.", "warning")
    else:
        db.session.delete(course)
        db.session.commit()
        flash("Course deleted.", "success")
    return redirect(url_for("admin_courses"))

EXAM_TYPES = ["Viva", "Practical", "Project Demo", "Assessment"]
EXAM_STATUSES = ["Draft", "Slot Creation", "Booking Open", "Closed", "Completed"]


def read_date(text):
    if not text:
        return None
    return datetime.strptime(text, "%Y-%m-%d").date()


def read_exam_form(exam):
    """Copy form values into an Examination object. Returns an error text or None."""
    try:
        exam.course_id = int(request.form["course_id"])
        exam.name = request.form["name"].strip()
        exam.exam_type = request.form["exam_type"]
        exam.duration = int(request.form["duration"])
        exam.max_marks = int(request.form["max_marks"])
        exam.slot_creation_start = read_date(request.form["slot_creation_start"])
        exam.slot_creation_end = read_date(request.form["slot_creation_end"])
        exam.booking_start = read_date(request.form["booking_start"])
        exam.booking_end = read_date(request.form["booking_end"])
        exam.status = request.form["status"]

        examiner_id = request.form["examiner_id"]
        exam.examiner_id = int(examiner_id) if examiner_id else None
    except (ValueError, KeyError):
        return "Please fill all fields with valid values."
    if not exam.name:
        return "Examination name cannot be empty."

    if exam.exam_type not in EXAM_TYPES or exam.status not in EXAM_STATUSES:
        return "Invalid exam type or status."
    if exam.duration <= 0 or exam.max_marks <= 0:
        return "Duration and maximum marks must be more than 0."
    if exam.slot_creation_start and exam.slot_creation_end and exam.slot_creation_end < exam.slot_creation_start:
        return "Slot creation end date is before its start date."
    if exam.booking_start and exam.booking_end and exam.booking_end < exam.booking_start:
        return "Booking end date is before its start date."
    if exam.slot_creation_start and exam.booking_start and exam.booking_start < exam.slot_creation_start:
        return "Booking cannot start before slot creation starts."
    return None

def search_conditions(q, *columns, id_column=None):
    """Builds an OR condition: text match on the columns, plus ID match if q is a number."""
    conditions = [col.like(f"%{q}%") for col in columns]
    if id_column is not None and q.isdigit():
        conditions.append(id_column == int(q))
    return db.or_(*conditions)


@app.route("/admin/examiners")
@login_required
def admin_examiners():
    if not admin_only():
        return redirect(url_for("home"))

    q = request.args.get("q", "").strip()
    query = User.query.filter_by(role="examiner")
    if q:
        query = query.filter(search_conditions(q, User.name, User.email, id_column=User.id))
    return render_template("admin/examiners.html", examiners=query.all(), q=q)


@app.route("/admin/examiners/add", methods=["GET", "POST"])
@login_required
def admin_examiner_add():
    if not admin_only():
        return redirect(url_for("home"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        if not name or not email or len(password) < 4:
            flash("Name, email and a password of at least 4 characters are required.", "danger")
            return redirect(url_for("admin_examiner_add"))
        if User.query.filter_by(email=email).first():
            flash("This email is already registered.", "danger")
            return redirect(url_for("admin_examiner_add"))

        examiner = User(
            name=name, email=email, password=generate_password_hash(password),
            role="examiner", status="active",
            phone=request.form.get("phone", ""),
            department=request.form.get("department", ""),
        )
        db.session.add(examiner)
        db.session.commit()
        flash("Examiner added and activated.", "success")
        return redirect(url_for("admin_examiners"))

    return render_template("admin/examiner_form.html")


@app.route("/admin/exams")
@login_required
def admin_exams():
    if not admin_only():
        return redirect(url_for("home"))

    q = request.args.get("q", "").strip()
    query = Examination.query.join(Course)
    if q:
        query = query.filter(
            search_conditions(q, Examination.name, Course.name, Course.code, id_column=Examination.id)
        )
    return render_template("admin/exams.html", exams=query.all(), q=q)

@app.route("/admin/exams/add", methods=["GET", "POST"])
@login_required
def admin_exam_add():
    if not admin_only():
        return redirect(url_for("home"))

    if request.method == "POST":
        exam = Examination()
        error = read_exam_form(exam)
        if error:
            flash(error, "danger")
            return redirect(url_for("admin_exam_add"))
        db.session.add(exam)
        db.session.commit()
        flash("Examination added.", "success")
        return redirect(url_for("admin_exams"))

    return render_template(
        "admin/exam_form.html", exam=None,
        courses=Course.query.filter_by(status="active").all(),
        examiners=User.query.filter_by(role="examiner", status="active").all(),
        types=EXAM_TYPES, statuses=EXAM_STATUSES,
    )


@app.route("/admin/exams/<int:exam_id>/edit", methods=["GET", "POST"])
@login_required
def admin_exam_edit(exam_id):
    if not admin_only():
        return redirect(url_for("home"))

    exam = db.session.get(Examination, exam_id)
    if exam is None:
        flash("Examination not found.", "danger")
        return redirect(url_for("admin_exams"))

    if request.method == "POST":
        error = read_exam_form(exam)
        if error:
            db.session.rollback()
            flash(error, "danger")
            return redirect(url_for("admin_exam_edit", exam_id=exam_id))
        db.session.commit()
        flash("Examination updated.", "success")
        return redirect(url_for("admin_exams"))

    return render_template(
        "admin/exam_form.html", exam=exam,
        courses=Course.query.all(),
        examiners=User.query.filter_by(role="examiner", status="active").all(),
        types=EXAM_TYPES, statuses=EXAM_STATUSES,
    )


@app.route("/admin/exams/<int:exam_id>/delete", methods=["POST"])
@login_required
def admin_exam_delete(exam_id):
    if not admin_only():
        return redirect(url_for("home"))

    exam = db.session.get(Examination, exam_id)
    if exam is None:
        flash("Examination not found.", "danger")
    elif exam.slots:
        flash("This exam has slots, so it cannot be deleted. Set its status to Closed instead.", "warning")
    else:
        for r in exam.rubrics:
            db.session.delete(r)
        db.session.delete(exam)
        db.session.commit()
        flash("Examination deleted.", "success")
    return redirect(url_for("admin_exams"))


@app.route("/admin/exams/<int:exam_id>/rubrics", methods=["GET", "POST"])
@login_required
def admin_rubrics(exam_id):
    if not admin_only():
        return redirect(url_for("home"))

    exam = db.session.get(Examination, exam_id)
    if exam is None:
        flash("Examination not found.", "danger")
        return redirect(url_for("admin_exams"))

    total = sum(r.max_marks for r in exam.rubrics)

    if request.method == "POST":
        try:
            criterion = request.form["criterion"].strip()
            max_marks = int(request.form["max_marks"])
            weightage = float(request.form["weightage"] or 1)
            description = request.form["description"]
        except (ValueError, KeyError):
            flash("Please enter valid values.", "danger")
            return redirect(url_for("admin_rubrics", exam_id=exam.id))

        if max_marks <= 0 or not criterion:
            flash("Maximum marks must be more than 0.", "danger")
        elif total + max_marks > exam.max_marks:
            flash(f"Total rubric marks cannot be more than {exam.max_marks}. You have {exam.max_marks - total} left.", "danger")
        else:
            rubric = Rubric(
                exam_id=exam.id,
                criterion=criterion,
                max_marks=max_marks,
                weightage=weightage,
                description=description,
            )
            db.session.add(rubric)
            db.session.commit()
            flash("Rubric criterion added.", "success")
        return redirect(url_for("admin_rubrics", exam_id=exam.id))

    return render_template("admin/rubrics.html", exam=exam, total=total)


@app.route("/admin/rubrics/<int:rubric_id>/delete", methods=["POST"])
@login_required
def admin_rubric_delete(rubric_id):
    if not admin_only():
        return redirect(url_for("home"))

    rubric = db.session.get(Rubric, rubric_id)
    if rubric is None:
        flash("Rubric not found.", "danger")
        return redirect(url_for("admin_exams"))

    exam_id = rubric.exam_id
    if RubricScore.query.filter_by(rubric_id=rubric.id).first():
        flash("This criterion already has marks saved, so it cannot be deleted.", "warning")
    else:
        db.session.delete(rubric)
        db.session.commit()
        flash("Rubric criterion deleted.", "success")
    return redirect(url_for("admin_rubrics", exam_id=exam_id))

@app.route("/admin/exams/<int:exam_id>/phase/<phase>", methods=["POST"])
@login_required
def admin_exam_phase(exam_id, phase):
    if not admin_only():
        return redirect(url_for("home"))

    exam = db.session.get(Examination, exam_id)
    if exam is None:
        flash("Examination not found.", "danger")
        return redirect(url_for("admin_exams"))

    if phase == "open_slots":
        if exam.examiner_id is None:
            flash("Assign an examiner to this exam before opening slot creation.", "warning")
            return redirect(url_for("admin_exams"))
        exam.status = "Slot Creation"
        flash("Slot creation is now open.", "success")
    elif phase == "close_slots":
        exam.status = "Draft"
        flash("Slot creation is closed.", "info")
    elif phase == "open_booking":
        if not exam.slots:
            flash("No slots exist yet, so booking cannot be opened.", "warning")
            return redirect(url_for("admin_exams"))
        exam.status = "Booking Open"
        flash("Student booking is now open.", "success")
    elif phase == "close_booking":
        exam.status = "Closed"
        flash("Student booking is closed.", "info")
    elif phase == "complete":
        exam.status = "Completed"
        flash("Examination marked as completed.", "success")
    else:
        flash("Unknown action.", "danger")

    db.session.commit()
    return redirect(url_for("admin_exams"))

@app.route("/admin/students")
@login_required
def admin_students():
    if not admin_only():
        return redirect(url_for("home"))

    q = request.args.get("q", "").strip()
    query = User.query.filter_by(role="student")
    if q:
        query = query.filter(search_conditions(q, User.name, User.email, id_column=User.id))
    return render_template("admin/students.html", students=query.all(), q=q)


@app.route("/admin/slots")
@login_required
def admin_slots():
    if not admin_only():
        return redirect(url_for("home"))

    slots = Slot.query.order_by(Slot.date, Slot.start_time).all()
    return render_template("admin/slots.html", slots=slots)


@app.route("/admin/bookings")
@login_required
def admin_bookings():
    if not admin_only():
        return redirect(url_for("home"))

    q = request.args.get("q", "").strip()
    query = (
        Booking.query
        .join(User, Booking.student_id == User.id)
        .join(Slot, Booking.slot_id == Slot.id)
        .join(Examination, Slot.exam_id == Examination.id)
    )
    if q:
        query = query.filter(
            search_conditions(q, User.name, Examination.name, id_column=Booking.id)
        )
    bookings = query.order_by(Booking.id.desc()).all()
    return render_template("admin/bookings.html", bookings=bookings, q=q)


@app.route("/admin/bookings/<int:booking_id>/reschedule", methods=["GET", "POST"])
@login_required
def admin_booking_reschedule(booking_id):
    if not admin_only():
        return redirect(url_for("home"))

    booking = db.session.get(Booking, booking_id)
    if booking is None:
        flash("Booking not found.", "danger")
        return redirect(url_for("admin_bookings"))
    if booking.status != "Booked":
        flash("Only bookings with status Booked can be rescheduled.", "warning")
        return redirect(url_for("admin_bookings"))

    old_slot = booking.slot
    other_slots = Slot.query.filter(
        Slot.exam_id == old_slot.exam_id,
        Slot.id != old_slot.id,
        Slot.status == "Available",
        Slot.available_seats > 0,
    ).all()

    if request.method == "POST":
        new_slot = db.session.get(Slot, int(request.form["slot_id"]))
        if new_slot is None or new_slot not in other_slots:
            flash("Please choose a valid slot with free seats.", "danger")
            return redirect(url_for("admin_booking_reschedule", booking_id=booking.id))

        old_slot.available_seats += 1
        if old_slot.status == "Full":
            old_slot.status = "Available"

        new_slot.available_seats -= 1
        if new_slot.available_seats == 0:
            new_slot.status = "Full"

        booking.slot = new_slot
        db.session.commit()
        flash("Booking rescheduled.", "success")
        return redirect(url_for("admin_bookings"))

    return render_template(
        "admin/reschedule.html", booking=booking, old_slot=old_slot, slots=other_slots
    )


@app.route("/admin/exams/<int:exam_id>/change-examiner", methods=["GET", "POST"])
@login_required
def admin_change_examiner(exam_id):
    if not admin_only():
        return redirect(url_for("home"))

    exam = db.session.get(Examination, exam_id)
    if exam is None:
        flash("Examination not found.", "danger")
        return redirect(url_for("admin_exams"))
    if exam.status == "Completed":
        flash("A completed examination cannot change its examiner.", "warning")
        return redirect(url_for("admin_exams"))

    examiners = User.query.filter_by(role="examiner", status="active").all()

    if request.method == "POST":
        new_examiner = db.session.get(User, int(request.form["examiner_id"]))
        if new_examiner is None or new_examiner.role != "examiner" or new_examiner.status != "active":
            flash("Please choose an active examiner.", "danger")
            return redirect(url_for("admin_change_examiner", exam_id=exam.id))

        exam.examiner_id = new_examiner.id
        for slot in exam.slots:
            slot.examiner_id = new_examiner.id
        db.session.commit()
        flash(f"Examiner changed to {new_examiner.name}. Slots moved too.", "success")
        return redirect(url_for("admin_exams"))

    return render_template("admin/change_examiner.html", exam=exam, examiners=examiners)


# ===== EXAMINER ROUTES =====
def examiner_only():
    if current_user.role != "examiner":
        flash("You are not allowed to open that page.", "danger")
        return False
    return True


def read_time(text):
    return datetime.strptime(text, "%H:%M").time()


def slot_creation_problem(exam):
    """Returns a message if slots cannot be created now, else None."""
    today = datetime.now().date()
    if exam.status != "Slot Creation":
        return "Slot creation is not open for this exam."
    if exam.slot_creation_start and today < exam.slot_creation_start:
        return "Slot creation has not started yet."
    if exam.slot_creation_end and today > exam.slot_creation_end:
        return "Slot creation period is over."
    return None


def slot_overlaps(examiner_id, slot_date, start_time, end_time, ignore_id=None):
    """True if this examiner already has a slot that overlaps this time."""
    query = Slot.query.filter(
        Slot.examiner_id == examiner_id,
        Slot.date == slot_date,
        Slot.start_time < end_time,
        Slot.end_time > start_time,
    )
    if ignore_id:
        query = query.filter(Slot.id != ignore_id)
    return query.first() is not None


def slot_can_change(slot):
    """A slot can be edited or deleted only before booking starts and with no bookings."""
    exam = slot.exam
    today = datetime.now().date()
    if exam.status in ("Booking Open", "Closed", "Completed"):
        return False
    if exam.booking_start and today >= exam.booking_start:
        return False
    return len(slot.bookings) == 0


@app.route("/examiner/dashboard")
@login_required
def examiner_dashboard():
    if not examiner_only():
        return redirect(url_for("home"))

    exams = Examination.query.filter_by(examiner_id=current_user.id).all()
    slots_count = Slot.query.filter_by(examiner_id=current_user.id).count()
    bookings = (
        Booking.query.join(Slot)
        .filter(Slot.examiner_id == current_user.id, Booking.status.in_(["Booked", "Completed"]))
        .all()
    )
    booked_count = len(bookings)
    pending = len([b for b in bookings if b.evaluation is None])
    return render_template(
        "examiner/dashboard.html",
        exams=exams, slots_count=slots_count,
        booked_count=booked_count, pending=pending,
    )


@app.route("/examiner/exams/<int:exam_id>/slots", methods=["GET", "POST"])
@login_required
def examiner_slots(exam_id):
    if not examiner_only():
        return redirect(url_for("home"))

    exam = db.session.get(Examination, exam_id)
    if exam is None or exam.examiner_id != current_user.id:
        flash("This examination is not assigned to you.", "danger")
        return redirect(url_for("examiner_dashboard"))

    if request.method == "POST":
        problem = slot_creation_problem(exam)
        if problem:
            flash(problem, "warning")
            return redirect(url_for("examiner_slots", exam_id=exam.id))

        try:
            slot_date = read_date(request.form["date"])
            start_time = read_time(request.form["start_time"])
            end_time = read_time(request.form["end_time"])
            capacity = int(request.form["capacity"])
        except (ValueError, KeyError, TypeError):
            flash("Please enter a valid date, time and capacity.", "danger")
            return redirect(request.url)

        if slot_date < datetime.now().date():
            flash("Slot date cannot be in the past.", "danger")
        elif end_time <= start_time:
            flash("End time must be after start time.", "danger")
        elif capacity < 1:
            flash("Capacity must be at least 1.", "danger")
        elif slot_overlaps(current_user.id, slot_date, start_time, end_time):
            flash("You already have a slot that overlaps this time.", "danger")
        else:
            slot = Slot(
                exam_id=exam.id,
                examiner_id=current_user.id,
                date=slot_date,
                start_time=start_time,
                end_time=end_time,
                capacity=capacity,
                available_seats=capacity,
                status="Available",
            )
            db.session.add(slot)
            db.session.commit()
            flash("Slot created.", "success")
        return redirect(url_for("examiner_slots", exam_id=exam.id))

    my_slots = Slot.query.filter_by(exam_id=exam.id, examiner_id=current_user.id).all()
    can_create = slot_creation_problem(exam) is None
    return render_template(
        "examiner/slots.html",
        exam=exam, slots=my_slots, can_create=can_create,
        slot_can_change=slot_can_change,
    )


@app.route("/examiner/slots/<int:slot_id>/edit", methods=["GET", "POST"])
@login_required
def examiner_slot_edit(slot_id):
    if not examiner_only():
        return redirect(url_for("home"))

    slot = db.session.get(Slot, slot_id)
    if slot is None or slot.examiner_id != current_user.id:
        flash("Slot not found.", "danger")
        return redirect(url_for("examiner_dashboard"))

    if not slot_can_change(slot):
        flash("This slot can no longer be changed.", "warning")
        return redirect(url_for("examiner_slots", exam_id=slot.exam_id))

    if request.method == "POST":
        try:
            slot_date = read_date(request.form["date"])
            start_time = read_time(request.form["start_time"])
            end_time = read_time(request.form["end_time"])
            capacity = int(request.form["capacity"])
        except (ValueError, KeyError, TypeError):
            flash("Please enter a valid date, time and capacity.", "danger")
            return redirect(request.url)

        if slot_date < datetime.now().date():
            flash("Slot date cannot be in the past.", "danger")
        elif end_time <= start_time:
            flash("End time must be after start time.", "danger")
        elif capacity < 1:
            flash("Capacity must be at least 1.", "danger")
        elif slot_overlaps(current_user.id, slot_date, start_time, end_time, ignore_id=slot.id):
            flash("You already have a slot that overlaps this time.", "danger")
        else:
            slot.date = slot_date
            slot.start_time = start_time
            slot.end_time = end_time
            slot.capacity = capacity
            slot.available_seats = capacity
            db.session.commit()
            flash("Slot updated.", "success")
            return redirect(url_for("examiner_slots", exam_id=slot.exam_id))
        return redirect(url_for("examiner_slot_edit", slot_id=slot.id))

    return render_template("examiner/slot_edit.html", slot=slot)


@app.route("/examiner/slots/<int:slot_id>/delete", methods=["POST"])
@login_required
def examiner_slot_delete(slot_id):
    if not examiner_only():
        return redirect(url_for("home"))

    slot = db.session.get(Slot, slot_id)
    if slot is None or slot.examiner_id != current_user.id:
        flash("Slot not found.", "danger")
        return redirect(url_for("examiner_dashboard"))

    exam_id = slot.exam_id
    if not slot_can_change(slot):
        flash("This slot can no longer be deleted.", "warning")
    else:
        db.session.delete(slot)
        db.session.commit()
        flash("Slot deleted.", "success")
    return redirect(url_for("examiner_slots", exam_id=exam_id))

# ===== STUDENT ROUTES =====
def student_only():
    if current_user.role != "student":
        flash("You are not allowed to open that page.", "danger")
        return False
    return True


def booking_problem(exam):
    """Returns a message if booking is not allowed now, else None."""
    today = datetime.now().date()
    if exam.status != "Booking Open":
        return "Booking is not open for this exam."
    if exam.booking_start and today < exam.booking_start:
        return "Booking has not started yet."
    if exam.booking_end and today > exam.booking_end:
        return "Booking period is over."
    return None


def active_booking(student_id, exam_id):
    """Returns the student's current Booked or Completed booking for this exam, or None."""
    return (
        Booking.query.join(Slot)
        .filter(
            Booking.student_id == student_id,
            Booking.status.in_(["Booked", "Completed"]),
            Slot.exam_id == exam_id,
        )
        .first()
    )


@app.route("/student/dashboard")
@login_required
def student_dashboard():
    if not student_only():
        return redirect(url_for("home"))

    open_exams = Examination.query.filter_by(status="Booking Open").all()
    my_bookings = Booking.query.filter_by(student_id=current_user.id, status="Booked").all()
    today = datetime.now().date()
    upcoming = [b for b in my_bookings if b.slot.date >= today]
    results = [
        b for b in Booking.query.filter_by(student_id=current_user.id).all()
        if b.evaluation and b.evaluation.published
    ]
    return render_template(
        "student/dashboard.html",
        open_exams=open_exams, my_bookings=my_bookings,
        upcoming=upcoming, results=results,
    )


@app.route("/student/exams")
@login_required
def student_exams():
    if not student_only():
        return redirect(url_for("home"))

    search = request.args.get("search", "").strip()
    exam_type = request.args.get("exam_type", "")

    query = Examination.query.join(Course).filter(Examination.status == "Booking Open")
    if search:
        like = f"%{search}%"
        query = query.filter(db.or_(Examination.name.like(like), Course.name.like(like), Course.code.like(like)))
    if exam_type:
        query = query.filter(Examination.exam_type == exam_type)

    return render_template(
        "student/exams.html",
        exams=query.all(), search=search, exam_type=exam_type, types=EXAM_TYPES,
    )


@app.route("/student/exams/<int:exam_id>")
@login_required
def student_exam_detail(exam_id):
    if not student_only():
        return redirect(url_for("home"))

    exam = db.session.get(Examination, exam_id)
    if exam is None:
        flash("Examination not found.", "danger")
        return redirect(url_for("student_exams"))

    slots = Slot.query.filter_by(exam_id=exam.id).filter(Slot.status != "Cancelled").all()
    return render_template(
        "student/exam_detail.html",
        exam=exam, slots=slots,
        my_booking=active_booking(current_user.id, exam.id),
        problem=booking_problem(exam),
    )


@app.route("/student/slots/<int:slot_id>/book", methods=["POST"])
@login_required
def student_book(slot_id):
    if not student_only():
        return redirect(url_for("home"))

    slot = db.session.get(Slot, slot_id)
    if slot is None:
        flash("Slot not found.", "danger")
        return redirect(url_for("student_exams"))

    exam = slot.exam
    back = redirect(url_for("student_exam_detail", exam_id=exam.id))

    problem = booking_problem(exam)
    if problem:
        flash(problem, "warning")
    elif active_booking(current_user.id, exam.id):
        flash("You already have a booking for this examination.", "warning")
    elif datetime.combine(slot.date, slot.start_time) < datetime.now():
        flash("This slot has already started or passed.", "danger")
    elif slot.status != "Available" or slot.available_seats <= 0:
        flash("This slot is full.", "danger")
    else:
        booking = Booking(student_id=current_user.id, slot_id=slot.id, status="Booked")
        slot.available_seats -= 1
        if slot.available_seats == 0:
            slot.status = "Full"
        db.session.add(booking)
        db.session.commit()
        flash("Slot booked successfully.", "success")
    return back


@app.route("/student/bookings")
@login_required
def student_bookings():
    if not student_only():
        return redirect(url_for("home"))

    bookings = (
        Booking.query.filter_by(student_id=current_user.id)
        .order_by(Booking.booking_date.desc())
        .all()
    )
    return render_template("student/bookings.html", bookings=bookings, today=datetime.now().date())


@app.route("/student/bookings/<int:booking_id>/cancel", methods=["POST"])
@login_required
def student_cancel(booking_id):
    if not student_only():
        return redirect(url_for("home"))

    booking = db.session.get(Booking, booking_id)
    if booking is None or booking.student_id != current_user.id:
        flash("Booking not found.", "danger")
        return redirect(url_for("student_bookings"))

    exam = booking.slot.exam
    today = datetime.now().date()
    if booking.status != "Booked":
        flash("This booking is not active.", "warning")
    elif exam.booking_end and today > exam.booking_end:
        flash("The booking deadline has passed, so you cannot cancel.", "danger")
    elif exam.status in ("Closed", "Completed"):
        flash("Booking is closed, so you cannot cancel.", "danger")
    else:
        booking.status = "Cancelled"
        booking.slot.available_seats += 1
        if booking.slot.status == "Full":
            booking.slot.status = "Available"
        db.session.commit()
        flash("Booking cancelled.", "success")
    return redirect(url_for("student_bookings"))

@app.route("/student/profile", methods=["GET", "POST"])
@login_required
def student_profile():
    if not student_only():
        return redirect(url_for("home"))

    if request.method == "POST":
        name = request.form["name"].strip()
        if not name:
            flash("Name cannot be empty.", "danger")
            return redirect(url_for("student_profile"))
        current_user.name = name
        current_user.phone = request.form["phone"]
        current_user.department = request.form["department"]
        db.session.commit()
        flash("Profile updated.", "success")
        return redirect(url_for("student_profile"))

    return render_template("student/profile.html")

@app.route("/examiner/exams/<int:exam_id>/students")
@login_required
def examiner_students(exam_id):
    if not examiner_only():
        return redirect(url_for("home"))

    exam = db.session.get(Examination, exam_id)
    if exam is None or exam.examiner_id != current_user.id:
        flash("This examination is not assigned to you.", "danger")
        return redirect(url_for("examiner_dashboard"))

    bookings = (
        Booking.query.join(Slot)
        .filter(
            Slot.exam_id == exam.id,
            Slot.examiner_id == current_user.id,
            Booking.status.in_(["Booked", "Completed"]),
        )
        .all()
    )
    return render_template("examiner/students.html", exam=exam, bookings=bookings)


@app.route("/examiner/bookings/<int:booking_id>/evaluate", methods=["GET", "POST"])
@login_required
def examiner_evaluate(booking_id):
    if not examiner_only():
        return redirect(url_for("home"))

    booking = db.session.get(Booking, booking_id)
    if booking is None or booking.slot.examiner_id != current_user.id:
        flash("You can evaluate only students booked in your own slots.", "danger")
        return redirect(url_for("examiner_dashboard"))

    exam = booking.slot.exam
    students_page = redirect(url_for("examiner_students", exam_id=exam.id))

    if booking.status == "Cancelled":
        flash("This booking was cancelled, so it cannot be evaluated.", "warning")
        return students_page
    if not exam.rubrics:
        flash("This exam has no rubric criteria yet. Ask the admin to add them.", "warning")
        return students_page

    if request.method == "POST":
        marks = {}
        for r in exam.rubrics:
            text = request.form.get(f"rubric_{r.id}", "").strip()
            try:
                value = float(text)
            except ValueError:
                flash(f"Enter a number for {r.criterion}.", "danger")
                return redirect(url_for("examiner_evaluate", booking_id=booking.id))
            if value < 0 or value > r.max_marks:
                flash(f"Marks for {r.criterion} must be between 0 and {r.max_marks}.", "danger")
                return redirect(url_for("examiner_evaluate", booking_id=booking.id))
            marks[r.id] = value

        evaluation = booking.evaluation
        if evaluation is None:
            evaluation = Evaluation(booking_id=booking.id)
            db.session.add(evaluation)
            db.session.flush()

        for r in exam.rubrics:
            score = RubricScore.query.filter_by(evaluation_id=evaluation.id, rubric_id=r.id).first()
            if score is None:
                score = RubricScore(evaluation_id=evaluation.id, rubric_id=r.id, marks=marks[r.id])
                db.session.add(score)
            else:
                score.marks = marks[r.id]

        evaluation.total_marks = sum(marks.values())
        evaluation.remarks = request.form["remarks"]
        evaluation.published = "published" in request.form
        evaluation.evaluated_on = datetime.now()
        booking.status = "Completed"
        db.session.commit()
        flash("Evaluation saved.", "success")
        return students_page

    scores = {}
    if booking.evaluation:
        scores = {s.rubric_id: s.marks for s in booking.evaluation.scores}
    return render_template("examiner/evaluate.html", booking=booking, exam=exam, scores=scores)

@app.errorhandler(404)
def page_not_found(error):
    return render_template("404.html"), 404


# ===== CREATE DATABASE =====
with app.app_context():
    db.create_all()
    if User.query.filter_by(role="admin").first() is None:
        admin = User(
            name="Admin",
            email="admin@emp.com",
            password=generate_password_hash("admin123"),
            role="admin",
            status="active",
        )
        db.session.add(admin)
        db.session.commit()

if __name__ == "__main__":
    app.run(debug=True)
