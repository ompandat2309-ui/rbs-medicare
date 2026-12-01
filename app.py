import json
import base64
import urllib.request
import urllib.error
import os
import requests
import smtplib
import hmac
from email.message import EmailMessage
from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from functools import wraps
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from models import db, Admin, Patient, Doctor, Appointment, Bill, Staff, PatientAccount, Notification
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
if database_url:
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
        "pool_timeout": 30,
        "pool_size": 5,
        "max_overflow": 2
    }
app.config["UPLOAD_FOLDER"] = os.path.join(
    app.root_path, "static", "uploads"
)

app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
# Email Configuration
app.config["MAIL_SERVER"] = "smtp.gmail.com"
app.config["MAIL_PORT"] = 587
app.config["MAIL_USE_TLS"] = True
app.config["MAIL_USERNAME"] = os.environ.get("MAIL_USERNAME")
app.config["MAIL_PASSWORD"] = os.environ.get("MAIL_PASSWORD")

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
db.init_app(app)


def send_email(to_email, subject, body):
    api_key = os.environ.get("BREVO_API_KEY")
    sender_email = os.environ.get("BREVO_SENDER_EMAIL")

    if not api_key or not sender_email:
        print("Brevo configuration is missing.")
        return False

    try:
        url = "https://api.brevo.com/v3/smtp/email"

        payload = {
            "sender": {
                "name": "RBS MEDICARE",
                "email": sender_email
            },
            "to": [
                {"email": to_email}
            ],
            "subject": subject,
            "textContent": body
        }

        data = json.dumps(payload).encode("utf-8")

        request = urllib.request.Request(
            url,
            data=data,
            headers={
                "api-key": api_key,
                "Content-Type": "application/json",
                "Accept": "application/json"
            },
            method="POST"
        )

        with urllib.request.urlopen(request, timeout=15) as response:
            print("Brevo email response:", response.status)
            return 200 <= response.status < 300

    except urllib.error.HTTPError as error:
        print("Brevo API error:", error.code, error.read().decode())
        return False

    except Exception as error:
        print("Email sending failed:", error)
        return False

