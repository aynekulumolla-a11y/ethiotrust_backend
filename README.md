# 🇪🇹 EthioTrust Backend
### *The Gold Standard for Transparent Giving & NGO Accountability*

[![Python Version](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/)
[![Django Version](https://img.shields.io/badge/django-5.0-green.svg)](https://www.djangoproject.com/)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Build Status](https://img.shields.io/badge/build-passing-brightgreen.svg)]()
[![Security](https://img.shields.io/badge/security-MFA--Enforced-red.svg)]()

---

## 📖 Project Overview

**EthioTrust** is a sophisticated, high-integrity backend ecosystem designed to revolutionize how NGOs and donors interact within Ethiopia. It is not just a fundraising tool; it is a **digital trust infrastructure** engineered to ensure that every cent donated reaches its intended recipient through rigorous verification and automated oversight.

### ⚠️ The Problem
The Ethiopian philanthropic landscape currently faces three critical bottlenecks:

1.  **The Trust Deficit:** Donors lack a transparent, real-time mechanism to verify if their contributions are utilized effectively.
2.  **Identity & Eligibility Fraud:** The prevalence of ghost accounts and unverified organizations undermines the credibility of genuine causes.
3.  **Inefficient Manual Vetting:** Traditional processes for verifying medical documents and financial disbursements are slow, prone to human error, and difficult to scale.

### ✅ The Solution
EthioTrust dismantles these barriers by leveraging a modern technology stack and specialized business logic:

* **National ID Integration (Fayda):** Authenticates both donors and organizations using Ethiopia's National ID system, reducing identity fraud to near-zero.
* **AI-Powered OCR Vetting:** Utilizes Tesseract-based OCR to analyze medical evidence and official stamps in seconds, ensuring only legitimate campaigns go live.
* **Immutable Transparency Timeline:** Every financial movement—from the initial donation to the final disbursement—is recorded on a digital ledger visible to the public.
* **95/5 Automated Split:** Integrated with the Chapa payment gateway to automatically route 95% of funds to the cause and 5% to platform maintenance.
* **The "Midnight Policeman":** An automated Compliance Module that monitors NGO activities daily, triggering locks or alerts if Proof of Disbursement (PoD) deadlines are missed.

---

---

## ✨ 3. Core Features 

EthioTrust is built as a modular ecosystem, where each component ensures security, transparency, and efficiency.

### 🛡️ Identity & Access Management (IAM)
* **Fayda ID Verification:** Direct integration with Ethiopia's National ID system to authenticate users and NGO representatives.
* **Role-Based Access Control (RBAC):** Granular permissions for **Donors**, **NGO Admins**, **Reviewers**, and **Super Admins**.
* **Multi-Factor Authentication (MFA):** Mandatory TOTP-based 2FA for all administrative roles.

### 📋 Smart Campaign Lifecycle
* **Smart Vetting:** Automated OCR analysis (Tesseract) to verify medical documents, official stamps, and NGO licenses.
* **Lifecycle Management:** End-to-end tracking of a campaign from creation and approval to completion.
* **Compliance Control:** Enforcement of NGO eligibility rules before any campaign goes live.

### 💸 Financial Transparency & Payments
* **Chapa Gateway Integration:** Seamless local and international payment processing (Telebirr, CBEBirr, Cards).
* **95/5 Automated Split:** Instant financial routing where 95% goes to the NGO and 5% is diverted for platform maintenance.
* **Financial Ledgers:** Accurate, real-time tracking of every transaction within the system.

### 🔍 Audit & Transparency
* **Immutable Logs:** Permanent records of all critical actions and financial movements.
* **Public Timelines:** A transparent view for donors to see exactly where their money is going.
* **The "Midnight Policeman":** An automated background task that monitors compliance and flags or locks non-compliant accounts.

---

---

## 🛠️ 4. Technology Stack 

The EthioTrust ecosystem is built using a modern, scalable, and secure stack designed for high availability and high-integrity financial transactions.

| Layer | Technology |
| :--- | :--- |
| **Backend Framework** | **Django 5.0** + Django Rest Framework (DRF) |
| **Primary Database** | **PostgreSQL** (Relational Data & Financial Ledgers) |
| **Background Tasks** | **Celery** (Asynchronous processing & OCR tasks) |
| **Task Broker & Cache** | **Redis** (Message brokering & Analytics caching) |
| **Security & Auth** | **JWT** (SimpleJWT), **OTP** (2FA), **AES-256 Encryption** |
| **DevOps & Infrastructure** | **Docker**, **Docker Compose**, **Nginx**, **Gunicorn** |
| **CI / CD Pipeline** | **GitHub Actions** (Automated build & EC2 deployment) |

---
---

## 📐 5. Architecture Diagram 

The EthioTrust backend uses a decoupled, service-oriented architecture designed to handle high-traffic donation events, heavy background processes (like OCR), and complex financial logic with high integrity.

### 🧩 System Architecture Overview

This diagram represents the high-level data flow and component interaction within the system.

[A high-level software architecture diagram showing:
1. Nginx Reverse Proxy (Port 80) accepting requests from the frontend.
2. Nginx forwarding API requests to the Gunicorn Application Server (Django).
3. Django interacting with the PostgreSQL database.
4. Django sending asynchronous tasks to Redis (Broker).
5. Celery Workers picking up tasks from Redis and processing them (OCR, Emails).
6. Nginx directly serving Static & Media files.]

### 🔄 Data Flow Description

**1. Client Request Layer:**
* Users interact via a frontend app. All requests are received by **Nginx**, which acts as a Reverse Proxy on Port **80**.

**2. Application Layer (Django):**
* **Nginx** forwards dynamic API requests to **Gunicorn** (running the **Django** application).
* **Django** manages the core business logic: Authentication, Fayda ID verification, Campaign lifecycle, and Financial ledgers.

**3. Worker Layer (Celery):**
* For time-consuming tasks (like OCR document vetting, sending verification emails, or compliance checks), Django sends the task to the **Redis** broker.
* **Celery Workers** automatically pick up these tasks from **Redis** and process them asynchronously, keeping the main API responsive.

**4. Data & Caching Layer:**
* **PostgreSQL:** The definitive source of truth, storing relational data, user profiles, campaign details, and financial ledgers.
* **Redis:** In addition to task brokering, it also serves as a caching layer for quick access to session data and analytics dashboards.

**5. Static & Media Asset Layer:**
* **Nginx** is configured to serve static assets (Jazzmin admin files) and media files (uploaded campaign evidence) directly to the user, bypassing Django for maximum performance.

---

---

## 🚀 6. Local Setup & Installation 

Follow these steps to set up a local development environment using **Docker**. This ensures that all dependencies (PostgreSQL, Redis, Celery, Tesseract OCR) are configured automatically.

### 📋 Prerequisites
Before you begin, ensure you have the following installed:
* **Docker** & **Docker Compose**
* **Git** (to clone the repository)
* **Chapa API Keys** (for testing payments)

---

### 🛠️ Step-by-Step Guide

**1. Clone the Repository:**
```bash
git clone [https://github.com/yourusername/ethiotrust-backend.git](https://github.com/yourusername/ethiotrust-backend.git)
cd ethiotrust-backend

2. Configure Environment Variables:
Create a .env file in the root directory and add the 💡 Key Module Responsibilities:

    identity/: Handles the critical Fayda ID handshake and role-based permissions.

    campaigns/: Where the Tesseract OCR engine lives to verify NGO documents.

    payments/: Manages the automated split between NGOs and the platform.

    audit/: Powers the "Midnight Policeman" for automated compliance oversight.

📜 License & Contact

    License: Distributed under the MIT License.

    Developer: [Your Name/GitHub Username]

    Project Link: https://github.com/yourusername/ethiotrust-backend

Built with ❤️ for a more transparent and trustworthy Ethiopia.necessary configuration (refer to .env.example for the full list):
Code snippet

DEBUG=True
SECRET_KEY=your_django_secret_key
DB_NAME=ethiotrust_db
DB_USER=postgres
DB_PASSWORD=your_secure_password
CHAPA_SECRET_KEY=your_chapa_test_key

3. Launch the Infrastructure:
Build and start all services (Django, Postgres, Redis, Celery, and Nginx) in detached mode:
Bash

docker-compose up -d --build

4. Run Migrations & Create Admin:
Once the containers are running, prepare the database and create a superuser account to access the admin dashboard:
Bash

# Run database migrations
docker-compose exec web python manage.py migrate

# Create a Superuser
docker-compose exec web python manage.py createsuperuser

🌐 Accessing the Services

EthioTrust uses Nginx as a reverse proxy. You can access the system through the following URLs:

    Main API Gateway: http://127.0.0.1/api/v1/

    Interactive API Docs (Swagger): http://127.0.0.1/docs/

    Django Admin Portal: http://127.0.0.1/admin/

    Pro Tip: If you need to access the Django development server directly (bypassing Nginx), use http://127.0.0.1:8000/.

---

## 📖 7. API Documentation 

EthioTrust follows the **OpenAPI 3.0** specification. The documentation is interactive, allowing developers to test endpoints directly from the browser.

### 🔗 Documentation Links
Once the system is running via Docker/Nginx, access the documentation at:
* **Swagger UI (Primary):** [http://127.0.0.1/docs/](http://127.0.0.1/docs/) - Best for interactive testing.
* **Redoc (Alternative):** [http://127.0.0.1/redoc/](http://127.0.0.1/redoc/) - Best for clean, organized reading.
* **Schema:** [http://127.0.0.1/api/schema/](http://127.0.0.1/api/schema/) - Download the raw YAML/JSON schema.

### 🔑 How to Authorize (JWT Bearer Token)
Many endpoints in EthioTrust are protected and require a valid **JSON Web Token (JWT)**. Follow these steps to test protected routes:

1.  **Get a Token:** Send a `POST` request to `/api/v1/identity/login/` with your credentials.
2.  **Copy the Access Token:** From the response, copy the `access` string.
3.  **Click "Authorize":** In the Swagger UI, click the green **"Authorize"** button at the top right.
4.  **Enter Credentials:** In the value field, type `Bearer` followed by a space and your token.
    * *Example:* `Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...`
5.  **Explore:** You can now send requests to protected endpoints (like creating campaigns or processing payments).

---

---

## 🧪 8. Testing 

The EthioTrust project maintains a high standard of code quality through comprehensive unit and integration tests using the **pytest** framework.

### 📋 Running Tests with Docker
Since the environment is containerized, you must execute the tests inside the `web` container.

**1. Run All Tests:**
Execute the entire test suite to ensure the system is stable:
```bash
docker-compose exec web pytest

2. Run Tests for a Specific Module:
If you are working on a specific app (e.g., payments), you can run only those tests:
Bash

docker-compose exec web pytest payments/

📊 Test Coverage Report

To see which parts of your code are covered by tests and which parts are missing, use the pytest-cov plugin.

1. Generate Coverage Summary:
This will show a percentage of code coverage directly in your terminal:
Bash

docker-compose exec web pytest --cov=.

2. Detailed HTML Report:
For a more detailed view (to see exactly which lines are not tested), generate an HTML report:
Bash

docker-compose exec web pytest --cov=. --cov-report=html

Note: After running this, a htmlcov/ folder will be created. Open index.html in your browser to view the interactive report.


---

## 🌐 9. Deployment & CI/CD 

EthioTrust is designed to be production-ready, utilizing a fully automated **Continuous Integration and Continuous Deployment (CI/CD)** pipeline to ensure reliability and security.

### 🚀 CI/CD Workflow (GitHub Actions)
The project includes a GitHub Actions workflow that automates the following steps on every push to the `main` branch:

1.  **Automated Testing:** Runs the full `pytest` suite. If any test fails, the deployment stops immediately.
2.  **Docker Build & Push:** Builds a production-grade Docker image and pushes it to **Docker Hub** (e.g., `yourusername/ethiotrust-backend:latest`).
3.  **Remote Deployment:** Connects to the production server (**AWS EC2** or **DigitalOcean**) via SSH and triggers a pull-and-restart:
    ```bash
    docker-compose pull
    docker-compose up -d --force-recreate
    ```

### 🔒 Security & SSL (Certbot)
In production, all traffic is encrypted using **HTTPS**. We use **Nginx** as a reverse proxy combined with **Let's Encrypt (Certbot)** for automated SSL management.

* **Nginx Configuration:** The production Nginx config is located in `/nginx/production.conf`, which handles:
    * Redirecting all `HTTP` (Port 80) traffic to `HTTPS` (Port 443).
    * Serving static and media files directly.
    * Applying security headers (HSTS, X-Content-Type-Options).

* **SSL Renewal:** To renew the SSL certificate manually on the server:
    ```bash
    docker-compose run --rm certbot renew
    ```

---

---

## 📂 10. Directory Structure 

The EthioTrust project follows a clean, modular architecture. Below is the high-level tree structure showing how the backend, configuration, and infrastructure are organized.

```text
.
├── api_gateway/          # Django Core (Settings, URLs, WSGI/ASGI)
│   ├── settings/         # Base, Local, and Production settings
│   └── celery.py         # Background task configuration
├── identity/             # Fayda ID, Auth, MFA, & User Roles
├── campaigns/            # NGO Campaigns, OCR Vetting, & Lifecycle logic
├── payments/             # Chapa Integration & 95/5 Revenue Split
├── audit/                # Compliance tracking & Transparency logs
├── core/                 # Shared utilities, Mixins, & Base Dashboards
├── nginx/                # Reverse Proxy & SSL (Certbot) configuration
├── static/               # Collected static assets (CSS, JS, Images)
├── media/                # User-uploaded proof (Medical/NGO docs)
├── docker-compose.yml    # Main orchestration for all services
├── Dockerfile            # Production-grade multi-stage build
├── entrypoint.sh         # DB-ready checks & Initial migrations script
└── pytest.ini            # Testing environment configuration

💡 Key Module Responsibilities:

    identity/: Handles the critical Fayda ID handshake and role-based permissions.

    campaigns/: Where the Tesseract OCR engine lives to verify NGO documents.

    payments/: Manages the automated split between NGOs and the platform.

    audit/: Powers the "Midnight Policeman" for automated compliance oversight.

📜 License & Contact

    License: Distributed under the MIT License.

    Developer: Aynekulu-dev

    Project Link: https://github.com/Aynekulu-dev/ethiotrust-backend

Built with ❤️ for a more transparent and trustworthy Ethiopia.