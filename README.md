# GharWise — AI-Powered Family & Household Management Platform

> **"A more organised, happier home."**

GharWise is an intelligent household coordination platform built with **React + TypeScript + Tailwind CSS + Recharts** on the frontend and an **AWS-ready Python backend** (`Lambda`, `API Gateway`, `DynamoDB`, `S3`, `Cognito`, Gemini API, EventBridge, and SNS). Amazon Bedrock remains an optional provider.

When AWS credentials are unavailable, GharWise runs cleanly in **clearly labeled Demo Mode** with realistic household data, deterministic scheduling & conflict detection, and local persistence.

---

## Key Features & Architecture

1. **AI Family Coordinator (Central Intelligence)**
   - Understands natural-language instructions (e.g., *"Mom has work until 8 PM. Aarav has swimming at 5:30 PM. Dad is free after 5."*).
   - Uses **Google Gemini** for intent extraction when `LLM_PROVIDER=gemini`; set `LLM_PROVIDER=bedrock` to opt into the preserved Bedrock provider. Deterministic backend logic validates availability, permissions, conflicts, and workload before any recommendation is proposed.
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

For Gemini-backed coordinator requests, configure `GEMINI_API_KEY` in your local `.env` or shell environment. Keep `.env` private; `.env.example` contains placeholders only. The key is read by the Python backend and must not be placed in any `VITE_*` variable.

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

## Existing AWS Lambda package

`infra/template.yaml` is a full SAM stack template that creates resources. It is **not** the update path for the existing `gharwise-api` Lambda. For an existing deployment, build and inspect `gharwise-lambda.zip` first, then update only the existing function code with an explicitly approved AWS CLI command. Do not run `sam deploy` for an update-only release.

The Lambda package targets Python 3.12 on Linux x86_64 and contains the `backend.lambda_handler.lambda_handler` handler plus its runtime dependencies. Required Lambda configuration includes `GHARWISE_MODE=aws`, `AWS_REGION`, `DYNAMODB_TABLE_NAME`, `S3_DOCUMENTS_BUCKET`, `LLM_PROVIDER=gemini`, `LLM_MODEL=gemini-3.5-flash-lite`, and `GEMINI_API_KEY`. Configure CORS and existing integration identifiers as appropriate for the current resources. AWS credentials are provided through the function execution role, not environment variables.