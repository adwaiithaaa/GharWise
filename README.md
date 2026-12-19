# GharWise — AI-Powered Family & Household Management Platform

> **"A more organised, happier home."**

GharWise is an intelligent household coordination platform built with **React + TypeScript + Tailwind CSS + Recharts** on the frontend and an **AWS-ready Python backend** (`Lambda`, `API Gateway`, `DynamoDB`, `S3`, `Cognito`, `Bedrock`, `EventBridge`, `SNS`).

When AWS credentials are unavailable, GharWise runs cleanly in **clearly labeled Demo Mode** with realistic household data, deterministic scheduling & conflict detection, and local persistence.

---

## Key Features & Architecture

1. **AI Family Coordinator (Central Intelligence)**
   - Understands natural-language instructions (e.g., *"Mom has work until 8 PM. Aarav has swimming at 5:30 PM. Dad is free after 5."*).
   - Uses **Amazon Bedrock** (`converse` API) when `GHARWISE_MODE=aws`, paired with a **deterministic backend validator** that checks individual schedules, role eligibility, and 15-minute travel buffers.
   - **Never assumes consent**: every recommendation presents reasoning and waits for explicit family confirmation (`Accept`, `Modify`, `Reject`).

2. **Household Isolation & Role-Based Permissions**
   - Multi-household workspaces (`Sharma Family`, `Patel Residence`, plus create/join via invite code).
   - Roles (`Admin`, `Parent`, `Member`, `Child`) enforced both in UI and server-side in `backend/permissions.py`.
   - Individual schedule visibility (`Full Details`, `Busy / Free Only`, `Parents & Admins Only`, `Private`).

3. **Full Household Management Suite**
   - **Shared Calendar**: Day, Week, and Month views, member colour coding, recurring activities, conflict alerts, reminders.
   - **Tasks**: Pending, Overdue, and Completed views, explicit assignment acceptance, AI-assisted allocation.
   - **Festive & Event Planner**: Diwali, Lohri, Eid, Christmas, Birthdays, Anniversaries with checklist & grocery generation and Recharts progress tracking.
   - **Groceries**: Categorised shared lists, voice/text quick parser, recurring staples, duplicate-item prevention.
   - **Bills & Documents**: S3-backed upload flow, open-source document OCR (`pypdf` for digital PDFs + Tesseract OCR for images/scanned PDFs, or clearly labeled local fallback in demo mode), Recharts spend breakdown.
   - **Gmail & WhatsApp Business Review Queue**: Minimum-permission OAuth & forwarded-message webhook architecture requiring user confirmation before adding to household records.

---

## Project Structure

```text
GharWise/
├── index.html
├── package.json
├── .env.example
├── infra/
│   └── template.yaml            # AWS SAM template (Cognito, API Gateway, Lambda, DynamoDB, S3, EventBridge, SNS)
├── backend/
│   ├── config.py                # Environment configuration
│   ├── permissions.py           # Server-side RBAC, household isolation, visibility filtering
│   ├── coordinator.py           # Amazon Bedrock + deterministic conflict/availability engine
│   ├── repository.py            # DynamoDB single-table store + local JSON demo fallback
│   ├── integrations.py          # S3/Open-Source OCR, EventBridge/SNS, Gmail & WhatsApp webhook helpers
│   ├── lambda_handler.py        # AWS Lambda & API Gateway router
│   ├── local_server.py          # Zero-dependency local Python HTTP server (port 8000)
│   └── tests/
│       └── test_coordinator_and_permissions.py
└── src/
    ├── types/index.ts
    ├── data/demoData.ts
    ├── context/GharWiseContext.tsx
    ├── services/
    │   ├── coordinatorEngine.ts
    │   └── permissions.ts
    └── components/              # Layout, Auth, Dashboard, Calendar, Assistant, Tasks, Groceries, Bills, Events, Family, Settings
```

---

## Local Development Setup

### 1. Frontend (Standalone Demo Mode)

