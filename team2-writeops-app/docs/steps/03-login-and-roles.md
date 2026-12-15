# Step 3 — Login and roles (handbook §10)

> **In simple words**
> Users log in with email + password. The password is never stored, only a one-way fingerprint
> (Argon2). After login the server gives a signed **pass** (a JWT token) that says *who you are*
> and *your role*. Every request shows this pass. Some actions are only for some roles: only an
> **editor** (or admin) may approve and publish.

**The story:** Sara types her email and password → the server finds her, checks the fingerprint, and
gives her a pass valid for **15 minutes** (plus a 7-day pass to renew it silently). She tries to approve
her own article → **403 Forbidden** (journalists can't approve). Karim, an editor, does the same →
**200 OK**. Someone with no pass → **401** ("who are you?").

**Remember this (for the presentation):**
1. 401 = not logged in; 403 = logged in but not allowed.
2. Short pass (15 min) + renew pass (7 days) in httpOnly cookies that JavaScript can't steal.
3. 4 roles; the test "journalist 403 / editor 200" is acceptance criterion T2-AC6.

---

## Goal

Users log in, and each role may do only its own actions.

**Done when:** a journalist who tries to approve gets **403**, an editor gets **200** (acceptance test **T2-AC6**).

## Key ideas

| Word | Meaning |
|---|---|
| **Authentication** | *Who are you?* (login with email + password) |
| **Authorization** | *What may you do?* (depends on your role) |
| **Password hash (Argon2)** | We never store the password. We store a one-way "fingerprint". At login we hash what was typed and compare. |
| **JWT** | A signed text token: `{"sub": user id, "role": "editor", "exp": ...}`. The server checks the signature with `JWT_SECRET`; nobody can change the role inside without breaking it. |
| **Access token** | Short life (**15 min**). Sent with every request. |
| **Refresh token** | Long life (**7 days**). Used only to get a new access token. |
| **httpOnly cookie** | A cookie JavaScript cannot read, so a malicious script cannot steal the token. |
| **RBAC** | Role-Based Access Control: rules like "only editor/admin may approve". |
| **401 vs 403** | 401 = "I don't know who you are". 403 = "I know you, but you are not allowed". |

## The 4 roles

| Role | Demo user | May do |
|---|---|---|
| `journalist` | sara@writeops.dev, ali@writeops.dev | submit press releases, edit **own** drafts, give feedback |
| `editor` | karim@writeops.dev | all of the above + **approve / request changes / publish** |
| `admin` | admin@writeops.dev | everything |
| `prompt_reviewer` | lina@writeops.dev | read-only for now (works with Team 3 on prompts); **cannot** submit or approve |

Password for all demo users: `DEMO_USER_PASSWORD` in `.env`.

## Files

| File | What it does | Why |
|---|---|---|
| `api/app/security.py` | hash/verify password; create/decode JWT; `get_current_user`; `require_role(...)` | All security logic in one file |
| `api/app/routers/auth.py` | `POST /auth/token` (login), `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me` | The login endpoints |
| `api/app/schemas/auth.py` | `Token`, `UserOut` (what the API returns) | Never return `password_hash` by mistake |
| `api/app/repositories/users.py` | `get_by_email` | Database query kept out of the router |
| `scripts/seed_users.py` | Creates the 5 demo users (safe to run again) | Same users on every machine; `make seed-users` |

## How it works

### Login

```
POST /api/v1/auth/token   (form: username=sara@writeops.dev, password=...)
   │
   ├─ find user by email          → not found?      → 401 "wrong email or password"
   ├─ Argon2 verify password      → wrong password? → 401 (same message: an attacker
   │                                                   cannot learn which emails exist)
   └─ OK →  body:    {"access_token": "eyJ...", "token_type": "bearer", "expires_in": 900}
            cookies: access_token  (15 min, httpOnly, path /)
                     refresh_token (7 days, httpOnly, path /api/v1/auth only)
```

### Every protected request

```
request ──► get_current_user
              reads "Authorization: Bearer <token>"  or the access_token cookie
              decode JWT (signature + not expired + type = access)   → bad? 401
              load the user from the database
        ──► require_role("editor", "admin")   (only on some endpoints)
              role not in the list?                                  → 403
        ──► the endpoint runs
```

### Example (T2-AC6)

| Who | Request | Result |
|---|---|---|
| Sara (journalist) | `POST /articles/{id}/review {"decision":"approve"}` | **403** Forbidden |
| Karim (editor) | same | **200** → status `APPROVED` |
| nobody (no token) | same | **401** |

### After 15 minutes

The browser calls `POST /auth/refresh` (the refresh cookie is sent automatically) and gets a new access
token. After 7 days, or after `logout`, the user must log in again.

## How to check it

```bash
make seed-users
uv run pytest tests/unit/test_security.py tests/integration/test_auth.py -v
```

In Swagger (http://localhost:8000/docs): click **Authorize**, log in as `sara@writeops.dev`,
then call `GET /api/v1/auth/me` → you see Sara with role `journalist`.

## Questions you may get

- **Why is the access token so short?** If it is stolen, it is useless after 15 minutes.
- **Why both a body token and cookies?** Cookies for the browser (safer, httpOnly). The body token for
  Swagger, scripts and tests (`Authorization: Bearer`).
- **Why Argon2?** It is the current recommended password hash: slow and memory-hungry on purpose, so
  guessing passwords is expensive.
- **What does "ownership → 404" mean?** If Ali asks for Sara's article he gets 404, not 403, so he cannot
  even learn that the article exists (Step 4).