def send_bill_email(to_email, bill, pdf_data):
    api_key = os.getenv("BREVO_API_KEY")
    sender_email = os.getenv("BREVO_SENDER_EMAIL")

    if not api_key or not sender_email:
        app.logger.error("Brevo email configuration missing.")
        return False

    payload = {
        "sender": {
            "name": "RBS MEDICARE",
            "email": sender_email
        },
        "to": [{"email": to_email}],
        "subject": f"RBS MEDICARE - Bill #{bill.id} Generated",
        "textContent": (
            f"Dear {bill.patient.name},\n\n"
            "Your hospital bill has been generated.\n\n"
            f"Bill ID: {bill.id}\n"
            f"Description: {bill.description}\n"
            f"Amount: INR {bill.amount:,.2f}\n"
            f"Bill Date: {bill.bill_date.strftime('%d-%m-%Y')}\n"
            f"Payment Status: {bill.payment_status}\n\n"
            "Please find your bill receipt attached as a PDF.\n\n"
            "Thank you,\nRBS MEDICARE"
        ),
        "attachment": [{
            "name": f"RBS_MEDICARE_Bill_{bill.id}.pdf",
            "content": base64.b64encode(pdf_data).decode("ascii")
        }]
    }

    req = urllib.request.Request(
        "https://api.brevo.com/v3/smtp/email",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "accept": "application/json",
            "api-key": api_key,
            "content-type": "application/json"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return 200 <= response.status < 300

    except urllib.error.HTTPError as error:
        app.logger.error(
            "Bill email failed: %s",
            error.read().decode("utf-8", errors="replace")
        )
        return False

    except Exception:
        app.logger.exception("Bill email sending error.")
        return False

    
def generate_bill_pdf(bill):
    buffer = BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=50,
        leftMargin=50,
        topMargin=50,
        bottomMargin=50
    )

    styles = getSampleStyleSheet()

    elements = []

    title_style = ParagraphStyle(
        "HospitalTitle",
        parent=styles["Title"],
        alignment=TA_CENTER,
        textColor=colors.HexColor("#123B65"),
        fontSize=24,
        spaceAfter=8
    )

    elements.append(
        Paragraph("RBS MEDICARE", title_style)
    )

    elements.append(
        Paragraph(
            "HOSPITAL MANAGEMENT SYSTEM",
            ParagraphStyle(
                "Subtitle",
                parent=styles["Normal"],
                alignment=TA_CENTER,
                fontSize=10
            )
        )
    )

    elements.append(Spacer(1, 30))

    elements.append(
        Paragraph("PATIENT BILL RECEIPT", styles["Heading1"])
    )

    elements.append(Spacer(1, 15))

    patient = bill.patient

    bill_data = [
        ["Bill ID", str(bill.id)],
        ["Patient Name", patient.name],
        ["Phone", patient.phone or "N/A"],
        ["Email", patient.email or "N/A"],
        ["Bill Date", bill.bill_date.strftime("%d-%m-%Y")],
        ["Description", bill.description],
        ["Bill Amount", f"INR {bill.amount:,.2f}"],
        ["Payment Status", bill.payment_status]
    ]

    table = Table(
        bill_data,
        colWidths=[150, 330]
    )

    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1),
         colors.HexColor("#E8F0F8")),
        ("TEXTCOLOR", (0, 0), (0, -1),
         colors.HexColor("#123B65")),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("PADDING", (0, 0), (-1, -1), 12),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE")
    ]))

    elements.append(table)
    elements.append(Spacer(1, 35))

    elements.append(
        Paragraph(
            "Thank you for choosing RBS MEDICARE.",
            ParagraphStyle(
                "Footer",
                parent=styles["Normal"],
                alignment=TA_CENTER,
                fontSize=11,
                textColor=colors.HexColor("#123B65")
            )
        )
    )

    doc.build(elements)

    pdf_data = buffer.getvalue()
    buffer.close()

    return pdf_data

def send_sms(to_phone, message):
    api_key = os.environ.get("TEXTBEE_API_KEY")
    device_id = os.environ.get("TEXTBEE_DEVICE_ID")

    if not api_key or not device_id:
        app.logger.error("TextBee configuration is missing.")
        return False

    if not to_phone:
        app.logger.error("Patient phone number is missing.")
        return False

    phone = str(to_phone).strip().replace(" ", "").replace("-", "")

    # Convert Indian 10-digit numbers to international format
    if len(phone) == 10 and phone.isdigit():
        phone = "+91" + phone
    elif phone.startswith("91") and len(phone) == 12:
        phone = "+" + phone

    try:
        response = requests.post(
            "https://api.textbee.dev/api/v1/gateway/send-sms",
            headers={
                "x-api-key": api_key,
                "Content-Type": "application/json"
            },
            json={
                "recipients": [phone],
                "message": message,
                "deviceId": device_id
            },
            timeout=20
        )

        if response.status_code == 200:
            app.logger.info("TextBee accepted SMS for %s", phone)
            return True

        app.logger.error(
            "TextBee SMS failed: %s - %s",
            response.status_code,
            response.text[:500]
        )
        return False

    except requests.RequestException:
        app.logger.exception("TextBee SMS request failed.")
        return False