```bash
cp .env.example .env
npm install
npm run dev
```

Open `http://localhost:5173`.

### 2. Local Python FastAPI Backend

```bash
pip install -r backend/requirements.txt
python -m backend.local_server
```

This runs the FastAPI server on `http://localhost:8000` (which Vite proxies under `/api`).

---

## Configuring Gmail & WhatsApp Integrations

> **Note:** Until real Google and Meta credentials are configured in `.env`, GharWise reports both integrations as **Disconnected** and will never simulate a fake connected account.

### Part A: Google Cloud & Gmail OAuth 2.0 Setup

1. Open [Google Cloud Console](https://console.cloud.google.com/) and create/select a project.
2. Enable **Gmail API** under **APIs & Services → Library**.
3. Configure **OAuth consent screen** (External/Testing):
   - Add test users (household family email addresses).
   - Add minimum scope: `https://www.googleapis.com/auth/gmail.readonly`.
4. Under **APIs & Services → Credentials**, create an **OAuth client ID** (Web application):
   - Authorised redirect URI: `http://localhost:8000/api/integrations/gmail/callback`
5. Set in `.env`:
   ```env
   GOOGLE_OAUTH_CLIENT_ID=your-client-id.apps.googleusercontent.com
   GOOGLE_OAUTH_CLIENT_SECRET=your-client-secret
   GOOGLE_OAUTH_REDIRECT_URI=http://localhost:8000/api/integrations/gmail/callback
   GHARWISE_TOKEN_ENCRYPTION_KEY=your-strong-random-encryption-secret
   ```
6. Open **Settings → Connected Accounts** in GharWise and click **Connect Gmail**.

### Part B: Meta Developer & WhatsApp Business Cloud API Setup

1. Open [Meta for Developers](https://developers.facebook.com/) and create a **Business** app.
2. Add the **WhatsApp** product and link your **WhatsApp Business Account** & phone number.
3. From **WhatsApp → API Setup**, copy:
   - **Phone number ID** → `WHATSAPP_PHONE_NUMBER_ID`
   - **Permanent/System User Access Token** → `WHATSAPP_ACCESS_TOKEN`
4. From **App Settings → Basic**, copy **App Secret** → `WHATSAPP_APP_SECRET` (used to verify `X-Hub-Signature-256`).
5. Choose a secret verification string → `WHATSAPP_VERIFY_TOKEN`.
6. Expose your FastAPI backend over HTTPS (e.g. ngrok or reverse proxy) and configure the Meta Webhook:
   - Callback URL: `https://<your-domain>/api/integrations/whatsapp/webhook`
   - Verify token: same value as `WHATSAPP_VERIFY_TOKEN`
   - Subscribe to webhook field: `messages`
7. In GharWise **Settings → Link Verified WhatsApp Phone Numbers**, link each family member's WhatsApp phone number so forwarded messages route safely to their household.

---

### 3. Run Automated Tests

```bash
# Frontend Vitest suite
npm test

# Python backend unit tests
python -m pytest backend/tests
```

---

## AWS Deployment (SAM)

1. Ensure the **AWS CLI** and **AWS SAM CLI** are installed and configured (`aws configure`).
2. Review `.env.example` and enable the Bedrock model ID in your target region (`ap-south-1` or `us-east-1`).
3. Deploy the serverless stack:

```bash
sam build --template-file infra/template.yaml
sam deploy --guided
```

4. Populate the SAM outputs (`ApiEndpoint`, `CognitoUserPoolId`, `CognitoClientId`) into your frontend `.env`:

```env
VITE_API_BASE_URL=https://<api-id>.execute-api.<region>.amazonaws.com/prod
VITE_APP_MODE=aws
VITE_COGNITO_USER_POOL_ID=<user-pool-id>
VITE_COGNITO_CLIENT_ID=<client-id>
```

5. Build and host the static frontend (`npm run build` → `dist/`) on Amazon S3 + CloudFront or AWS Amplify.
