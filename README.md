
# 🇪🇹 EthioTrust Backend
### *The Gold Standard for Transparent Giving & NGO Accountability*

[![Python Version](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/)
[![Django Version](https://img.shields.io/badge/django-5.0-green.svg)](https://www.djangoproject.com/)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Build Status](https://img.shields.io/badge/build-passing-brightgreen.svg)]()
[![Security](https://img.shields.io/badge/security-MFA--Enforced-red.svg)]()

---

## 🌐 Live Production

🚀 **API Base URL:**  
👉 https://ethiotrust-api.duckdns.org/

📘 **Swagger Docs:**  
👉 https://ethiotrust-api.duckdns.org/docs/

📕 **Redoc Docs:**  
👉 https://ethiotrust-api.duckdns.org/redoc/

---

## 📖 Project Overview

**EthioTrust** is a sophisticated, high-integrity backend ecosystem designed to revolutionize how NGOs and donors interact within Ethiopia.

It is a **digital trust infrastructure** engineered to ensure that every cent donated reaches its intended recipient through rigorous verification and automated oversight.


## ⚠️ The Problem

The Ethiopian philanthropic landscape faces three major challenges:

1. **Trust Deficit**  
   Donors lack transparency in fund usage.

2. **Identity & Eligibility Fraud**  
   Fake accounts and unverified NGOs.

3. **Manual Vetting Inefficiency**  
   Slow, error-prone verification systems.


## ✅ The Solution

EthioTrust solves these problems using:

- **Fayda ID Integration** → Verified identities  
- **AI OCR Vetting (Tesseract)** → Automated document validation  
- **Immutable Transparency Timeline** → Public financial tracking  
- **95/5 Automated Split** → Fair fund distribution  
- **"Midnight Policeman"** → Automated compliance enforcement  

---

## ✨ Core Features

### 🛡️ Identity & Access Management (IAM)
- Fayda ID verification  
- Role-Based Access Control (RBAC)  
- Multi-Factor Authentication (MFA)  

### 📋 Smart Campaign Lifecycle
- OCR-based verification  
- Campaign lifecycle tracking  
- Compliance enforcement  

### 💸 Financial Transparency & Payments
- Chapa integration  
- Automated 95/5 split  
- Real-time ledger  

### 🔍 Audit & Transparency
- Immutable logs  
- Public timelines  
- Compliance monitoring  

---

## 🛠️ Technology Stack

| Layer | Technology |
|------|-----------|
| Backend | Django 5 + DRF |
| Database | PostgreSQL |
| Async Tasks | Celery |
| Broker & Cache | Redis |
| Auth | JWT + OTP |
| DevOps | Docker, Nginx, Gunicorn |
| CI/CD | GitHub Actions |

---

## 📐 Architecture Overview

```

Client → Nginx → Gunicorn → Django → PostgreSQL
↓
Redis → Celery Workers

````

## 🚀 Local Setup & Installation

### 📋 Prerequisites

- Docker & Docker Compose  
- Git  
- Chapa API Keys  

---

### 🛠️ Setup Steps

#### 1. Clone Repository
```bash
git clone https://github.com/Aynekulu-Dev/ethiotrust_backend.git
cd ethiotrust-backend
````

#### 2. Create `.env`

```env
DEBUG=True
SECRET_KEY=your_secret_key
DB_NAME=ethiotrust_db
DB_USER=postgres
DB_PASSWORD=your_password
CHAPA_SECRET_KEY=your_chapa_key
FAYDA_API_KEY=your_fayda_key
```

#### 3. Run Services

```bash
docker-compose up -d --build
```

#### 4. Run Migrations & Create Admin

```bash
docker-compose exec web python manage.py migrate
docker-compose exec web python manage.py createsuperuser
```

---

## 🌐 Local Access


* Swagger → [http://127.0.0.1:8000/](http://127.0.0.1:8000/)
* Admin → [http://127.0.0.1:8000/admin/](http://127.0.0.1:8000/admin/)

---

## 📖 API Authentication (JWT)

1. POST `/api/v1/identity/login/`
2. Copy access token
3. Use in header:

```
Authorization: Bearer <your_token>
```

---

## 🧪 Testing

```bash
docker-compose exec web pytest
```

### Coverage

```bash
docker-compose exec web pytest --cov=.
```

---

## 🚀 Deployment & CI/CD

### GitHub Actions Pipeline

* Run tests
* Build Docker image
* Deploy to server

### Server Deploy

```bash
docker-compose pull
docker-compose up -d --force-recreate
```

---

## 🔒 Security

* HTTPS via Let's Encrypt
* Nginx reverse proxy
* MFA enforced

---

## 📂 Project Structure

```
.
├── api_gateway/          # Project Root (Settings, URLs, Celery)
├── identity/             # Fayda ID, Auth, MFA, & User Roles
├── campaigns/            # NGO Campaigns, OCR Vetting, & Lifecycle
├── payments/             # Chapa Integration & 95/5 Split Logic
├── audit/                # Transparency Logs & Public Timelines
├── core/                 # Shared Middleware, Dashboard, & Utils
├── nginx/                # Nginx Configuration (SSL/Proxy)
├── static/               # Collected Static Files (Jazzmin, Admin)
├── media/                # Uploaded Campaign Documents (Vetting)
├── docker-compose.yml    # Orchestration for Web, DB, Redis, Celery
├── Dockerfile            # Multi-stage Production Build
└── entrypoint.sh         # Database Wait & Migration Script
```

---

## 📜 License

MIT License
---

## 🛠️ Technical Assignment Mapping (For Zorvyn Assessment)

This project, while designed for philanthropic transparency, serves as a comprehensive demonstration of the requirements for the **Backend Developer Intern** role:

* **User & Role Management:** Implements RBAC through `identity` module (Individual/Viewer, NGO Admin/Analyst, Super Admin).
* **Financial Records:** Transactions are handled in the `payments` module with fields for amount, type, and category, including a custom **95/5 split logic**.
* **Dashboard Summary:** The `core/dashboard_service.py` provides real-time aggregated financial metrics (Total Raised, Net Balance, Trends).
* **Access Control:** Enforced via Django permissions and custom middleware to ensure data isolation.
* **Reliability:** Includes centralized error handling, custom exceptions, and comprehensive `pytest` coverage.

---


## 👨‍💻 Author

**Aynekulu-dev**
[https://github.com/Aynekulu-Dev/ethiotrust_backend](https://github.com/Aynekulu-Dev/ethiotrust_backend)

---

## ❤️ Final Note

Built for a more **transparent, accountable, and trustworthy Ethiopia** 🇪🇹

```


If you want next upgrade, I can make this:
- 🔥 **Top GitHub trending README (with badges, stats, screenshots)**
- 📊 Add **system architecture diagram (Mermaid)**
- 🧠 Add **professional system design section (for interviews/startups)**

Just tell me 👍
```