def send_appointment_reminders():
    """Send one reminder for scheduled appointments about 24 hours away (India time)."""
    india_tz = ZoneInfo("Asia/Kolkata")
    now = datetime.now(india_tz)
    window_start = now + timedelta(hours=23, minutes=30)
    window_end = now + timedelta(hours=24, minutes=30)
    sent_count = 0
    checked_count = 0

    appointments = Appointment.query.filter_by(status="Scheduled").all()

    for appointment in appointments:
        try:
            appointment_datetime = datetime.strptime(
                f"{appointment.appointment_date} {appointment.appointment_time}",
                "%Y-%m-%d %H:%M"
            ).replace(tzinfo=india_tz)
        except (TypeError, ValueError):
            continue

        if not (window_start <= appointment_datetime <= window_end):
            continue

        checked_count += 1
        existing_reminder = Notification.query.filter_by(
            appointment_id=appointment.id,
            notification_type="Appointment Reminder"
        ).first()
        if existing_reminder:
            continue

        notification = Notification(
            patient_id=appointment.patient_id,
            appointment_id=appointment.id,
            title="Appointment Reminder",
            message=(
                f"Reminder: Your appointment with Dr. {appointment.doctor.name} "
                f"is scheduled for {appointment.appointment_date} "
                f"at {appointment.appointment_time}."
            ),
            notification_type="Appointment Reminder",
            email_status="Not Sent"
        )
        db.session.add(notification)
        db.session.commit()

        patient_email = appointment.patient.email
        if patient_email:
            email_sent = send_email(
                patient_email,
                "RBS MEDICARE - Appointment Reminder",
                (
                    f"Dear {appointment.patient.name},\n\n"
                    "This is a reminder for your upcoming appointment.\n\n"
                    f"Doctor: Dr. {appointment.doctor.name}\n"
                    f"Date: {appointment.appointment_date}\n"
                    f"Time: {appointment.appointment_time}\n\n"
                    "Please arrive on time.\n\n"
                    "Thank you,\nRBS MEDICARE"
                )
            )
            notification.email_status = "Sent" if email_sent else "Failed"
            db.session.commit()
        # Send 24-hour appointment reminder SMS
        patient = appointment.patient

        if patient and patient.phone:
            sms_message = (
                f"Hello {patient.name}, reminder from RBS MEDICARE: "
                f"Your appointment with Dr. {appointment.doctor.name} "
                f"is tomorrow at {appointment.appointment_time} "
                f"on {appointment.appointment_date}. "
                f"Please arrive on time."
            )

            send_sms(patient.phone, sms_message)
        sent_count += 1

    return {"checked": checked_count, "notifications_created": sent_count}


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
    
@app.route("/internal/send-appointment-reminders", methods=["GET", "POST"])
def trigger_appointment_reminders():
    app.logger.warning("REMINDER ENDPOINT HIT")
    expected_token = os.environ.get("REMINDER_TOKEN", "")
    supplied_token = (
        request.headers.get("X-Reminder-Token", "")
        or request.args.get("token", "")
    )

    if not expected_token or not supplied_token or not hmac.compare_digest(
        expected_token, supplied_token
    ):
        return "Unauthorized", 401, {"Content-Type": "text/plain"}

    try:
        send_appointment_reminders()
        return "OK", 200, {"Content-Type": "text/plain"}
    except Exception as error:
        app.logger.exception("Appointment reminder job failed")
        return "ERROR", 500, {"Content-Type": "text/plain"}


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
        elif not phone.isdigit() or len(phone) != 10:
            flash("Phone number must contain exactly 10 digits.", "danger")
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

        elif not phone.isdigit() or len(phone) != 10:
            flash("Phone number must contain exactly 10 digits.", "danger")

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

    notifications = Notification.query.filter_by(
        patient_id=patient.id
    ).order_by(Notification.created_at.desc()).all()

    unread_notifications = Notification.query.filter_by(
        patient_id=patient.id,
        is_read=False
    ).count()

    return render_template(
        "patient_dashboard.html",
        patient=patient,
        appointments=patient.appointments,
        notifications=notifications,
        unread_notifications=unread_notifications
    )

