import os
from functools import wraps
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from models import db, Admin, Patient, Doctor, Appointment, Bill, Staff, PatientAccount
from sqlalchemy import inspect, text

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-secret-key-for-production")


database_url = os.environ.get("DATABASE_URL")

if database_url:
    if database_url.startswith("postgres://"):
        database_url = database_url.replace(
            "postgres://", "postgresql+psycopg2://", 1
        )
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace(
            "postgresql://", "postgresql+psycopg2://", 1
        )

    app.config["SQLALCHEMY_DATABASE_URI"] = database_url
else:
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///hospital.db"


app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["UPLOAD_FOLDER"] = os.path.join(
    app.root_path, "static", "uploads"
)

app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
db.init_app(app)

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "admin_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def staff_login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "staff_id" not in session:
            return redirect(url_for("staff_login"))
        return view(*args, **kwargs)
    return wrapped


def patient_login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "patient_account_id" not in session:
            return redirect(url_for("patient_login"))
        return view(*args, **kwargs)
    return wrapped

@app.context_processor
def inject_year():
    admin_id = session.get("admin_id")

    current_admin = None
    if admin_id:
        current_admin = db.session.get(Admin, admin_id)

    return {
        "current_year": datetime.now().year,
        "current_admin": current_admin
    }


def seed_database():
    db.create_all()
        # Add profile_photo column to existing Admin table
    admin_columns = {
        column["name"]
        for column in inspect(db.engine).get_columns("admin")
    }

    if "profile_photo" not in admin_columns:
        with db.engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE admin ADD COLUMN profile_photo VARCHAR(255)")
            )

    admin_username = os.environ.get("ADMIN_USERNAME")
    admin_password = os.environ.get("ADMIN_PASSWORD")

    if admin_username and admin_password:
        admin = Admin.query.first()

        if admin:
            admin.username = admin_username
            admin.password_hash = generate_password_hash(admin_password)
        else:
            admin = Admin(
                username=admin_username,
                password_hash=generate_password_hash(admin_password)
            )
            db.session.add(admin)

        db.session.commit()

with app.app_context():
    seed_database()
    
@app.route("/")
def index():
    return redirect(url_for("dashboard") if "admin_id" in session else url_for("login"))

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        admin = Admin.query.filter_by(username=username).first()
        if admin and check_password_hash(admin.password_hash, password):
            session["admin_id"] = admin.id
            session["admin_username"] = admin.username
            flash("Welcome back! You are now logged in.", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "danger")
    return render_template("login.html")
 
