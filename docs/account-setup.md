# Google OAuth and LangSmith setup

Configure the ignored root `.env`; do not put credentials in frontend variables. Restart both API and worker after changing it. This guide follows the providers' documentation checked on November 27, 2026. It does not configure accounts or purchase services for you.

## LangSmith

LangSmith receives traces and evaluation results. OpenRouter continues to handle hosted model inference, including evaluation judges. No OpenAI API key is needed for this integration.

1. Sign in at [LangSmith](https://smith.langchain.com) and select your workspace.
2. Open **Settings → API Keys**. For this solo project, create a **Personal Access Token** and copy it when shown. Its permissions follow your account. Use a workspace service key for a deployed service if available. Publishing evaluation datasets/experiments requires corresponding write permissions; a **Tracing Only** key cannot do that.
3. Register the app: **+ Agent → Connect → Connect an existing agent**. Choose name `InterviewOps` and identifier `interviewops` if available. This creates a tracing record; your app still runs locally. The five specialist agents appear as spans inside its workflow traces, so they do not need separate registry entries.
4. Add the following to `.env`, using the actual agent identifier, not merely its display name:

   ```dotenv
   LANGSMITH_TRACING=true
   LANGSMITH_API_KEY=your-secret-key
   LANGSMITH_ENDPOINT=https://api.smith.langchain.com
   LANGSMITH_AGENT_ID=interviewops
   LANGSMITH_AGENT_ENVIRONMENT=local
   LANGSMITH_HIDE_INPUTS=true
   LANGSMITH_HIDE_OUTPUTS=true
   ```

5. If your key can access several workspaces, copy the intended workspace ID from its settings and set `LANGSMITH_WORKSPACE_ID`. Match your region: the US endpoint above or `https://eu.api.smith.langchain.com` for EU. Remove `LANGSMITH_PROJECT`, `LANGCHAIN_PROJECT`, and `LANGCHAIN_SESSION` from `.env` and the launching shell when using the agent variables. Both agent ID and environment must be set together. If retaining older project-based tracing, use only that destination scheme instead.
6. Restart API and worker, then run a preparation workflow. In LangSmith choose **InterviewOps → Tracing → Local**. Inspect workflow, agent, retrieval, and model spans; question playback also reports `speech_cache_hit`. Inputs and outputs are hidden by default because they may contain resumes and interview answers. Use synthetic data if temporarily setting the two hide flags to `false`.

No manual dataset creation is required. From `apps/api`, this command creates a retrieval dataset and experiment in the configured workspace:

```sh
uv run python -m interviewops.evaluate --publish
```

The default demo evaluates fixture retrieval. For live evaluation, ingest the fixture documents into a separate live evaluation environment, select its owner with `--candidate-email EMAIL`, and optionally add `--judge` for paid OpenRouter relevance judgments. Review `uv run python -m interviewops.evaluate --help` before running. LangSmith publication and live judging are separate choices; the LangSmith key does not pay for OpenRouter inference. Avoid duplicate tracing through OpenRouter Broadcast.

If traces are missing, check both processes received the same environment, tracing is enabled, the key/workspace/region agree, the agent exists, and no legacy destination variables conflict. Hosted tracing and experiment publication still need verification with your account.

Sources: [API keys](https://docs.langchain.com/langsmith/create-account-api-key), [register an agent](https://docs.langchain.com/langsmith/create-an-agent), [trace destination configuration](https://docs.langchain.com/langsmith/log-traces-to-agent).

## Google OAuth

This app uses a server-side **Web application OAuth client** with a client ID and secret. Google returns access and refresh tokens after you consent; the backend stores them encrypted. You do not manually generate those tokens.

1. In [Google Cloud Console](https://console.cloud.google.com), create or select a project such as `InterviewOps`.
2. Open **APIs & Services → Library**. Enable **Gmail API** and **Google Calendar API** in that project.
3. Open **Google Auth platform → Branding → Get started**. Set app name `InterviewOps`, your support email, and your developer contact email. For a personal Gmail account choose **External** audience. Keep the app in **Testing**, then under **Audience → Test users** add your own Google account and any authorized demo testers.
4. Under **Data Access → Add or remove scopes**, configure these scopes used by the backend:

   | Scope | Purpose |
   | --- | --- |
   | `openid` | Verified Google identity |
   | `https://www.googleapis.com/auth/userinfo.email` | Sign-in email; requested as `email` in code |
   | `https://www.googleapis.com/auth/userinfo.profile` | Sign-in profile; requested as `profile` in code |
   | `https://www.googleapis.com/auth/gmail.readonly` | Read user-selected interview messages |
   | `https://www.googleapis.com/auth/gmail.send` | Send an individually approved reply |
   | `https://www.googleapis.com/auth/calendar.events` | Read events and create/update approved preparation events |
   | `https://www.googleapis.com/auth/calendar.freebusy` | Check availability |

5. Open **Google Auth platform → Clients → Create client**. Choose **Web application**, name it `InterviewOps local`, and add this **Authorized redirect URI** exactly:

   ```text
   http://localhost:8000/auth/google/callback
   ```

   The backend performs the OAuth exchange, so JavaScript origins are not required for this flow. The frontend is at `http://localhost:3000`; this is not the callback. Create the client and copy its client ID and client secret from its details/downloaded configuration. Store the secret locally, never in source control or chat.

6. Update root `.env`:

   ```dotenv
   APP_MODE=live
   GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
   GOOGLE_CLIENT_SECRET=your-client-secret
   GOOGLE_REDIRECT_URI=http://localhost:8000/auth/google/callback
   WEB_URL=http://localhost:3000
   API_URL=http://localhost:8000
   COOKIE_SECURE=false
   SESSION_SECRET=your-random-secret-at-least-32-characters
   TOKEN_ENCRYPTION_KEY=your-fernet-key
   ```

   Keep your existing OpenRouter, PostgreSQL, and MinIO configuration. Live mode also requires valid OpenRouter settings. Generate the two application secrets once, from `apps/api`, and save their output directly to your local `.env`:

   ```sh
   uv run python -c 'import secrets; print(secrets.token_urlsafe(48))'
   uv run python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
   ```

   The first is `SESSION_SECRET`; the second is `TOKEN_ENCRYPTION_KEY`. Keep the encryption key stable or reconnect existing integrations after rotation. Use `localhost` consistently rather than alternating with `127.0.0.1`.

7. Restart API and worker and open `http://localhost:3000`. Choose Google sign-in, which initially requests identity access. Then open **Connections & usage → Connect Google**, choose the same account, and grant Gmail/Calendar access. The app requests offline access so the backend can refresh access tokens. Initial live sign-in also queues ingestion of built-in reference documents, which uses configured OpenRouter embeddings.
8. Check selected email import and Calendar availability. Review the exact proposal before approving a reply or calendar action; approvals execute real changes in live mode.

For **External + Testing** apps requesting these Gmail/Calendar scopes, refresh tokens expire after seven days. Reconnect before the demo if necessary. Adding a test user does not publish the app. Broader distribution requires reviewing Google's verification rules, particularly the restricted Gmail read scope.

For deployment, register your exact HTTPS backend callback, update `GOOGLE_REDIRECT_URI`, `WEB_URL`, and `API_URL`, set `COOKIE_SECURE=true`, and rebuild the frontend with its deployed `NEXT_PUBLIC_API_URL`.

Troubleshooting:

- `redirect_uri_mismatch`: match protocol, hostname, port, and callback path exactly in Google Console and `.env`.
- `access_denied`: confirm the selected account is a test user, and check Workspace administrator restrictions if using a work account.
- API disabled / insufficient permissions: enable both APIs in the same project, add the required scopes, then reconnect Google and consent again.
- Missing or expired refresh token: reconnect through the app using the same account; it requests offline access and consent.
- Authentication still shows the demo: set `APP_MODE=live` and restart the API and worker.

Sources: [configure consent and test users](https://developers.google.com/workspace/guides/configure-oauth-consent), [create an OAuth client](https://developers.google.com/workspace/guides/create-credentials), [server-side OAuth flow](https://developers.google.com/identity/protocols/oauth2/web-server), [refresh-token expiration](https://developers.google.com/identity/protocols/oauth2#expiration).