@app.route("/patient/notifications/<int:notification_id>/read", methods=["POST"])
@patient_login_required
def mark_notification_read(notification_id):
    patient_id = session["patient_id"]

    notification = Notification.query.filter_by(
        id=notification_id,
        patient_id=patient_id
    ).first_or_404()

    notification.is_read = True
    db.session.commit()

    return redirect(url_for("patient_dashboard"))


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

                        # Send appointment booking SMS
                        patient = db.session.get(
                            Patient, appointment.patient_id
                        )

                        if patient and patient.phone:
                            sms_message = (
                                f"Hello {patient.name}, your appointment request at "
                                f"RBS MEDICARE has been received. "
                                f"Doctor: Dr. {doctor.name}. "
                                f"Date: {appointment_date}, Time: {appointment_time}. "
                                f"Status: Pending Admin Approval."
                            )

                            send_sms(patient.phone, sms_message)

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
            phone = request.form["phone"].strip()
            email = request.form.get("email", "").strip().lower()

            if not phone.isdigit() or len(phone) != 10:
                raise ValueError("Phone number must contain exactly 10 digits.")

            patient = Patient(
                name=request.form["name"].strip(),
                age=int(request.form["age"]),
                gender=request.form["gender"],
                phone=phone,
                email=email,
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
        query = query.filter(
            db.or_(
                Patient.name.ilike(f"%{q}%"),
                Patient.phone.ilike(f"%{q}%")
            )
        )

    return render_template(
        "patients.html",
        patients=query.order_by(Patient.id.desc()).all(),
        search=q
    )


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
        phone = request.form["phone"].strip()
        email = request.form.get("email", "").strip().lower()

        if not phone.isdigit() or len(phone) != 10:
            flash("Phone number must contain exactly 10 digits.", "danger")
            return redirect(url_for("doctors"))

        doctor = Doctor(
            name=request.form["name"].strip(),
            specialization=request.form["specialization"].strip(),
            phone=phone,
            email=email,
            available_days=request.form.get("available_days", "").strip()
        )

        db.session.add(doctor)
        db.session.commit()
        flash("Doctor added successfully.", "success")
        return redirect(url_for("doctors"))

    q = request.args.get("q", "").strip()
    query = Doctor.query

    if q:
        query = query.filter(
            db.or_(
                Doctor.name.ilike(f"%{q}%"),
                Doctor.specialization.ilike(f"%{q}%")
            )
        )

    return render_template(
        "doctors.html",
        doctors=query.order_by(Doctor.id.desc()).all(),
        search=q
    )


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
    reason = request.form.get("reason", "").strip()

    if status not in ["Pending", "Scheduled", "Completed", "Cancelled", "Rejected"]:
        flash("Invalid appointment status.", "danger")
        return redirect(url_for("appointments"))

    if status == "Rejected" and not reason:
        flash("Please provide a rejection reason.", "danger")
        return redirect(url_for("appointments"))

    if appointment.status == status:
        flash("Appointment already has this status.", "info")
        return redirect(url_for("appointments"))

    appointment.status = status
    notification = None
    email_subject = None
    email_body = None

    if status == "Scheduled":
        notification = Notification(
            patient_id=appointment.patient_id,
            appointment_id=appointment.id,
            title="Appointment Approved",
            message=(
                f"Your appointment with Dr. {appointment.doctor.name} "
                f"on {appointment.appointment_date} at "
                f"{appointment.appointment_time} has been approved."
            ),
            notification_type="Appointment Approved"
        )

        email_subject = "RBS MEDICARE - Appointment Approved"
        email_body = (
            f"Dear {appointment.patient.name},\n\n"
            "Your appointment has been approved successfully.\n\n"
            f"Doctor: Dr. {appointment.doctor.name}\n"
            f"Date: {appointment.appointment_date}\n"
            f"Time: {appointment.appointment_time}\n\n"
            "Thank you for choosing RBS MEDICARE."
        )

    elif status == "Rejected":
        notification = Notification(
            patient_id=appointment.patient_id,
            appointment_id=appointment.id,
            title="Appointment Rejected",
            message=f"Your appointment request was rejected. Reason: {reason}",
            notification_type="Appointment Rejected"
        )

        email_subject = "RBS MEDICARE - Appointment Rejected"
        email_body = (
            f"Dear {appointment.patient.name},\n\n"
            "Unfortunately, your appointment request has been rejected.\n\n"
            f"Doctor: Dr. {appointment.doctor.name}\n"
            f"Date: {appointment.appointment_date}\n"
            f"Time: {appointment.appointment_time}\n"
            f"Reason: {reason}\n\n"
            "For further assistance, please contact RBS MEDICARE."
        )

    if notification:
        db.session.add(notification)

    db.session.commit()

    if email_subject and appointment.patient.email:
        email_sent = send_email(
            appointment.patient.email,
            email_subject,
            email_body
        )

        if notification:
            notification.email_status = "Sent" if email_sent else "Failed"
            db.session.commit()

        if email_sent:
            flash("Appointment updated and patient email sent successfully.", "success")
        else:
            flash("Appointment updated. In-app notification saved, but email could not be sent.", "warning")
    else:
        flash("Appointment status updated successfully.", "success")

    # Send appointment status SMS
    if status == "Scheduled":
        sms_message = (
            f"Hello {appointment.patient.name}, "
            f"your appointment at RBS MEDICARE has been scheduled successfully. "
            f"Doctor: Dr. {appointment.doctor.name}. "
            f"Date: {appointment.appointment_date}. "
            f"Time: {appointment.appointment_time}. "
            "Thank you!"
        )

    elif status == "Rejected":
        sms_message = (
            f"Hello {appointment.patient.name}, "
            f"your appointment request at RBS MEDICARE has been rejected. "
            f"Reason: {reason}"
        )

    else:
        sms_message = None

    if sms_message and appointment.patient.phone:
        sms_sent = send_sms(
            appointment.patient.phone,
            sms_message
        )
        app.logger.info(
            "Appointment status SMS result: %s",
            "Sent" if sms_sent else "Failed"
        )

    return redirect(url_for("appointments"))




@app.route("/billing", methods=["GET", "POST"])
@login_required
def billing():
    if request.method == "POST":
        patient = Patient.query.get(
            request.form.get("patient_id", type=int)
        )

        try:
            amount = float(request.form["amount"])

            if amount <= 0:
                raise ValueError()

            if not patient:
                raise ValueError()

            bill = Bill(
                patient_id=patient.id,
                description=request.form["description"].strip(),
                amount=amount,
                payment_status=request.form.get("payment_status", "Pending")
            )

            db.session.add(bill)
            db.session.commit()

            flash("Bill created successfully.", "success")

            # Generate PDF and send email
            if patient.email:
                try:
                    pdf_data = generate_bill_pdf(bill)
                    email_sent = send_bill_email(
                        patient.email,
                        bill,
                        pdf_data
                    )

                    if email_sent:
                        flash("Bill PDF emailed successfully.", "success")
                    else:
                        flash("Bill created, but email could not be sent.", "warning")

                except Exception:
                    app.logger.exception("Bill PDF/email error.")
                    flash("Bill created, but PDF email failed.", "warning")
            else:
                flash("Patient email address is not available.", "warning")

            # Send bill SMS
            if patient.phone:
                sms_message = (
                    f"Hello {patient.name}, your bill has been generated "
                    f"at RBS MEDICARE. Bill ID: {bill.id}. "
                    f"Amount: INR {bill.amount:,.2f}. "
                    f"Payment status: {bill.payment_status}. "
                    "Please check your email for the PDF receipt."
                )

                try:
                    sms_sent = send_sms(patient.phone, sms_message)

                    if sms_sent:
                        flash("Bill SMS sent successfully.", "success")
                    else:
                        flash("Bill created, but SMS could not be sent.", "warning")

                except Exception:
                    app.logger.exception("Bill SMS sending error.")
                    flash("Bill created, but SMS failed.", "warning")
            else:
                flash("Patient phone number is not available.", "warning")

        except (ValueError, KeyError):
            db.session.rollback()
            flash("Enter valid billing details.", "danger")

        return redirect(url_for("billing"))

    return render_template(
        "billing.html",
        bills=Bill.query.order_by(Bill.id.desc()).all(),
        patients=Patient.query.order_by(Patient.name).all()
    )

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