@app.route("/staff/register", methods=["GET", "POST"])
def staff_register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        role = request.form.get("role", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        allowed_roles = [
            "Doctor", "Receptionist", "Nurse",
            "Accountant", "Other Staff"
        ]

        if not all([name, username, email, phone, role, password]):
            flash("Please fill in all required fields.", "danger")
        elif role not in allowed_roles:
            flash("Invalid staff role selected.", "danger")
        elif len(password) < 8:
            flash("Password must be at least 8 characters.", "danger")
        elif password != confirm_password:
            flash("Passwords do not match.", "danger")
        elif Staff.query.filter_by(username=username).first():
            flash("Username already exists.", "danger")
        elif Staff.query.filter_by(email=email).first():
            flash("Email already registered.", "danger")
        else:
            staff = Staff(
                name=name,
                username=username,
                email=email,
                phone=phone,
                role=role,
                password_hash=generate_password_hash(password),
                is_approved=False
            )
            db.session.add(staff)
            db.session.commit()
            flash("Registration submitted! Wait for Admin approval.", "success")
            return redirect(url_for("staff_register"))

    return render_template("staff_register.html")


@app.route("/staff/login", methods=["GET", "POST"])
def staff_login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        staff = Staff.query.filter_by(username=username).first()

        if not staff or not check_password_hash(staff.password_hash, password):
            flash("Invalid username or password.", "danger")

        elif staff.approval_status == "Rejected":
            flash("Your registration was rejected. Please contact the Admin.", "danger")

        elif staff.approval_status != "Approved" or not staff.is_approved:
            flash("Your account is waiting for Admin approval.", "warning")

        else:
            session.clear()
            session["staff_id"] = staff.id
            session["staff_username"] = staff.username
            session["staff_role"] = staff.role

            flash("Welcome to RBS MEDICARE!", "success")
            return redirect(url_for("staff_dashboard"))

    return render_template("staff_login.html")


@app.route("/staff/dashboard")
@staff_login_required
def staff_dashboard():
    return render_template("staff_dashboard.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


@app.route("/staff/logout")
def staff_logout():
    session.pop("staff_id", None)
    session.pop("staff_username", None)
    session.pop("staff_role", None)

    flash("You have been logged out.", "info")
    return redirect(url_for("staff_login"))


@app.route("/patient/register", methods=["GET", "POST"])
def patient_register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        age_text = request.form.get("age", "").strip()
        gender = request.form.get("gender", "").strip()
        phone = request.form.get("phone", "").strip()
        email = request.form.get("email", "").strip().lower()
        address = request.form.get("address", "").strip()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not all([name, age_text, gender, phone, email, username, password]):
            flash("Please fill in all required fields.", "danger")

        else:
            try:
                age = int(age_text)
            except ValueError:
                age = 0

            if age < 1 or age > 120:
                flash("Please enter a valid age.", "danger")

            elif len(password) < 8:
                flash("Password must be at least 8 characters.", "danger")

            elif password != confirm_password:
                flash("Passwords do not match.", "danger")

            elif PatientAccount.query.filter_by(username=username).first():
                flash("Username already exists.", "danger")

            elif PatientAccount.query.filter_by(email=email).first():
                flash("Email already registered.", "danger")

            else:
                patient = Patient(
                    name=name,
                    age=age,
                    gender=gender,
                    phone=phone,
                    email=email,
                    address=address
                )

                db.session.add(patient)
                db.session.flush()

                account = PatientAccount(
                    patient_id=patient.id,
                    username=username,
                    email=email,
                    password_hash=generate_password_hash(password)
                )

                db.session.add(account)
                db.session.commit()

                flash("Registration successful! Please login.", "success")
                return redirect(url_for("patient_login"))

    return render_template("patient_register.html")


@app.route("/patient/login", methods=["GET", "POST"])
def patient_login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        account = PatientAccount.query.filter_by(username=username).first()

        if not account or not check_password_hash(account.password_hash, password):
            flash("Invalid username or password.", "danger")

        else:
            session.clear()
            session["patient_account_id"] = account.id
            session["patient_id"] = account.patient_id
            session["patient_username"] = account.username

            flash("Welcome to RBS MEDICARE!", "success")
            return redirect(url_for("patient_dashboard"))

    return render_template("patient_login.html")


@app.route("/patient/dashboard")
@patient_login_required
def patient_dashboard():
    patient = Patient.query.get_or_404(session["patient_id"])

    return render_template(
        "patient_dashboard.html",
        patient=patient,
        appointments=patient.appointments
    )


@app.route("/patient/book-appointment", methods=["GET", "POST"])
@patient_login_required


def patient_book_appointment():
    doctors = Doctor.query.order_by(Doctor.name).all()

    if request.method == "POST":
        doctor_id = request.form.get("doctor_id", type=int)
        appointment_date = request.form.get("appointment_date", "")
        appointment_time = request.form.get("appointment_time", "")
        reason = request.form.get("reason", "").strip()

        doctor = db.session.get(Doctor, doctor_id)

        if not doctor:
            flash("Please select a valid doctor.", "danger")

        else:
            try:
                selected_datetime = datetime.strptime(
                    f"{appointment_date} {appointment_time}",
                    "%Y-%m-%d %H:%M"
                )

                if selected_datetime <= datetime.now():
                    flash("Please select a future date and time.", "danger")

                else:
                    # Check doctor's available days
                    if doctor.available_days:
                        available_days = [
                            day.strip().lower()
                            for day in doctor.available_days.split(",")
                        ]

                        selected_day = selected_datetime.strftime("%A").lower()

                        if selected_day not in available_days:
                            flash(
                                "Doctor is not available on this day.",
                                "danger"
                            )
                            return render_template(
                                "patient_book_appointment.html",
                                doctors=doctors,
                                today=datetime.now().strftime("%Y-%m-%d")
                            )

                    # Check duplicate appointment slot
                    existing_appointment = Appointment.query.filter(
                        Appointment.doctor_id == doctor.id,
                        Appointment.appointment_date == appointment_date,
                        Appointment.appointment_time == appointment_time,
                        Appointment.status.in_(["Pending", "Scheduled"])
                    ).first()

                    if existing_appointment:
                        flash(
                            "This doctor already has an appointment "
                            "at the selected time. Please choose another slot.",
                            "danger"
                        )

                    else:
                        appointment = Appointment(
                            patient_id=session["patient_id"],
                            doctor_id=doctor.id,
                            appointment_date=appointment_date,
                            appointment_time=appointment_time,
                            reason=reason,
                            status="Pending"
                        )

                        db.session.add(appointment)
                        db.session.commit()

                        flash(
                            "Appointment request submitted! "
                            "Please wait for Admin approval.",
                            "success"
                        )
                        return redirect(url_for("patient_dashboard"))

            except ValueError:
                flash(
                    "Please enter a valid appointment date and time.",
                    "danger"
                )

    return render_template(
        "patient_book_appointment.html",
        doctors=doctors,
        today=datetime.now().strftime("%Y-%m-%d")
    )


@app.route("/patient/logout")
def patient_logout():
    session.pop("patient_account_id", None)
    session.pop("patient_id", None)
    session.pop("patient_username", None)

    flash("You have been logged out.", "info")
    return redirect(url_for("patient_login"))

@app.route("/admin/upload-profile-photo", methods=["POST"])
@login_required
def upload_admin_profile_photo():
    if "profile_photo" not in request.files:
        flash("Please select a photo.", "danger")
        return redirect(url_for("dashboard"))

    file = request.files["profile_photo"]

    if file.filename == "":
        flash("No photo selected.", "danger")
        return redirect(url_for("dashboard"))

    filename = secure_filename(file.filename)
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    if extension not in ALLOWED_IMAGE_EXTENSIONS:
        flash("Only PNG, JPG, JPEG and WEBP images are allowed.", "danger")
        return redirect(url_for("dashboard"))

    filename = "admin_profile." + extension
    filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)

    admin = Admin.query.get_or_404(session["admin_id"])

    for ext in ALLOWED_IMAGE_EXTENSIONS:
        old_file = os.path.join(
            app.config["UPLOAD_FOLDER"], "admin_profile." + ext
        )
        if os.path.exists(old_file):
            os.remove(old_file)

    file.save(filepath)

    admin.profile_photo = filename
    db.session.commit()

    flash("Profile photo updated successfully!", "success")
    return redirect(url_for("dashboard"))

@app.route("/dashboard")
@login_required
def dashboard():
    stats = {
        "patients": Patient.query.count(),
        "doctors": Doctor.query.count(),
        "appointments": Appointment.query.count(),
        "pending_bills": Bill.query.filter_by(payment_status="Pending").count(),
        "revenue": db.session.query(db.func.sum(Bill.amount)).filter_by(payment_status="Paid").scalar() or 0
    }

    recent_appointments = Appointment.query.order_by(
        Appointment.id.desc()
    ).limit(5).all()

    pending_staff = Staff.query.filter_by(
        approval_status="Pending"
    ).order_by(Staff.id.desc()).all()

    return render_template(
        "dashboard.html",
        stats=stats,
        recent_appointments=recent_appointments,
        pending_staff=pending_staff
    )


@app.route("/staff/approve/<int:staff_id>", methods=["POST"])
@login_required
def approve_staff(staff_id):
    staff = Staff.query.get_or_404(staff_id)

    staff.is_approved = True
    staff.approval_status = "Approved"

    db.session.commit()
    flash(f"{staff.name} has been approved successfully.", "success")

    return redirect(url_for("dashboard"))


@app.route("/staff/reject/<int:staff_id>", methods=["POST"])
@login_required
def reject_staff(staff_id):
    staff = Staff.query.get_or_404(staff_id)

    staff.is_approved = False
    staff.approval_status = "Rejected"

    db.session.commit()
    flash(f"{staff.name}'s registration has been rejected.", "success")

    return redirect(url_for("dashboard"))

@app.route("/patients", methods=["GET", "POST"])
@login_required
def patients():
    if request.method == "POST":
        try:
            patient = Patient(
                name=request.form["name"].strip(),
                age=int(request.form["age"]),
                gender=request.form["gender"],
                phone=request.form["phone"].strip(),
                email=request.form.get("email", "").strip(),
                address=request.form.get("address", "").strip()
            )
            if patient.age < 0 or patient.age > 120:
                raise ValueError("Enter a valid age between 0 and 120.")
            db.session.add(patient)
            db.session.commit()
            flash("Patient added successfully.", "success")
        except (ValueError, KeyError):
            db.session.rollback()
            flash("Please enter valid patient details.", "danger")
        return redirect(url_for("patients"))
    q = request.args.get("q", "").strip()
    query = Patient.query
    if q:
        query = query.filter(db.or_(Patient.name.ilike(f"%{q}%"), Patient.phone.ilike(f"%{q}%")))
    return render_template("patients.html", patients=query.order_by(Patient.id.desc()).all(), search=q)

@app.route("/patients/<int:patient_id>/delete", methods=["POST"])
@login_required
def delete_patient(patient_id):
    patient = Patient.query.get_or_404(patient_id)
    if patient.appointments or patient.bills:
        flash("This patient has appointments or bills. Remove those records first.", "warning")
    else:
        db.session.delete(patient)
        db.session.commit()
        flash("Patient deleted.", "success")
    return redirect(url_for("patients"))

@app.route("/doctors", methods=["GET", "POST"])
@login_required
def doctors():
    if request.method == "POST":
        doctor = Doctor(
            name=request.form["name"].strip(),
            specialization=request.form["specialization"].strip(),
            phone=request.form["phone"].strip(),
            email=request.form.get("email", "").strip(),
            available_days=request.form.get("available_days", "").strip()
        )
        db.session.add(doctor)
        db.session.commit()
        flash("Doctor added successfully.", "success")
        return redirect(url_for("doctors"))
    q = request.args.get("q", "").strip()
    query = Doctor.query
    if q:
        query = query.filter(db.or_(Doctor.name.ilike(f"%{q}%"), Doctor.specialization.ilike(f"%{q}%")))
    return render_template("doctors.html", doctors=query.order_by(Doctor.id.desc()).all(), search=q)

@app.route("/doctors/<int:doctor_id>/delete", methods=["POST"])
@login_required
def delete_doctor(doctor_id):
    doctor = Doctor.query.get_or_404(doctor_id)
    if doctor.appointments:
        flash("This doctor has appointments. Remove those appointments first.", "warning")
    else:
        db.session.delete(doctor)
        db.session.commit()
        flash("Doctor deleted.", "success")
    return redirect(url_for("doctors"))

@app.route("/appointments", methods=["GET", "POST"])
@login_required
def appointments():
    if request.method == "POST":
        patient = Patient.query.get(request.form.get("patient_id", type=int))
        doctor = Doctor.query.get(request.form.get("doctor_id", type=int))
        if not patient or not doctor:
            flash("Select a valid patient and doctor.", "danger")
        else:
            appointment = Appointment(
                patient_id=patient.id, doctor_id=doctor.id,
                appointment_date=request.form["appointment_date"],
                appointment_time=request.form["appointment_time"],
                reason=request.form.get("reason", "").strip()
            )
            db.session.add(appointment)
            db.session.commit()
            flash("Appointment scheduled successfully.", "success")
        return redirect(url_for("appointments"))
    all_appointments = Appointment.query.order_by(Appointment.id.desc()).all()
    return render_template("appointments.html", appointments=all_appointments,
                           patients=Patient.query.order_by(Patient.name).all(),
                           doctors=Doctor.query.order_by(Doctor.name).all())


@app.route("/appointments/<int:appointment_id>/status", methods=["POST"])
@login_required
def appointment_status(appointment_id):
    appointment = Appointment.query.get_or_404(appointment_id)
    status = request.form.get("status")

    if status in ["Pending", "Scheduled", "Completed", "Cancelled"]:
        appointment.status = status
        db.session.commit()
        flash("Appointment status updated successfully.", "success")
    else:
        flash("Invalid appointment status.", "danger")

    return redirect(url_for("appointments"))


@app.route("/billing", methods=["GET", "POST"])
@login_required
def billing():
    if request.method == "POST":
        patient = Patient.query.get(request.form.get("patient_id", type=int))
        try:
            amount = float(request.form["amount"])
            if amount <= 0:
                raise ValueError()
            if not patient:
                raise ValueError()
            bill = Bill(patient_id=patient.id, description=request.form["description"].strip(),
                        amount=amount, payment_status=request.form.get("payment_status", "Pending"))
            db.session.add(bill)
            db.session.commit()
            flash("Bill created successfully.", "success")
        except (ValueError, KeyError):
            db.session.rollback()
            flash("Enter valid billing details.", "danger")
        return redirect(url_for("billing"))
    return render_template("billing.html", bills=Bill.query.order_by(Bill.id.desc()).all(),
                           patients=Patient.query.order_by(Patient.name).all())

@app.route("/billing/<int:bill_id>/status", methods=["POST"])
@login_required
def bill_status(bill_id):
    bill = Bill.query.get_or_404(bill_id)
    status = request.form.get("payment_status")
    if status in ["Paid", "Pending"]:
        bill.payment_status = status
        db.session.commit()
        flash("Payment status updated.", "success")
    return redirect(url_for("billing"))

@app.route("/reports")
@login_required
def reports():
    total_billed = db.session.query(db.func.sum(Bill.amount)).scalar() or 0
    paid = db.session.query(db.func.sum(Bill.amount)).filter_by(payment_status="Paid").scalar() or 0
    pending = db.session.query(db.func.sum(Bill.amount)).filter_by(payment_status="Pending").scalar() or 0
    return render_template("reports.html", total_billed=total_billed, paid=paid, pending=pending,
                           patient_count=Patient.query.count(), doctor_count=Doctor.query.count(),
                           appointment_count=Appointment.query.count())

if __name__ == "__main__":
    app.run(debug=True)
