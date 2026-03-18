
# 🇪🇹 EthioTrust Backend  
### *The Gold Standard for Transparent Giving & NGO Accountability*

![Python](https://img.shields.io/badge/python-3.11-blue.svg)
![Django](https://img.shields.io/badge/django-5.0-green.svg)
![License](https://img.shields.io/badge/license-MIT-blue.svg)
![Build](https://img.shields.io/badge/build-passing-brightgreen.svg)
![Security](https://img.shields.io/badge/security-MFA--Enforced-red.svg)

---

## 📖 Project Overview

**EthioTrust** is a high-integrity backend platform designed to transform how NGOs and donors interact in Ethiopia.

It acts as a **digital trust infrastructure**, ensuring every donation is:
- Verified  
- Tracked  
- Transparently delivered  

---

## ⚠️ The Problem

The Ethiopian philanthropic ecosystem faces:

1. **Trust Deficit**  
   Donors lack real-time transparency.

2. **Identity Fraud**  
   Fake NGOs and ghost users reduce credibility.

3. **Manual Verification Bottlenecks**  
   Slow, error-prone vetting processes.

---

## ✅ The Solution

EthioTrust solves these challenges through:

- 🔐 **Fayda ID Integration** – Verified identities  
- 🤖 **AI OCR Vetting (Tesseract)** – Automated document checks  
- 📊 **Immutable Transparency Timeline** – Public fund tracking  
- 💸 **95/5 Auto Fund Split** – Instant financial routing  
- 🛡️ **“Midnight Policeman”** – Automated compliance monitoring  

---

## ✨ Core Features

### 🛡️ Identity & Access Management (IAM)
- Fayda ID verification  
- Role-Based Access Control (RBAC)  
- Multi-Factor Authentication (TOTP)  

### 📋 Smart Campaign Lifecycle
- OCR-based document verification  
- Campaign lifecycle tracking  
- NGO eligibility enforcement  

### 💸 Financial Transparency & Payments
- Chapa payment integration  
- Automated 95/5 split  
- Real-time transaction ledger  

### 🔍 Audit & Transparency
- Immutable logs  
- Public donation timelines  
- Automated compliance monitoring  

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

### 🔄 System Flow

```

Client → Nginx → Gunicorn → Django → PostgreSQL
↓
Redis → Celery Workers

````

### 🧩 Components

- **Nginx** → Reverse proxy & static serving  
- **Django** → Core logic  
- **PostgreSQL** → Primary database  
- **Redis** → Cache + task broker  
- **Celery** → Background jobs (OCR, emails)  

---

## 🚀 Local Setup

### 📋 Prerequisites

- Docker & Docker Compose  
- Git  
- Chapa API Keys  

---

### 🛠️ Installation Steps

#### 1. Clone Repository
```bash
git clone https://github.com/Aynekulu-dev/ethiotrust-backend.git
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

## 🌐 Access URLs

| Service | URL                                                  |
| ------- | ---------------------------------------------------- |
| API     | [http://127.0.0.1/api/v1/](http://127.0.0.1/api/v1/) |
| Swagger | [http://127.0.0.1/docs/](http://127.0.0.1/docs/)     |
| Redoc   | [http://127.0.0.1/redoc/](http://127.0.0.1/redoc/)   |
| Admin   | [http://127.0.0.1/admin/](http://127.0.0.1/admin/)   |

---

## 📖 API Documentation

### 🔑 Authentication (JWT)

1. POST `/api/v1/identity/login/`
2. Copy `access` token
3. Click **Authorize** in Swagger
4. Use:

```
Bearer <your_token>
```

---

## 🧪 Testing

### Run All Tests

```bash
docker-compose exec web pytest
```

### Run Specific App

```bash
docker-compose exec web pytest payments/
```

### 📊 Coverage

```bash
docker-compose exec web pytest --cov=.
```

### HTML Report

```bash
docker-compose exec web pytest --cov=. --cov-report=html
```

---

## 🚀 Deployment & CI/CD

### 🔄 GitHub Actions Pipeline

* Run tests
* Build Docker image
* Push to Docker Hub
* Deploy to server

### 🖥️ Server Deployment

```bash
docker-compose pull
docker-compose up -d --force-recreate
```

---

## 🔒 SSL & Security

* Nginx reverse proxy
* HTTPS via Let's Encrypt (Certbot)

### Renew SSL

```bash
docker-compose run --rm certbot renew
```

---

## 📂 Project Structure

```
.
├── api_gateway/
│   ├── settings/
│   └── celery.py
├── identity/
├── campaigns/
├── payments/
├── audit/
├── core/
├── nginx/
├── static/
├── media/
├── docker-compose.yml
├── Dockerfile
├── entrypoint.sh
└── pytest.ini
```

---

## 💡 Module Responsibilities

* **identity/** → Auth, Fayda, roles
* **campaigns/** → OCR & lifecycle
* **payments/** → Financial logic
* **audit/** → Compliance engine

---

## 📜 License

MIT License

---

## 👨‍💻 Author

**Aynekulu-dev**
[https://github.com/Aynekulu-dev/ethiotrust-backend](https://github.com/Aynekulu-dev/ethiotrust-backend)

---

## ❤️ Final Note

Built for a more **transparent, accountable, and trustworthy Ethiopia** 🇪🇹

```


If you want next upgrade, I can:
- Add **system design diagram (Mermaid / architecture image)**
- Add **real production badges (coverage, CI status, Docker)**
- Make it **top 1% GitHub README (startup level)**

Just tell me 👍
```
