# Talinkra – Job Portal

**Where Talent Meets Opportunity.**

Talinkra is a Django-based job portal designed to connect job seekers with employers through a simple, secure, and user-friendly platform.

The platform allows candidates to discover job opportunities, manage their professional profiles, and track applications. Employers can manage company profiles, publish job openings, and review candidate applications. Administrators can manage users, companies, job approvals, and platform activities.

## Features

### For Job Seekers
- User registration and secure login
- Candidate profile management
- Resume upload (PDF)
- Browse and search jobs
- Filter jobs based on relevant criteria
- Apply for jobs
- Save jobs
- Track application status
- Receive notifications
- Communicate with employers

### For Employers
- Employer registration and login
- Company profile management
- Company logo upload
- Create, edit, and manage job postings
- View candidate applications
- Review candidate profiles and resumes
- Shortlist, accept, or reject applications
- Manage notifications and conversations

### Admin Dashboard
- User management
- Company management and verification
- Job approval and moderation
- Reported job management
- Platform analytics
- Administrative notifications

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Backend programming |
| Django | Web framework |
| HTML5 | Page structure |
| CSS3 | Styling and responsive design |
| Bootstrap 5 | UI components |
| JavaScript | Interactive functionality |
| Chart.js | Analytics charts |
| SQLite | Development database |
| Git & GitHub | Version control |

## Project Structure

```text
Talinkra/
├── accounts/
├── companies/
├── communications/
├── core/
├── dashboard_admin/
├── jobs/
├── config/
├── docs/
├── static/
│   ├── css/
│   ├── images/
│   └── js/
├── templates/
├── manage.py
├── requirements.txt
└── README.md
```

## Installation and Setup

### 1. Clone the repository

```bash
git clone https://github.com/Tiffaniya/Talinkra.git
cd Talinkra
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

### 3. Activate the virtual environment

**Windows PowerShell:**

```powershell
.venv\Scripts\Activate.ps1
```

### 4. Install dependencies

```bash
pip install -r requirements.txt
```

### 5. Configure environment variables

Create a `.env` file if required by your Django settings. Configure your secret key, database settings, and other environment-specific values. Never commit secrets to GitHub.

### 6. Apply migrations

```bash
python manage.py migrate
```

### 7. Create an administrator account

```bash
python manage.py createsuperuser
```

### 8. Run the development server

```bash
python manage.py runserver
```

Open your browser:

```text
http://127.0.0.1:8000/
```

## Run Tests

Execute the Django test suite:

```bash
python manage.py test
```

## Future Improvements

- Real-time chat using Django Channels and WebSockets
- Advanced job recommendation system
- Email notifications
- PostgreSQL production database integration
- Deployment and performance improvements

## Project Status

**Development – Active**

## Repository

[GitHub – Talinkra](https://github.com/Tiffaniya/Talinkra)

---

**Talinkra – Where Talent Meets Opportunity.**
