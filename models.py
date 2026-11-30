
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()


class Admin(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    profile_photo = db.Column(db.String(255), nullable=True)


class Patient(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    age = db.Column(db.Integer, nullable=False)
    gender = db.Column(db.String(20), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    email = db.Column(db.String(120))
    address = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Doctor(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    specialization = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    email = db.Column(db.String(120))
    available_days = db.Column(db.String(120))


class Appointment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(
        db.Integer, db.ForeignKey("patient.id"), nullable=False
    )
    doctor_id = db.Column(
        db.Integer, db.ForeignKey("doctor.id"), nullable=False
    )
    appointment_date = db.Column(db.String(20), nullable=False)
    appointment_time = db.Column(db.String(20), nullable=False)
    reason = db.Column(db.String(255))
    status = db.Column(db.String(30), default="Scheduled")

    patient = db.relationship("Patient", backref="appointments")
    doctor = db.relationship("Doctor", backref="appointments")


class Bill(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(
        db.Integer, db.ForeignKey("patient.id"), nullable=False
    )
    description = db.Column(db.String(255), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    payment_status = db.Column(db.String(30), default="Pending")
    bill_date = db.Column(db.DateTime, default=datetime.utcnow)

    patient = db.relationship("Patient", backref="bills")


class Staff(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    role = db.Column(db.String(30), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_approved = db.Column(db.Boolean, default=False, nullable=False)
    approval_status = db.Column(
        db.String(20), nullable=False, default="Pending"
    )
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class PatientAccount(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(
        db.Integer, db.ForeignKey("patient.id"),
        unique=True, nullable=False
    )
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    patient = db.relationship("Patient", backref="account", uselist=False)


class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    patient_id = db.Column(
        db.Integer, db.ForeignKey("patient.id"), nullable=False
    )

    appointment_id = db.Column(
        db.Integer, db.ForeignKey("appointment.id"), nullable=True
    )

    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)

    notification_type = db.Column(
        db.String(50), nullable=False
    )

    is_read = db.Column(db.Boolean, default=False, nullable=False)

    email_status = db.Column(
        db.String(30), default="Not Sent"
    )

    created_at = db.Column(
        db.DateTime, default=datetime.utcnow
    )

    patient = db.relationship("Patient", backref="notifications")
    appointment = db.relationship("Appointment", backref="notifications")
