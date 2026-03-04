# Deploy update
# 🛡️ EthioTrust: Secure Social Crowdfunding Marketplace

**EthioTrust** is a secure, multi-tenant SaaS crowdfunding platform designed to bridge the trust gap between individual beneficiaries, reputable NGOs, and donors in Ethiopia. It functions as a specialized **Technical Verification Layer**, ensuring every campaign is legally tethered to a registered NGO and protected by automated oversight.

---

## 🚀 Core Pillars & Key Features

* **95/5 Instant Split-Payment:** Integrated with **Chapa API**, the platform enforces a real-time financial split. 95% of every donation goes directly to the sponsoring NGO's verified bank account, while 5% is routed as a platform service fee.
* **The 30-Day PoD Hard-Lock:** To ensure accountability, NGOs must upload **Proof of Delivery (PoD)** (receipts/photos) within 30 days of fund disbursement. Failure to comply results in an automated system lock, preventing the NGO from approving new campaigns.
* **Two-Level Identity Verification:**
    * **Level 1 (Basic):** Phone/Email registration for small-scale donations.
    * **Level 2 (Verified):** Integrated with **Fayda (National ID)** for high-value donors and campaign creators.
* **AI-Powered OCR Gatekeeper:** Uses Optical Character Recognition to pre-validate medical and legal documents, flagging discrepancies before they reach human reviewers.

---

## 🛠️ Tech Stack

* **Backend:** Python 3.10+, Django REST Framework (DRF)
* **Frontend:** React / Next.js (Progressive Web App)
* **Database:** PostgreSQL (AWS RDS) with Multi-tenant isolation
* **Infrastructure:** AWS (EC2), Docker & Docker Compose
* **CI/CD:** GitHub Actions (Automated Deployment)
* **External APIs:** Chapa (Payments), Fayda ID (Identity Verification)

---

## 🏗️ System Architecture

The system follows a **Layered Architecture** to ensure separation of concerns:

1.  **API Layer:** RESTful stateless communication using **JWT Authentication** and strictly enforced **HTTPS (TLS 1.2+)**.
2.  **Service Layer:** Handles core business logic, including the $95/5$ split calculations and the 30-day compliance monitoring.
3.  **Data Layer:** Optimized PostgreSQL schema with **Forensic Audit Logging** to track every administrative action (who, what, when, and from which IP).



---

## 🔒 Security & Reliability

* **Idempotency:** Ensures that duplicate payment webhooks from Chapa do not trigger multiple fund splits.
* **Atomic Transactions:** All financial updates are wrapped in database transactions; if one part of the split fails, the entire operation rolls back to prevent fund loss.
* **Circuit Breaker Pattern:** Protects the system from external API failures (like Fayda or Chapa) by gracefully degrading services instead of crashing.
* **Data Encryption:** Sensitive user data is encrypted using **AES-256** at rest.

---

## 🚀 Getting Started

### Prerequisites
* Docker and Docker Compose
* Python 3.10+ (for local development)

### Installation

1.  **Clone the repository:**
    ```bash
    git clone [https://github.com/Aynekulu-Dev/ethiotrust_backend.git](https://github.com/Aynekulu-Dev/ethiotrust_backend.git)
    cd ethiotrust_backend
    ```

2.  **Configure Environment Variables:**
    Create a `.env` file in the root directory:
    ```env
    DEBUG=False
    SECRET_KEY=your_django_secret_key
    DB_NAME=ethiotrust_db
    DB_USER=postgres
    DB_PASSWORD=your_password
    DB_HOST=your_rds_endpoint
    CHAPA_SECRET_KEY=your_chapa_key
    ```

3.  **Run with Docker:**
    ```bash
    docker-compose up -d --build
    ```

4.  **Access API Documentation:**
    Once running, visit `http://<your-ip>:8000/docs/` for the Swagger UI.

---

## 📈 Roadmap
- [x] IAM Module (Identity & Access Management)
- [ ] Campaign Management Module (In Progress)
- [ ] Donation & Split-Payment Logic
- [ ] OCR Evidence Verification Engine
- [ ] NGO Transparency Dashboard