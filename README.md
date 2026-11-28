# MediCare – Hospital Management System

Academic mini project for B.Tech CSE (3rd Semester).

## Technology
- Frontend: HTML, CSS, JavaScript
- Backend: Python Flask
- Database: SQLite
- ORM: Flask-SQLAlchemy

## Setup (Windows)
1. Install Python 3.10 or newer and VS Code.
2. Extract this ZIP file.
3. Open the extracted `Hospital_Management_System` folder in VS Code.
4. Open Terminal in VS Code.
5. Create and activate a virtual environment:

   ```bash
   python -m venv venv
   venv\\Scripts\\activate
   ```

6. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

7. Start the application:

   ```bash
   python app.py
   ```

8. Open this address in Chrome:

   `http://127.0.0.1:5000`

## Demo login
- Username: `admin`
- Password: `admin123`

The SQLite database file is created automatically on first run.

## Suggested demonstration sequence
1. Login as administrator.
2. Add two doctors.
3. Register two patients.
4. Schedule an appointment.
5. Create a bill and mark it paid.
6. Open Dashboard and Reports to show updated counts.

## Important notes
- This is a learning/demo application. Do not use real patient data.
- Change the demo password and SECRET_KEY before any deployment.
- The app uses SQLite, so no separate database server is required.
